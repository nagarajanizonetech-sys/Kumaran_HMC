from datetime import date
from unittest.mock import patch

import pytest
from sqlalchemy import delete, func, select, text

from app.core.config import Settings
from app.core.db import Base
from app.main import create_app
from app.models.auth import DepartmentModel, User
from app.models.clinic import Counter, FeeSetting, Patient
from app.models.extras import ExamCatalogNode, MedicineCatalogItem, PastHistoryCatalogItem
from app.services.auto_seed import ensure_seeded_on_startup


async def _recreate_clean_schema(test_engine) -> None:
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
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


@pytest.mark.asyncio
async def test_auto_seed_on_startup_behavior(test_engine, db_session, monkeypatch):
    # Reset schema cleanly for isolated bootstrap checks and restore empty schema afterward
    await _recreate_clean_schema(test_engine)
    try:
        # 1. Disabled setting skips seeding
        disabled_res = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=False), db_session=db_session)
        assert disabled_res == {"status": "disabled"}
        assert int(await db_session.scalar(select(func.count(User.id))) or 0) == 0

        # 2. Missing SEED_* vars in production raises cleanly on empty DB
        monkeypatch.delenv("SEED_RECEPTION_EMAIL", raising=False)
        monkeypatch.delenv("SEED_RECEPTION_PASSWORD", raising=False)
        monkeypatch.delenv("SEED_DOCTOR_EMAIL", raising=False)
        monkeypatch.delenv("SEED_DOCTOR_PASSWORD", raising=False)
        with patch("app.services.auto_seed._load_dotenv_map", return_value={}):
            with pytest.raises(ValueError, match="SEED_RECEPTION_EMAIL"):
                await ensure_seeded_on_startup(
                    Settings(ENVIRONMENT="production", APP_ENV="production", AUTO_SEED_ON_STARTUP=True),
                    db_session=db_session,
                )

        # 3. Missing SEED_* vars in development seeds reference catalogs cleanly without failing startup
        with patch("app.services.auto_seed._load_dotenv_map", return_value={}):
            ref_only = await ensure_seeded_on_startup(
                Settings(ENVIRONMENT="development", APP_ENV="development", AUTO_SEED_ON_STARTUP=True),
                db_session=db_session,
            )
        await db_session.commit()
        assert ref_only["status"] == "seeded_reference_only"
        assert int(await db_session.scalar(select(func.count(DepartmentModel.id))) or 0) == 1
        assert int(await db_session.scalar(select(func.count(ExamCatalogNode.id))) or 0) > 0
        assert int(await db_session.scalar(select(func.count(User.id))) or 0) == 0

        # 4. With valid SEED_* vars on 0-user DB, auto-seeds users and remaining state cleanly
        monkeypatch.setenv("SEED_RECEPTION_EMAIL", "rec.autoseed@example.test")
        monkeypatch.setenv("SEED_RECEPTION_NAME", "Auto Reception")
        monkeypatch.setenv("SEED_RECEPTION_PASSWORD", "AutoRecPass#2027")
        monkeypatch.setenv("SEED_DOCTOR_EMAIL", "doc.autoseed@example.test")
        monkeypatch.setenv("SEED_DOCTOR_NAME", "Dr. Auto Ortho")
        monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "AutoDocPass#2027")
        monkeypatch.setenv("SEED_CONSULTATION_FEE", "750")

        seeded = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=db_session)
        await db_session.commit()
        assert seeded["status"] == "seeded_production"
        assert int(await db_session.scalar(select(func.count(User.id))) or 0) == 2
        assert int(await db_session.scalar(select(func.count(MedicineCatalogItem.id))) or 0) > 0
        assert int(await db_session.scalar(select(func.count(PastHistoryCatalogItem.id))) or 0) > 0

        # 5. Adding clinic patient data + running startup again skips without modifying data or failing
        db_session.add(
            Patient(
                id="UHID-9999",
                full_name="Existing Clinic Patient",
                date_of_birth=date(1990, 1, 1),
                gender="Male",
                phone="9988776655",
                address="10 Clinic Rd",
                area="Woraiyur",
                departments=["orthopaedics"],
            )
        )
        await db_session.commit()

        second_run = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=db_session)
        assert second_run == {"status": "already_initialized"}

        # 6. If reference tables (e.g., counters & fee_settings) are accidentally cleared while users exist,
        # startup restores reference data without touching users or patients.
        await db_session.execute(delete(Counter))
        await db_session.execute(delete(FeeSetting))
        await db_session.commit()

        restored = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=db_session)
        await db_session.commit()
        assert restored["status"] == "restored_reference_data"
        assert int(await db_session.scalar(select(func.count(Counter.name))) or 0) > 0
        assert int(await db_session.scalar(select(func.count(FeeSetting.department))) or 0) == 1
        assert int(await db_session.scalar(select(func.count(Patient.id))) or 0) == 1
        assert int(await db_session.scalar(select(func.count(User.id))) or 0) == 2
    finally:
        await db_session.close()
        await _recreate_clean_schema(test_engine)


@pytest.mark.asyncio
async def test_fastapi_lifespan_invokes_startup_auto_seed():
    called = False

    async def fake_ensure(_settings):
        nonlocal called
        called = True
        return {"status": "already_initialized"}

    with patch("app.main.ensure_seeded_on_startup", side_effect=fake_ensure):
        app = create_app()
        async with app.router.lifespan_context(app):
            pass
    assert called is True
