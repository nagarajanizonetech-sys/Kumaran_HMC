import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.db import Base
from app.main import create_app
from app.models.auth import DepartmentModel, User
from app.models.clinic import Counter, FeeSetting, Patient
from app.models.extras import ExamCatalogNode, MedicineCatalogItem, PastHistoryCatalogItem
from app.services.auto_seed import ensure_seeded_on_startup


async def _recreate_clean_schema(test_engine, *, stamp_alembic: bool = False) -> None:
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
        if stamp_alembic:
            await conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            await conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('c3d4e5f6a7b8')"))


@pytest.mark.asyncio
async def test_auto_seed_migration_guards_failure_propagation_lock_release_and_concurrency(
    test_engine, db_session, monkeypatch
):
    session_factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        # 1. Disabled setting skips seeding
        disabled_res = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=False), db_session=db_session)
        assert disabled_res == {"status": "disabled"}

        # 2. Completely empty Postgres (no migrations applied) gives clear message, never aborted-tx error
        async with test_engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))

        async with session_factory() as empty_sess:
            with pytest.raises(RuntimeError, match="Database migrations not applied"):
                await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=empty_sess)

        # 3. Partially migrated DB (alembic_version present, required table missing) gives clear error naming table
        await _recreate_clean_schema(test_engine, stamp_alembic=True)
        async with test_engine.begin() as conn:
            await conn.execute(text("DROP TABLE past_history_catalog"))

        async with session_factory() as partial_sess:
            with pytest.raises(RuntimeError, match="past_history_catalog"):
                await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=partial_sess)

        # 4. Recreate migrated schema with alembic_version stamped
        await _recreate_clean_schema(test_engine, stamp_alembic=True)

        # 5. Failing seed step propagates ORIGINAL exception & releases advisory lock cleanly
        with (
            patch("app.services.auto_seed._has_required_seed_env", return_value=True),
            patch("app.services.auto_seed.run_production_seed", side_effect=RuntimeError("boom from seed step")),
        ):
            async with session_factory() as fail_sess:
                with pytest.raises(RuntimeError, match="boom from seed step"):
                    await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=fail_sess)

        # Lock MUST be released and connection usable after rollback; next call must NOT block or fail
        monkeypatch.setenv("SEED_RECEPTION_EMAIL", "rec.concurrent@example.test")
        monkeypatch.setenv("SEED_RECEPTION_NAME", "Concurrent Reception")
        monkeypatch.setenv("SEED_RECEPTION_PASSWORD", "ConcurRec#2027")
        monkeypatch.setenv("SEED_DOCTOR_EMAIL", "doc.concurrent@example.test")
        monkeypatch.setenv("SEED_DOCTOR_NAME", "Dr. Concurrent Ortho")
        monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "ConcurDoc#2027")
        monkeypatch.setenv("SEED_CONSULTATION_FEE", "750")

        # 6. Two concurrent startups seed only ONCE (pg_advisory_xact_lock serializes them cleanly)
        res1, res2 = await asyncio.gather(
            ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), session_factory=session_factory),
            ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), session_factory=session_factory),
        )
        statuses = sorted([str(res1["status"]), str(res2["status"])])
        assert statuses == ["already_initialized", "seeded_production"]

        async with session_factory() as verify_sess:
            assert int(await verify_sess.scalar(select(func.count(User.id))) or 0) == 2
            assert int(await verify_sess.scalar(select(func.count(MedicineCatalogItem.id))) or 0) > 0
            assert int(await verify_sess.scalar(select(func.count(PastHistoryCatalogItem.id))) or 0) > 0

        # 7. Missing SEED_* vars in production raises cleanly on empty DB; in dev seeds reference catalogs only
        await _recreate_clean_schema(test_engine, stamp_alembic=True)
        monkeypatch.delenv("SEED_RECEPTION_EMAIL", raising=False)
        monkeypatch.delenv("SEED_RECEPTION_PASSWORD", raising=False)
        monkeypatch.delenv("SEED_DOCTOR_EMAIL", raising=False)
        monkeypatch.delenv("SEED_DOCTOR_PASSWORD", raising=False)

        with patch("app.services.auto_seed._load_dotenv_map", return_value={}):
            async with session_factory() as prod_missing_sess:
                with pytest.raises(ValueError, match="SEED_RECEPTION_EMAIL"):
                    await ensure_seeded_on_startup(
                        Settings(ENVIRONMENT="production", APP_ENV="production", AUTO_SEED_ON_STARTUP=True),
                        db_session=prod_missing_sess,
                    )

            async with session_factory() as dev_ref_sess:
                ref_only = await ensure_seeded_on_startup(
                    Settings(ENVIRONMENT="development", APP_ENV="development", AUTO_SEED_ON_STARTUP=True),
                    db_session=dev_ref_sess,
                )
            assert ref_only["status"] == "seeded_reference_only"

        # 8. Seed full users, add patient, re-run -> skipped; drop reference rows -> restored without touching patients/users
        monkeypatch.setenv("SEED_RECEPTION_EMAIL", "rec.autoseed@example.test")
        monkeypatch.setenv("SEED_RECEPTION_NAME", "Auto Reception")
        monkeypatch.setenv("SEED_RECEPTION_PASSWORD", "AutoRecPass#2027")
        monkeypatch.setenv("SEED_DOCTOR_EMAIL", "doc.autoseed@example.test")
        monkeypatch.setenv("SEED_DOCTOR_NAME", "Dr. Auto Ortho")
        monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "AutoDocPass#2027")

        async with session_factory() as full_sess:
            seeded = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=full_sess)
            assert seeded["status"] == "seeded_production"

        async with session_factory() as pt_sess:
            async with pt_sess.begin():
                pt_sess.add(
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

        async with session_factory() as skip_sess:
            assert (await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=skip_sess)) == {
                "status": "already_initialized"
            }

        async with session_factory() as drop_ref_sess:
            async with drop_ref_sess.begin():
                await drop_ref_sess.execute(delete(Counter))
                await drop_ref_sess.execute(delete(FeeSetting))

        async with session_factory() as restore_sess:
            restored = await ensure_seeded_on_startup(Settings(AUTO_SEED_ON_STARTUP=True), db_session=restore_sess)
            assert restored["status"] == "restored_reference_data"

        async with session_factory() as chk_sess:
            assert int(await chk_sess.scalar(select(func.count(DepartmentModel.id))) or 0) == 1
            assert int(await chk_sess.scalar(select(func.count(Counter.name))) or 0) > 0
            assert int(await chk_sess.scalar(select(func.count(FeeSetting.department))) or 0) == 1
            assert int(await chk_sess.scalar(select(func.count(Patient.id))) or 0) == 1
            assert int(await chk_sess.scalar(select(func.count(User.id))) or 0) == 2
            assert int(await chk_sess.scalar(select(func.count(ExamCatalogNode.id))) or 0) > 0
    finally:
        await _recreate_clean_schema(test_engine, stamp_alembic=False)


@pytest.mark.asyncio
async def test_fastapi_lifespan_invokes_startup_auto_seed_and_disposes_engine():
    called = False
    disposed = False

    async def fake_ensure(_settings):
        nonlocal called
        called = True
        return {"status": "already_initialized"}

    async def fake_dispose():
        nonlocal disposed
        disposed = True

    with (
        patch("app.main.ensure_seeded_on_startup", side_effect=fake_ensure),
        patch("app.main.engine", SimpleNamespace(dispose=fake_dispose)),
    ):
        app = create_app()
        async with app.router.lifespan_context(app):
            pass
    assert called is True
    assert disposed is True
