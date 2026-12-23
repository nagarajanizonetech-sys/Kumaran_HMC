import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.db import Base
from scripts import start as start_script


async def _drop_public_schema(db_url: str) -> None:
    eng = create_async_engine(db_url, poolclass=NullPool, echo=False)
    try:
        async with eng.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
    finally:
        await eng.dispose()


async def _restore_clean_test_schema(test_engine) -> None:
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text(
                """
                CREATE OR REPLACE FUNCTION prevent_audit_logs_mutation()
                RETURNS TRIGGER AS $$
                BEGIN
                    RAISE EXCEPTION 'audit_logs is append-only: % is not allowed', TG_OP;
                END;
                $$ LANGUAGE plpgsql;
                """
            )
        )
        await conn.execute(
            text(
                """
                CREATE TRIGGER trg_audit_logs_immutable
                BEFORE UPDATE OR DELETE ON audit_logs
                FOR EACH ROW
                EXECUTE FUNCTION prevent_audit_logs_mutation();
                """
            )
        )


def test_validate_required_env_and_uvicorn_command(monkeypatch):
    # Empty DATABASE_URL names DATABASE_URL
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        start_script.validate_required_env(Settings(DATABASE_URL="", JWT_SECRET="x" * 32))

    # Production with missing seed and S3 storage vars names missing vars without values
    monkeypatch.delenv("SEED_RECEPTION_EMAIL", raising=False)
    monkeypatch.delenv("S3_BUCKET", raising=False)
    monkeypatch.setenv("JWT_SECRET", "prod-secret-value-at-least-32-chars-long")
    with patch("scripts.start._load_env_map", return_value={}):
        with pytest.raises(RuntimeError) as exc_info:
            start_script.validate_required_env(
                Settings(
                    ENVIRONMENT="production",
                    APP_ENV="production",
                    STORAGE_BACKEND="s3",
                    JWT_SECRET="prod-secret-value-at-least-32-chars-long",
                )
            )
        msg = str(exc_info.value)
        assert "SEED_RECEPTION_EMAIL" in msg
        assert "S3_BUCKET" in msg
        assert "prod-secret-value-at-least-32-chars-long" not in msg

    # Reload flag only in development
    dev_cmd = start_script.build_uvicorn_command(Settings(ENVIRONMENT="development", APP_ENV="development", PORT=8000))
    assert "--reload" in dev_cmd
    prod_cmd = start_script.build_uvicorn_command(Settings(ENVIRONMENT="production", APP_ENV="production", PORT=9000))
    assert "--reload" not in prod_cmd
    assert "9000" in prod_cmd


@pytest.mark.asyncio
async def test_start_script_migrations_lock_ahead_heads_and_failure(test_engine, monkeypatch, caplog):
    db_url = str(test_engine.url.render_as_string(hide_password=False))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("AUTO_MIGRATE", "true")
    monkeypatch.setenv("AUTO_SEED", "false")

    dev_settings = Settings(
        ENVIRONMENT="development",
        APP_ENV="development",
        DATABASE_URL=db_url,
        AUTO_MIGRATE=True,
        AUTO_SEED=False,
    )

    try:
        # 1. Empty database migrates to head cleanly
        await _drop_public_schema(db_url)
        first = await start_script.prepare_startup(dev_settings, db_wait_timeout_seconds=10.0, lock_timeout_seconds=10.0)
        assert first["migrations"]["status"] == "upgraded"
        assert first["migrations"]["before"] == ()
        assert first["migrations"]["after"] != ()

        # 2. Second run is an idempotent no-op
        second = await start_script.prepare_startup(dev_settings, db_wait_timeout_seconds=10.0, lock_timeout_seconds=10.0)
        assert second["migrations"]["status"] == "up_to_date"
        assert second["migrations"]["before"] == second["migrations"]["after"]

        # 3. Simultaneous starts serialize with advisory lock and migrate cleanly once
        await _drop_public_schema(db_url)
        r1, r2 = await asyncio.gather(
            start_script.run_migrations_if_enabled(dev_settings, lock_timeout_seconds=15.0),
            start_script.run_migrations_if_enabled(dev_settings, lock_timeout_seconds=15.0),
        )
        statuses = sorted([str(r1["status"]), str(r2["status"])])
        assert statuses == ["up_to_date", "upgraded"]

        # 4. AUTO_MIGRATE=false skips with a clear warning
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.start"):
            skip_res = await start_script.run_migrations_if_enabled(
                Settings(ENVIRONMENT="development", DATABASE_URL=db_url, AUTO_MIGRATE=False)
            )
        assert skip_res == {"status": "skipped"}
        assert "AUTO_MIGRATE=false" in caplog.text

        # 5. Multiple Alembic heads fail with a clear message listing heads
        fake_script = SimpleNamespace(get_heads=lambda: ["head_one_111", "head_two_222"])
        with patch("scripts.start.ScriptDirectory.from_config", return_value=fake_script):
            with pytest.raises(RuntimeError, match="Multiple Alembic heads detected: head_one_111, head_two_222"):
                await start_script.run_migrations_if_enabled(dev_settings, lock_timeout_seconds=5.0)

        # 6. Database ahead of code revision is refused cleanly without altering alembic_version
        eng = create_async_engine(db_url, poolclass=NullPool, echo=False)
        try:
            async with eng.begin() as conn:
                orig_rev = await conn.scalar(text("SELECT version_num FROM alembic_version"))
                await conn.execute(text("UPDATE alembic_version SET version_num = 'newer9999ahead'"))
        finally:
            await eng.dispose()

        with pytest.raises(RuntimeError, match="newer9999ahead"):
            await start_script.run_migrations_if_enabled(dev_settings, lock_timeout_seconds=5.0)

        # Restore original revision and confirm lock was released after failure above
        eng = create_async_engine(db_url, poolclass=NullPool, echo=False)
        try:
            async with eng.begin() as conn:
                assert await conn.scalar(text("SELECT version_num FROM alembic_version")) == "newer9999ahead"
                await conn.execute(text("UPDATE alembic_version SET version_num = :r"), {"r": orig_rev})
        finally:
            await eng.dispose()

        # Verify lock was released after failure by immediately running migrations again cleanly
        after_fail = await start_script.run_migrations_if_enabled(dev_settings, lock_timeout_seconds=5.0)
        assert after_fail["status"] == "up_to_date"
    finally:
        await _restore_clean_test_schema(test_engine)


def test_start_script_main_stops_on_failing_migration_and_never_starts_server(test_engine, monkeypatch):
    db_url = str(test_engine.url.render_as_string(hide_password=False))
    dev_settings = Settings(
        ENVIRONMENT="development",
        APP_ENV="development",
        DATABASE_URL=db_url,
        AUTO_MIGRATE=True,
        AUTO_SEED=False,
    )
    try:
        asyncio.run(_drop_public_schema(db_url))
        with (
            patch("scripts.start.get_settings", return_value=dev_settings),
            patch("scripts.start._validate_and_upgrade_sync", side_effect=RuntimeError("simulated migration boom")),
            patch("scripts.start._exec_server") as exec_mock,
        ):
            exit_code = start_script.main()
            assert exit_code == 1
            exec_mock.assert_not_called()

        # Confirm lock was released in the finally block after failure
        after = asyncio.run(start_script.run_migrations_if_enabled(dev_settings, lock_timeout_seconds=5.0))
        assert after["status"] == "upgraded"
    finally:
        asyncio.run(_restore_clean_test_schema(test_engine))
