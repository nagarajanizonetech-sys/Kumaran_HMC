# ruff: noqa: E402
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command as alembic_command

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.services.auto_seed import ensure_seeded_on_startup  # noqa: E402

MIGRATION_LOCK_ID = 88442210
DEFAULT_DB_WAIT_SECONDS = 60.0
DEFAULT_LOCK_WAIT_SECONDS = 120.0
_DEV_JWT_DEFAULT = "dev-secret-change-in-production-at-least-32-chars"

logger = logging.getLogger("app.start")


def _describe_db(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname or "unknown-host"
    port = f":{parsed.port}" if parsed.port else ""
    db_name = (parsed.path or "").lstrip("/") or "unknown-db"
    ssl_flag = "ssl" if "ssl=" in (parsed.query or "").lower() else "no-ssl"
    return f"{host}{port}/{db_name} ({ssl_flag})"


def _load_env_map() -> dict[str, str]:
    env_file = BACKEND_ROOT / ".env"
    data: dict[str, str] = {}
    if not env_file.is_file():
        return data
    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, _, v = stripped.partition("=")
        k = k.strip()
        if k:
            data[k] = v.strip().strip('"').strip("'")
    return data


def _read_setting_raw(name: str, env_map: dict[str, str]) -> str:
    val = os.getenv(name)
    if val is None:
        val = env_map.get(name, "")
    return val.strip()


def validate_required_env(active_settings: Settings) -> None:
    started = time.perf_counter()
    env_map = _load_env_map()
    missing: list[str] = []

    if not active_settings.DATABASE_URL.strip():
        missing.append("DATABASE_URL")
    elif active_settings.is_production and not _read_setting_raw("DATABASE_URL", env_map):
        missing.append("DATABASE_URL")

    jwt_secret = (active_settings.JWT_SECRET or "").strip()
    if not jwt_secret:
        missing.append("JWT_SECRET")
    elif active_settings.is_production:
        raw_jwt = _read_setting_raw("JWT_SECRET", env_map)
        if not raw_jwt:
            missing.append("JWT_SECRET")
        elif jwt_secret == _DEV_JWT_DEFAULT or len(jwt_secret) < 32:
            raise RuntimeError("Invalid JWT_SECRET in production: must be explicitly set (>= 32 characters).")

    if active_settings.is_production:
        seed_required = [
            "SEED_RECEPTION_EMAIL",
            "SEED_RECEPTION_NAME",
            "SEED_RECEPTION_PASSWORD",
            "SEED_DOCTOR_EMAIL",
            "SEED_DOCTOR_NAME",
            "SEED_DOCTOR_PASSWORD",
        ]
        if _read_setting_raw("SEED_CREATE_ADMIN", env_map).lower() in {"1", "true", "yes", "on"}:
            seed_required.extend(["SEED_ADMIN_EMAIL", "SEED_ADMIN_NAME", "SEED_ADMIN_PASSWORD"])
        for var in seed_required:
            if not _read_setting_raw(var, env_map):
                missing.append(var)

        backend = active_settings.STORAGE_BACKEND
        if backend == "local":
            if not active_settings.ALLOW_LOCAL_STORAGE_IN_PRODUCTION:
                raise RuntimeError(
                    "STORAGE_BACKEND=local is not allowed in production without ALLOW_LOCAL_STORAGE_IN_PRODUCTION=true."
                )
            if not active_settings.UPLOAD_DIR.strip():
                missing.append("UPLOAD_DIR")
        elif backend == "s3":
            for var in ("S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"):
                if not _read_setting_raw(var, env_map):
                    missing.append(var)
        elif backend == "cloudinary":
            if not _read_setting_raw("CLOUDINARY_URL", env_map):
                for var in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
                    if not _read_setting_raw(var, env_map):
                        missing.append(var)

    if missing:
        unique_missing = list(dict.fromkeys(missing))
        raise RuntimeError(f"Missing required environment variable(s): {', '.join(unique_missing)}")

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    logger.info("step=validate_env status=ok env=%s elapsed_ms=%.1f", active_settings.active_env, elapsed_ms)


async def wait_for_database(
    db_url: str,
    *,
    timeout_seconds: float = DEFAULT_DB_WAIT_SECONDS,
) -> None:
    started = time.perf_counter()
    deadline = time.monotonic() + max(0.1, timeout_seconds)
    delay = 0.5
    attempt = 0
    last_exc: Exception | None = None
    target = _describe_db(db_url)

    engine = create_async_engine(db_url, poolclass=NullPool, echo=False)
    try:
        while True:
            attempt += 1
            try:
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                logger.info(
                    "step=db_wait status=ok target=%s attempts=%d elapsed_ms=%.1f",
                    target,
                    attempt,
                    elapsed_ms,
                )
                return
            except Exception as exc:
                last_exc = exc
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                sleep_for = min(delay, remaining)
                logger.warning(
                    "step=db_wait status=retrying target=%s attempt=%d sleep_s=%.1f error=%s",
                    target,
                    attempt,
                    sleep_for,
                    type(exc).__name__,
                )
                await asyncio.sleep(sleep_for)
                delay = min(delay * 2.0, 5.0)
    finally:
        await engine.dispose()

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    raise RuntimeError(
        f"Database at {target} did not become reachable within {timeout_seconds:.1f}s "
        f"(elapsed_ms={elapsed_ms:.1f}): {last_exc}"
    ) from last_exc


def build_alembic_config(db_url: str) -> AlembicConfig:
    ini_path = BACKEND_ROOT / "alembic.ini"
    if not ini_path.is_file():
        raise FileNotFoundError(f"Alembic config not found at {ini_path}")
    cfg = AlembicConfig(str(ini_path))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.set_main_option("path_separator", "os")
    cfg.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    cfg.set_main_option("sqlalchemy.url", db_url)
    cfg.attributes["sqlalchemy_url"] = db_url
    return cfg


async def _acquire_migration_lock(conn: AsyncConnection, timeout_seconds: float) -> None:
    deadline = time.monotonic() + max(0.1, timeout_seconds)
    waited_logged = False
    while True:
        locked = bool(
            await conn.scalar(text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": MIGRATION_LOCK_ID})
        )
        if locked:
            if waited_logged:
                logger.info("step=migration_lock status=acquired_after_wait lock_id=%d", MIGRATION_LOCK_ID)
            return
        if not waited_logged:
            logger.info(
                "step=migration_lock status=waiting lock_id=%d timeout_s=%.1f "
                "(another instance is holding the migration lock)",
                MIGRATION_LOCK_ID,
                timeout_seconds,
            )
            waited_logged = True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(
                f"Timed out after {timeout_seconds:.1f}s waiting for Postgres migration advisory lock {MIGRATION_LOCK_ID}."
            )
        await asyncio.sleep(min(0.5, remaining))


async def _release_migration_lock(conn: AsyncConnection) -> None:
    try:
        if conn.in_transaction():
            await conn.rollback()
        await conn.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": MIGRATION_LOCK_ID})
    except Exception:
        logger.exception("Failed to release migration advisory lock %d.", MIGRATION_LOCK_ID)


def _get_current_db_revisions(sync_conn) -> tuple[str, ...]:
    ctx = MigrationContext.configure(sync_conn)
    return ctx.get_current_heads()


def _validate_and_upgrade_sync(alembic_cfg: AlembicConfig, db_url: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    script = ScriptDirectory.from_config(alembic_cfg)
    heads = script.get_heads()
    if len(heads) > 1:
        raise RuntimeError(f"Multiple Alembic heads detected: {', '.join(heads)}. Merge migration heads before starting.")
    if not heads:
        raise RuntimeError("No Alembic migration heads found in alembic/versions.")
    code_head = heads[0]

    # Use a synchronous inspection query via AsyncConnection inside a temporary async engine on this worker thread
    async def _read_heads() -> tuple[str, ...]:
        eng = create_async_engine(db_url, poolclass=NullPool, echo=False)
        try:
            async with eng.connect() as conn:
                return await conn.run_sync(_get_current_db_revisions)
        finally:
            await eng.dispose()

    revs_before = asyncio.run(_read_heads())
    known_ancestors = {rev.revision for rev in script.iterate_revisions(code_head, "base")}
    for rev in revs_before:
        if rev not in known_ancestors:
            try:
                script.get_revision(rev)
                detail = "newer than or outside application head"
            except CommandError:
                detail = "unknown to application migrations (database is ahead of deployed code)"
            raise RuntimeError(
                f"Database revision {rev!r} is {detail} (code head={code_head!r}). "
                "Refusing to start older code against a newer database."
            )

    if set(revs_before) != {code_head}:
        alembic_command.upgrade(alembic_cfg, "head")

    revs_after = asyncio.run(_read_heads())
    return revs_before, revs_after


async def run_migrations_if_enabled(
    active_settings: Settings,
    *,
    lock_timeout_seconds: float = DEFAULT_LOCK_WAIT_SECONDS,
) -> dict[str, object]:
    started = time.perf_counter()
    if not active_settings.AUTO_MIGRATE:
        logger.warning("step=migrate status=skipped warning='AUTO_MIGRATE=false; skipping automatic Alembic upgrade.'")
        return {"status": "skipped"}

    db_url = active_settings.DATABASE_URL
    alembic_cfg = build_alembic_config(db_url)

    lock_engine = create_async_engine(
        db_url,
        poolclass=NullPool,
        isolation_level="AUTOCOMMIT",
        echo=False,
    )
    try:
        async with lock_engine.connect() as lock_conn:
            await _acquire_migration_lock(lock_conn, lock_timeout_seconds)
            try:
                revs_before, revs_after = await asyncio.to_thread(_validate_and_upgrade_sync, alembic_cfg, db_url)
            finally:
                await _release_migration_lock(lock_conn)
    finally:
        await lock_engine.dispose()

    before_label = ",".join(revs_before) if revs_before else "base"
    after_label = ",".join(revs_after) if revs_after else "base"
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    status_word = "up_to_date" if before_label == after_label else "upgraded"
    logger.info(
        "step=migrate status=%s before=%s after=%s elapsed_ms=%.1f",
        status_word,
        before_label,
        after_label,
        elapsed_ms,
    )
    return {"status": status_word, "before": revs_before, "after": revs_after}


async def run_seed_if_enabled(active_settings: Settings) -> dict[str, object]:
    started = time.perf_counter()
    should_seed = active_settings.is_production or active_settings.AUTO_SEED
    if not should_seed:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        logger.info(
            "step=seed status=skipped reason='ENVIRONMENT!=production and AUTO_SEED!=true' elapsed_ms=%.1f",
            elapsed_ms,
        )
        return {"status": "skipped"}

    seed_settings = active_settings.model_copy(
        update={
            "AUTO_SEED_ON_STARTUP": True,
            "AUTO_SEED_MODE": "production",
        }
    )
    seed_engine = create_async_engine(seed_settings.DATABASE_URL, poolclass=NullPool, echo=False)
    try:
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

        session_factory = async_sessionmaker(bind=seed_engine, class_=AsyncSession, expire_on_commit=False)
        res = await ensure_seeded_on_startup(seed_settings, session_factory=session_factory)
    finally:
        await seed_engine.dispose()

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    logger.info("step=seed status=%s elapsed_ms=%.1f", res.get("status"), elapsed_ms)
    return res


async def prepare_startup(
    active_settings: Settings,
    *,
    db_wait_timeout_seconds: float = DEFAULT_DB_WAIT_SECONDS,
    lock_timeout_seconds: float = DEFAULT_LOCK_WAIT_SECONDS,
) -> dict[str, object]:
    validate_required_env(active_settings)
    await wait_for_database(active_settings.DATABASE_URL, timeout_seconds=db_wait_timeout_seconds)
    mig_res = await run_migrations_if_enabled(active_settings, lock_timeout_seconds=lock_timeout_seconds)
    seed_res = await run_seed_if_enabled(active_settings)
    return {"migrations": mig_res, "seed": seed_res}


def is_render_env() -> bool:
    return bool(os.getenv("RENDER", "").strip())


def resolve_port(active_settings: Settings) -> str:
    raw_port = os.getenv("PORT")
    if raw_port is not None and raw_port.strip() != "":
        candidate = raw_port.strip()
    else:
        candidate = str(active_settings.PORT or 8000).strip()
    try:
        port_num = int(candidate)
    except ValueError as exc:
        raise ValueError(f"Invalid PORT value {candidate!r}: must be an integer between 1 and 65535.") from exc
    if not (1 <= port_num <= 65535):
        raise ValueError(f"Invalid PORT value {port_num}: must be between 1 and 65535.")
    return str(port_num)


def should_enable_reload(active_settings: Settings) -> bool:
    if is_render_env():
        return False
    if active_settings.active_env != "development":
        return False
    return bool(active_settings.LOCAL_DEV or active_settings.RELOAD)


def build_uvicorn_command(active_settings: Settings) -> list[str]:
    port = resolve_port(active_settings)
    reload_enabled = should_enable_reload(active_settings)
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        port,
    ]
    if reload_enabled:
        cmd.append("--reload")
    else:
        cmd.extend(["--workers", "1"])
    return cmd


def _exec_server(cmd: list[str], *, env_name: str, port: str, reload_enabled: bool) -> int:
    logger.info(
        "step=start_server env=%s host=0.0.0.0 port=%s workers=1 reload=%s cmd='%s'",
        env_name,
        port,
        str(reload_enabled).lower(),
        " ".join(cmd[1:]),
    )
    if os.name == "nt":
        return subprocess.call(cmd, cwd=str(BACKEND_ROOT))
    os.execvp(cmd[0], cmd)
    return 0


def main() -> int:
    os.chdir(BACKEND_ROOT)
    setup_logging()
    active_settings = get_settings()
    total_started = time.perf_counter()
    try:
        asyncio.run(prepare_startup(active_settings))
    except Exception:
        logger.exception("Startup preflight failed; server will not start.")
        return 1

    elapsed_ms = (time.perf_counter() - total_started) * 1000.0
    logger.info("step=preflight status=ready elapsed_ms=%.1f", elapsed_ms)
    port = resolve_port(active_settings)
    reload_enabled = should_enable_reload(active_settings)
    cmd = build_uvicorn_command(active_settings)
    return _exec_server(cmd, env_name=active_settings.active_env, port=port, reload_enabled=reload_enabled)


if __name__ == "__main__":
    sys.exit(main())
