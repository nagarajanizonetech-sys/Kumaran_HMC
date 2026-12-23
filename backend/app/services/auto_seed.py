from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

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


async def ensure_seeded_on_startup(
    active_settings: Settings,
    db_session: AsyncSession | None = None,
) -> dict[str, object]:
    """Automatically seed baseline reference data and logins on startup when missing."""
    if not active_settings.AUTO_SEED_ON_STARTUP:
        return {"status": "disabled"}

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    try:
        await db.execute(text("SELECT pg_advisory_lock(:lock_id)"), {"lock_id": _ADVISORY_LOCK_ID})
        try:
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

            if user_count == 0:
                if active_settings.AUTO_SEED_MODE == "demo":
                    if active_settings.is_production:
                        raise RuntimeError("AUTO_SEED_MODE=demo cannot run when ENVIRONMENT is production.")
                    await seed_all()
                    logger.info("Auto-seeded database with demo seed data on startup.")
                    return {"status": "seeded_demo"}

                try:
                    summary = await run_production_seed(allow_existing_data=True, db_session=db)
                    if owns_session:
                        await db.commit()
                    else:
                        await db.flush()
                    logger.info("Auto-seeded empty database on startup: %s", summary)
                    return {"status": "seeded_production", "summary": summary}
                except ValueError as exc:
                    # Missing SEED_* user credentials: still seed non-secret reference catalogs,
                    # and fail fast in production or warn clearly in development.
                    await db.rollback()
                    if active_settings.is_production:
                        logger.error("Startup auto-seed failed: %s", exc)
                        raise
                    dotenv_map = _load_dotenv_map()
                    try:
                        fee = _parse_consultation_fee(_env_var("SEED_CONSULTATION_FEE", dotenv_map))
                    except ValueError:
                        fee = Decimal("0.00")
                    ref_summary = await ensure_reference_data(db, consultation_fee=fee)
                    if owns_session:
                        await db.commit()
                    else:
                        await db.flush()
                    logger.warning(
                        "Auto-seed created reference data without user accounts (%s). "
                        "Configure SEED_RECEPTION_* and SEED_DOCTOR_* in .env to auto-create logins.",
                        exc,
                    )
                    return {"status": "seeded_reference_only", "reason": str(exc), "summary": ref_summary}

            # Users already exist, but reference tables/counters are missing: restore only missing reference data
            dotenv_map = _load_dotenv_map()
            try:
                fee = _parse_consultation_fee(_env_var("SEED_CONSULTATION_FEE", dotenv_map))
            except ValueError:
                fee = Decimal("0.00")
            ref_summary = await ensure_reference_data(db, consultation_fee=fee)
            if owns_session:
                await db.commit()
            else:
                await db.flush()
            logger.info("Auto-restored missing reference seed data on startup: %s", ref_summary)
            return {"status": "restored_reference_data", "summary": ref_summary}
        finally:
            await db.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": _ADVISORY_LOCK_ID})
    finally:
        if owns_session:
            await db.close()
