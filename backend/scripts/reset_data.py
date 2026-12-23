import argparse
import asyncio
import os
import sys
from decimal import Decimal

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.models.auth import DepartmentModel, NotificationState, RefreshToken
from app.models.clinic import (
    Appointment,
    ClinicSetting,
    Counter,
    FeeSetting,
    IdempotencyKey,
    Invoice,
    InvoiceCharge,
    Patient,
    Payment,
    PrescriptionImage,
    PrescriptionItem,
    QueueEntry,
    Refund,
    Visit,
    VisitProcedure,
)
from app.models.extras import (
    BodyRegionTemplate,
    ChargeCatalogItem,
    Document,
    Enquiry,
    FollowUp,
    MedicineCatalogItem,
    PatientPastHistory,
    PatientPastHistoryRevision,
)
from app.seed.ortho_exam_catalog import seed_ortho_exam_catalog
from app.seed.past_history_catalog import seed_past_history_catalog
from app.services.default_medicines import get_default_medicines
from app.services.storage import get_storage_backend
from scripts.seed import DEFAULT_CHARGES, DEFAULT_REGIONS

DEFAULT_COUNTERS: dict[str, int] = {
    "patient": 1000,
    "appointment": 7200,
    "visit": 8800,
    "invoice": 3400,
    "payment": 0,
    "refund": 0,
    "charge": 310,
    "followup": 500,
    "document": 100,
    "queue": 100,
    "enquiry": 100,
    "investigation_order": 1000,
}

DEFAULT_FEES: tuple[tuple[str, Decimal], ...] = (
    ("orthopaedics", Decimal("900.00")),
)


async def reset_data() -> None:
    settings = get_settings()
    deleted_counts: dict[str, int] = {}

    async with AsyncSessionLocal() as db:
        # Capture document storage keys before deleting rows
        doc_records = list(
            (await db.execute(select(Document.storage_key, Document.storage_backend, Document.storage_meta))).all()
        )
        # 1. Delete transactional data in FK-safe order (keep users & departments)
        transactional_models = [
            ("refunds", Refund),
            ("payments", Payment),
            ("invoice_charges", InvoiceCharge),
            ("invoices", Invoice),
            ("queue_entries", QueueEntry),
            ("visit_procedures", VisitProcedure),
            ("prescription_images", PrescriptionImage),
            ("prescription_items", PrescriptionItem),
            ("documents", Document),
            ("visits", Visit),
            ("appointments", Appointment),
            ("follow_ups", FollowUp),
            ("patients", Patient),
            ("enquiries", Enquiry),
            ("idempotency_keys", IdempotencyKey),
            ("notification_states", NotificationState),
            ("refresh_tokens", RefreshToken),
            ("patient_past_history_revisions", PatientPastHistoryRevision),
            ("patient_past_history", PatientPastHistory),
        ]
        for table_name, model in transactional_models:
            res = await db.execute(delete(model))
            deleted_counts[table_name] = int(res.rowcount or 0)

        # audit_logs is protected by a row-level UPDATE/DELETE immutability trigger; TRUNCATE resets it cleanly
        audit_count = await db.scalar(text("SELECT COUNT(*) FROM audit_logs"))
        await db.execute(text("TRUNCATE TABLE audit_logs RESTART IDENTITY"))
        deleted_counts["audit_logs"] = int(audit_count or 0)

        # Reset counters so IDs start cleanly
        res_counters = await db.execute(delete(Counter))
        deleted_counts["counters"] = int(res_counters.rowcount or 0)

        # 2. Ensure departments exist (never delete departments or users)
        for dept_id, name, active in (
            ("orthopaedics", "Orthopaedics", True),
        ):
            if await db.scalar(select(DepartmentModel).where(DepartmentModel.id == dept_id)) is None:
                db.add(DepartmentModel(id=dept_id, name=name, is_active=active))
        await db.flush()

        # 3. Restore reference data: counters, fee_settings, charge_catalog, body_region_templates
        default_meds = get_default_medicines()
        counters_to_restore = {
            **DEFAULT_COUNTERS,
            "medicine": 100 + len(default_meds),
        }
        for cname, cval in counters_to_restore.items():
            await db.execute(
                insert(Counter)
                .values(name=cname, value=cval)
                .on_conflict_do_update(index_elements=["name"], set_={"value": cval})
            )

        restored_fees = 0
        for dept_id, amt in DEFAULT_FEES:
            existing = await db.scalar(select(FeeSetting).where(FeeSetting.department == dept_id))
            if existing is None:
                db.add(FeeSetting(department=dept_id, amount=amt, currency="INR"))
                restored_fees += 1

        restored_charges = 0
        for cid, name, cat, price, unit, dept in DEFAULT_CHARGES:
            if await db.scalar(select(ChargeCatalogItem).where(ChargeCatalogItem.id == cid)) is None:
                db.add(ChargeCatalogItem(id=cid, name=name, category=cat, price=price, unit=unit, department=dept))
                restored_charges += 1

        restored_templates = 0
        for idx, (region, fields) in enumerate(DEFAULT_REGIONS):
            if await db.scalar(select(BodyRegionTemplate).where(BodyRegionTemplate.region == region)) is None:
                db.add(BodyRegionTemplate(region=region, fields=fields, medications=[], sort_order=idx))
                restored_templates += 1

        for idx, med in enumerate(get_default_medicines(), start=101):
            med_id = f"MED-{idx}"
            if await db.scalar(select(MedicineCatalogItem).where(MedicineCatalogItem.id == med_id)) is None:
                db.add(MedicineCatalogItem(id=med_id, **med, is_active=True))

        exam_seed_stats = await seed_ortho_exam_catalog(db)
        ph_seed_stats = await seed_past_history_catalog(db)

        await db.execute(
            insert(ClinicSetting)
            .values(key="bmi_scheme", value={"scheme": "asia_pacific"})
            .on_conflict_do_nothing(index_elements=["key"])
        )

        await db.commit()

    # 4. Delete uploaded files through the StorageBackend interface
    deleted_files = 0
    for key, backend_name, meta in doc_records:
        backend = get_storage_backend(backend_name)
        try:
            await backend.delete(key, meta=meta)
            deleted_files += 1
        except Exception:
            pass
    active_backend = get_storage_backend()
    deleted_files += await active_backend.delete_prefix("patients/")
    if settings.STORAGE_BACKEND == "local":
        for leftover_key in await active_backend.list_keys(""):
            try:
                await active_backend.delete(leftover_key)
                deleted_files += 1
            except Exception:
                pass

    print("=== Database Reset Summary ===")
    print("Deleted transactional rows:")
    for tbl, cnt in deleted_counts.items():
        print(f"  - {tbl}: {cnt}")
    print(f"Deleted uploaded files from storage ({settings.STORAGE_BACKEND}): {deleted_files}")
    print("Preserved: users, departments")
    print("Restored reference data:")
    print(f"  - counters: {len(DEFAULT_COUNTERS)} reset to defaults")
    print(f"  - fee_settings: {restored_fees} added (existing preserved)")
    print(f"  - charge_catalog: {restored_charges} added (existing preserved)")
    print(f"  - body_region_templates: {restored_templates} added (existing preserved)")
    print(f"  - ortho_exam_catalog: {exam_seed_stats}")
    print(f"  - past_history_catalog: {ph_seed_stats}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reset transactional data and restore reference data (keeps users & departments)."
    )
    parser.add_argument("--yes", action="store_true", help="Confirm destructive reset of transactional tables.")
    parser.add_argument(
        "--force-production",
        action="store_true",
        help="Allow running when ENVIRONMENT or APP_ENV is production.",
    )
    args = parser.parse_args()

    if not args.yes:
        print("Refusing to run without --yes flag.", file=sys.stderr)
        sys.exit(1)

    settings = get_settings()
    env_val = (os.getenv("ENVIRONMENT") or settings.APP_ENV or "").lower()
    if env_val in {"production", "prod"} and not args.force_production:
        print("Refusing to run in production without --force-production.", file=sys.stderr)
        sys.exit(1)

    asyncio.run(reset_data())


if __name__ == "__main__":
    main()
