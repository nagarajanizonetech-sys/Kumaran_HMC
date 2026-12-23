import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import normalize_async_database_url
from app.core.db import Base
from app.core.security import hash_token, verify_password
from app.models.auth import AuditLog, DepartmentModel, RefreshToken, User
from app.models.clinic import Counter, FeeSetting, Invoice, Patient, QueueEntry, Visit
from app.models.extras import ChargeCatalogItem, Document, MedicineCatalogItem
from app.services.counters import next_daily_token, next_invoice_id, next_uhid
from app.services.storage import S3StorageBackend
from scripts.clear_data import run_clear_data
from scripts.seed_production import run_production_seed

BACKEND_DIR = Path(__file__).resolve().parent.parent


def test_normalize_async_database_url_for_render():
    assert (
        normalize_async_database_url("postgres://user:pass@dpg-123.oregon-postgres.render.com/orthonova?sslmode=require")
        == "postgresql+asyncpg://user:pass@dpg-123.oregon-postgres.render.com/orthonova?ssl=require"
    )
    assert (
        normalize_async_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+asyncpg://user:pass@host:5432/db"
    )


@pytest.mark.asyncio
async def test_s3_document_storage_roundtrip_and_delete_all():
    store: dict[tuple[str, str], dict] = {}

    class _FakeBody:
        def __init__(self, data: bytes) -> None:
            self._data = data

        def iter_chunks(self, chunk_size: int = 1024):
            for i in range(0, len(self._data), chunk_size):
                yield self._data[i : i + chunk_size]

        def close(self) -> None:
            return None

    class _FakePaginator:
        def paginate(self, Bucket: str, Prefix: str = ""):
            contents = [
                {"Key": k}
                for (b, k) in sorted(store)
                if b == Bucket and k.startswith(Prefix)
            ]
            yield {"Contents": contents}

    class _FakeBotoClient:
        def upload_fileobj(self, Fileobj, Bucket: str, Key: str, ExtraArgs=None):
            data = Fileobj.read()
            store[(Bucket, Key)] = {"data": data, "ct": (ExtraArgs or {}).get("ContentType", "application/octet-stream")}

        def get_object(self, Bucket: str, Key: str, Range: str | None = None):
            from botocore.exceptions import ClientError

            item = store.get((Bucket, Key))
            if not item:
                raise ClientError({"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetObject")
            data = item["data"]
            if Range and Range.startswith("bytes="):
                s, _, e = Range[6:].partition("-")
                start = int(s)
                end = int(e)
                sliced = data[start : end + 1]
                return {"Body": _FakeBody(sliced), "ContentLength": len(sliced), "ContentRange": f"bytes {start}-{end}/{len(data)}"}
            return {"Body": _FakeBody(data), "ContentLength": len(data)}

        def head_object(self, Bucket: str, Key: str):
            from botocore.exceptions import ClientError

            if (Bucket, Key) not in store:
                raise ClientError({"Error": {"Code": "NotFound"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
            return {}

        def head_bucket(self, Bucket: str):
            return {}

        def delete_object(self, Bucket: str, Key: str):
            store.pop((Bucket, Key), None)
            return {}

        def delete_objects(self, Bucket: str, Delete: dict):
            deleted = []
            for obj in Delete.get("Objects", []):
                store.pop((Bucket, obj["Key"]), None)
                deleted.append({"Key": obj["Key"]})
            return {"Deleted": deleted}

        def get_paginator(self, name: str):
            assert name == "list_objects_v2"
            return _FakePaginator()

    s3 = S3StorageBackend(
        bucket="clinic-private-docs",
        access_key_id="AKIA_TEST",
        secret_access_key="SECRET_TEST_KEY",
        region="auto",
        endpoint_url="https://r2.example.test",
        prefix="documents",
        boto_client=_FakeBotoClient(),
    )

    await s3.put("patients/UHID-1001/a1.pdf", b"pdf-bytes-123", "application/pdf", 13)
    assert await s3.exists("patients/UHID-1001/a1.pdf") is True
    stream, length, total = await s3.open("patients/UHID-1001/a1.pdf")
    read_back = b"".join([chunk async for chunk in stream])
    assert read_back == b"pdf-bytes-123"
    assert length == 13
    assert total == 13

    r_stream, r_len, r_total = await s3.open("patients/UHID-1001/a1.pdf", byte_range=(4, 8))
    assert b"".join([chunk async for chunk in r_stream]) == b"bytes"
    assert r_len == 5
    assert r_total == 13

    await s3.put("patients/UHID-1001/b2.jpg", b"img-bytes-456", "image/jpeg", 13)
    assert sorted(await s3.list_keys("patients/")) == ["patients/UHID-1001/a1.pdf", "patients/UHID-1001/b2.jpg"]
    deleted_count = await s3.delete_prefix("patients/")
    assert deleted_count == 2
    assert store == {}
    with pytest.raises(FileNotFoundError):
        await s3.open("patients/UHID-1001/a1.pdf")


@pytest.mark.asyncio
async def test_seed_production_and_clear_data_workflow(test_engine, db_session: AsyncSession, monkeypatch):
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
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

    rec_pass_1 = "StrongRecPass#2026"
    doc_pass_1 = "StrongDocPass#2026"
    rec_pass_2 = "RotatedRecPass#2027"
    doc_pass_2 = "RotatedDocPass#2027"

    monkeypatch.setenv("SEED_RECEPTION_EMAIL", "rec.clinic@example.test")
    monkeypatch.setenv("SEED_RECEPTION_NAME", "Clinic Reception")
    monkeypatch.setenv("SEED_RECEPTION_PASSWORD", rec_pass_1)
    monkeypatch.setenv("SEED_DOCTOR_EMAIL", "doc.clinic@example.test")
    monkeypatch.setenv("SEED_DOCTOR_NAME", "Dr. Ortho Prod")
    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", doc_pass_1)
    monkeypatch.setenv("SEED_CREATE_ADMIN", "false")
    monkeypatch.setenv("SEED_CONSULTATION_FEE", "0")
    monkeypatch.setenv("SEED_MUST_CHANGE_PASSWORD", "true")

    # 1. Missing env var check
    monkeypatch.delenv("SEED_DOCTOR_PASSWORD")
    with pytest.raises(ValueError, match="SEED_DOCTOR_PASSWORD"):
        await run_production_seed(db_session=db_session)

    # 2. Weak password rejection (short, equal to email, common)
    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "short")
    with pytest.raises(ValueError, match="SEED_DOCTOR_PASSWORD"):
        await run_production_seed(db_session=db_session)

    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "doc.clinic@example.test")
    with pytest.raises(ValueError, match="SEED_DOCTOR_PASSWORD"):
        await run_production_seed(db_session=db_session)

    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "password1234")
    with pytest.raises(ValueError, match="SEED_DOCTOR_PASSWORD"):
        await run_production_seed(db_session=db_session)

    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", doc_pass_1)

    # 3. Run production seed cleanly
    summary1 = await run_production_seed(db_session=db_session)
    assert "created" in str(summary1["receptionUser"])
    assert "created" in str(summary1["doctorUser"])
    assert "skipped" in str(summary1["adminUser"])
    assert summary1["starterMedicinesAdded"] > 0
    assert summary1["starterChargesAdded"] > 0

    users = (await db_session.scalars(select(User).order_by(User.role.asc()))).all()
    assert len(users) == 2
    assert {u.role for u in users} == {"reception", "orthopaedics"}
    assert all(u.must_change_password is True for u in users)
    assert int(await db_session.scalar(select(func.count(Patient.id))) or 0) == 0
    assert int(await db_session.scalar(select(func.count(Visit.id))) or 0) == 0
    assert int(await db_session.scalar(select(func.count(DepartmentModel.id))) or 0) == 1
    fee = await db_session.scalar(select(FeeSetting).where(FeeSetting.department == "orthopaedics"))
    assert fee is not None and float(fee.amount) == 0.0

    # Verify counters start so first generated IDs are UHID-1001, INV-3401, O-101
    pat_ctr = await db_session.scalar(select(Counter).where(Counter.name == "patient"))
    assert pat_ctr is not None and pat_ctr.value == 1000

    # 4. Run second time -> idempotent, password NOT changed even when env password changes
    monkeypatch.setenv("SEED_RECEPTION_PASSWORD", rec_pass_2)
    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", doc_pass_2)
    summary2 = await run_production_seed(db_session=db_session)
    assert "kept" in str(summary2["receptionUser"])
    assert "kept" in str(summary2["doctorUser"])
    assert summary2["starterMedicinesAdded"] == 0

    doc_user = await db_session.scalar(select(User).where(User.email == "doc.clinic@example.test"))
    assert doc_user is not None and verify_password(doc_pass_1, doc_user.password_hash)

    # 5. Add a refresh token and run with reset_passwords=True -> password updated & token revoked
    rt = RefreshToken(
        id=f"RT-{uuid.uuid4().hex}",
        user_id=doc_user.id,
        token_hash=hash_token("raw-refresh-123"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add(rt)
    await db_session.flush()

    summary3 = await run_production_seed(reset_passwords=True, db_session=db_session)
    assert "password-reset" in str(summary3["doctorUser"])
    await db_session.refresh(doc_user)
    await db_session.refresh(rt)
    assert verify_password(doc_pass_2, doc_user.password_hash)
    assert rt.revoked_at is not None

    # 6. Conflict when a different doctor email is specified without yes_replace
    monkeypatch.setenv("SEED_DOCTOR_EMAIL", "other.doc@example.test")
    with pytest.raises(RuntimeError, match="--yes-replace"):
        await run_production_seed(db_session=db_session)
    monkeypatch.setenv("SEED_DOCTOR_EMAIL", "doc.clinic@example.test")

    # 7. Simulate clinic usage: create patient, visit, queue, invoice, document, extra admin user
    uhid1 = await next_uhid(db_session)
    inv1 = await next_invoice_id(db_session)
    tok1 = await next_daily_token(db_session, "orthopaedics")
    assert uhid1 == "UHID-1001"
    assert inv1 == "INV-3401"
    assert tok1 == "O-101"

    p = Patient(
        id=uhid1,
        full_name="Test Patient",
        date_of_birth=datetime(1990, 1, 1, tzinfo=UTC).date(),
        gender="Male",
        phone="9876500001",
        address="10 Road",
        area="Area",
        departments=["orthopaedics"],
    )
    db_session.add(p)
    await db_session.flush()

    # Production seed refuses when patient exists unless allow_existing_data=True
    with pytest.raises(RuntimeError, match="--allow-existing-data"):
        await run_production_seed(db_session=db_session)

    extra_admin = User(
        id=f"USR-{uuid.uuid4().hex[:10].upper()}",
        email="temp.admin@example.test",
        display_name="Temp Admin",
        role="admin",
        department=None,
        password_hash=doc_user.password_hash,
        is_active=True,
    )
    db_session.add(extra_admin)
    v = Visit(id="VIS-8801", patient_id=uhid1, department="orthopaedics", doctor_id=doc_user.id)
    db_session.add(v)
    await db_session.flush()
    db_session.add(Invoice(id=inv1, patient_id=uhid1, visit_id=v.id, department="orthopaedics", visit_label="OPD", consultation_fee=0))
    db_session.add(QueueEntry(id="QUE-101", token=tok1, patient_id=uhid1, visit_id=v.id, department="orthopaedics", doctor_name="Dr. Ortho Prod", visit_type="New"))
    db_session.add(Document(id="DOC-101", patient_id=uhid1, visit_id=v.id, department="orthopaedics", name="scan.pdf", mime_type="application/pdf", size=12, category="Imaging", storage_key="nonexistent-key-123.pdf"))
    db_session.add(AuditLog(user_id=doc_user.id, action="TEST_EVT", entity_type="patient", entity_id=uhid1, summary="test"))
    await db_session.flush()

    # 8. Dry-run clear_data reports counts without deleting
    dry = await run_clear_data(dry_run=True, db_session=db_session, delete_storage_files=False)
    assert dry["dryRun"] is True
    assert dry["countsToDelete"]["patients"] == 1
    assert int(await db_session.scalar(select(func.count(Patient.id))) or 0) == 1

    # 9. Clear data keeps 2 users + catalogs, resets counters, wipes patients & admin
    cleared = await run_clear_data(db_session=db_session, delete_storage_files=False)
    assert cleared["remainingUsers"] == ["doc.clinic@example.test", "rec.clinic@example.test"]
    assert cleared["postCounts"]["patients"] == 0
    assert cleared["postCounts"]["visits"] == 0
    assert cleared["postCounts"]["audit_logs"] == 0
    assert int(await db_session.scalar(select(func.count(MedicineCatalogItem.id))) or 0) > 0
    assert int(await db_session.scalar(select(func.count(ChargeCatalogItem.id))) or 0) > 0

    # Counters reset so next patient is UHID-1001, next invoice INV-3401, next token O-101
    assert await next_uhid(db_session) == "UHID-1001"
    assert await next_invoice_id(db_session) == "INV-3401"
    assert await next_daily_token(db_session, "orthopaedics") == "O-101"


def test_cli_safety_guards_subprocess():
    base_env = {**os.environ, "ENVIRONMENT": "production", "APP_ENV": "production"}

    # 1. Demo seed refuses in production
    demo_proc = subprocess.run(
        [sys.executable, "scripts/seed.py"],
        cwd=str(BACKEND_DIR),
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert demo_proc.returncode != 0
    assert "production" in (demo_proc.stderr + demo_proc.stdout).lower()

    # 2. clear_data refuses without --yes
    no_yes = subprocess.run(
        [sys.executable, "scripts/clear_data.py"],
        cwd=str(BACKEND_DIR),
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert no_yes.returncode != 0
    assert "--yes" in no_yes.stderr

    # 3. clear_data in production refuses without --force-production
    no_force = subprocess.run(
        [sys.executable, "scripts/clear_data.py", "--yes"],
        cwd=str(BACKEND_DIR),
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert no_force.returncode != 0
    assert "--force-production" in no_force.stderr

    # 4. clear_data in production refuses with wrong --confirm-db-name
    wrong_db = subprocess.run(
        [sys.executable, "scripts/clear_data.py", "--yes", "--force-production", "--confirm-db-name", "wrong_db"],
        cwd=str(BACKEND_DIR),
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert wrong_db.returncode != 0
    assert "mismatch" in wrong_db.stderr.lower()
