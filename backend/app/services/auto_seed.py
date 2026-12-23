from __future__ import annotations

import logging

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.db import AsyncSessionLocal
from app.models.auth import DepartmentModel, User
from app.models.clinic import ClinicSetting, Counter, FeeSetting
from app.models.extras import ExamCatalogNode, PastHistoryCatalogItem
from scripts.seed import seed_all
from scripts.seed_production import (
    _env_var,
    _load_dotenv_map,
    _parse_consultation_fee,
    ensure_reference_data,
    run_production_seed,
)

logger = logging.getLogger(__name__)
_ADVISORY_LOCK_ID = 88442211

_REQUIRED_SEED_TABLES: tuple[str, ...] = (
    "users",
    "departments",
    "fee_settings",
    "clinic_settings",
    "counters",
    "medicine_catalog",
    "charge_catalog",
    "body_region_templates",
    "exam_catalog_nodes",
    "investigation_catalog",
    "investigation_rules",
    "past_history_catalog",
)

_REQUIRED_USER_ENV_VARS: tuple[str, ...] = (
    "SEED_RECEPTION_EMAIL",
    "SEED_RECEPTION_NAME",
    "SEED_RECEPTION_PASSWORD",
    "SEED_DOCTOR_EMAIL",
    "SEED_DOCTOR_NAME",
    "SEED_DOCTOR_PASSWORD",
)


def _has_required_seed_env(dotenv_map: dict[str, str]) -> bool:
    return all(bool(_env_var(name, dotenv_map)) for name in _REQUIRED_USER_ENV_VARS)


async def _assert_migrations_applied(db: AsyncSession) -> None:
    alembic_reg = await db.scalar(text("SELECT to_regclass('alembic_version')"))
    if alembic_reg is None:
        raise RuntimeError(
            "Database migrations not applied: missing 'alembic_version' table. "
            "Run 'alembic upgrade head' before starting the app."
        )

    applied_version = await db.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
    if not applied_version:
        raise RuntimeError(
            "Database migrations not applied: 'alembic_version' has no applied revision. "
            "Run 'alembic upgrade head' before starting the app."
        )

    missing_tables: list[str] = []
    for table_name in _REQUIRED_SEED_TABLES:
        reg = await db.scalar(text("SELECT to_regclass(:table_name)"), {"table_name": table_name})
        if reg is None:
            missing_tables.append(table_name)

    if missing_tables:
        raise RuntimeError(
            "Database migrations not applied: missing required table(s) "
            f"{', '.join(missing_tables)}. Run 'alembic upgrade head' before starting the app."
        )


async def _run_auto_seed_tx(db: AsyncSession, active_settings: Settings) -> dict[str, object]:
    await db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _ADVISORY_LOCK_ID})
    await _assert_migrations_applied(db)

    user_count = int(await db.scalar(select(func.count(User.id))) or 0)
    dept_count = int(await db.scalar(select(func.count(DepartmentModel.id))) or 0)
    fee_count = int(await db.scalar(select(func.count(FeeSetting.department))) or 0)
    bmi_row = await db.scalar(select(ClinicSetting.key).where(ClinicSetting.key == "bmi_scheme"))
    counter_count = int(await db.scalar(select(func.count(Counter.name))) or 0)
    exam_count = int(await db.scalar(select(func.count(ExamCatalogNode.id))) or 0)
    ph_count = int(await db.scalar(select(func.count(PastHistoryCatalogItem.id))) or 0)

    missing_reference = (
        dept_count == 0
        or fee_count == 0
        or bmi_row is None
        or counter_count == 0
        or exam_count == 0
        or ph_count == 0
    )

    if user_count > 0 and not missing_reference:
        logger.debug("Startup seed check: database already initialized; skipping.")
        return {"status": "already_initialized"}

    dotenv_map = _load_dotenv_map()

    if user_count == 0:
        if active_settings.AUTO_SEED_MODE == "demo":
            if active_settings.is_production:
                raise RuntimeError("AUTO_SEED_MODE=demo cannot run when ENVIRONMENT is production.")
            await seed_all(db_session=db)
            logger.info("Auto-seeded database with demo seed data on startup.")
            return {"status": "seeded_demo"}

        if active_settings.is_production or _has_required_seed_env(dotenv_map):
            summary = await run_production_seed(allow_existing_data=True, db_session=db)
            logger.info("Auto-seeded empty database on startup: %s", summary)
            return {"status": "seeded_production", "summary": summary}

        missing_vars = [name for name in _REQUIRED_USER_ENV_VARS if not _env_var(name, dotenv_map)]
        fee = _parse_consultation_fee(_env_var("SEED_CONSULTATION_FEE", dotenv_map))
        ref_summary = await ensure_reference_data(db, consultation_fee=fee)
        logger.warning(
            "Auto-seed created reference data without user accounts (missing %s). "
            "Configure SEED_RECEPTION_* and SEED_DOCTOR_* in .env to auto-create logins.",
            ", ".join(missing_vars),
        )
        return {
            "status": "seeded_reference_only",
            "reason": f"Missing required environment variable(s): {', '.join(missing_vars)}",
            "summary": ref_summary,
        }

    # Users already exist, but reference tables/counters are missing: restore only missing reference data
    fee = _parse_consultation_fee(_env_var("SEED_CONSULTATION_FEE", dotenv_map))
    ref_summary = await ensure_reference_data(db, consultation_fee=fee)
    logger.info("Auto-restored missing reference seed data on startup: %s", ref_summary)
    return {"status": "restored_reference_data", "summary": ref_summary}


async def ensure_seeded_on_startup(
    active_settings: Settings,
    db_session: AsyncSession | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> dict[str, object]:
    """Automatically seed baseline reference data and logins on startup when missing."""
    if not active_settings.AUTO_SEED_ON_STARTUP:
        return {"status": "disabled"}

    if db_session is not None:
        if db_session.in_transaction():
            raise RuntimeError(
                "ensure_seeded_on_startup requires a session without an active transaction "
                "so pg_advisory_xact_lock spans an atomic transaction."
            )
        try:
            async with db_session.begin():
                return await _run_auto_seed_tx(db_session, active_settings)
        except Exception:
            logger.exception("Startup auto-seed failed.")
            raise

    factory = session_factory or AsyncSessionLocal
    async with factory() as db:
        try:
            async with db.begin():
                return await _run_auto_seed_tx(db, active_settings)
        except Exception:
            logger.exception("Startup auto-seed failed.")
            raise
