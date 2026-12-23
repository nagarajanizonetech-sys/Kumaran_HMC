# ruff: noqa: E402
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

# Allow running directly as `python scripts/clear_data.py` from backend/ or repo root
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.models.auth import NotificationState, RefreshToken, User
from app.models.clinic import (
    Appointment,
    Counter,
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
from app.services.default_medicines import get_default_medicines
from app.services.storage import get_storage_backend
from app.services.time_utils import today_ist
from scripts.seed_production import STARTER_BODY_REGIONS, STARTER_CHARGES, _load_dotenv_map

TRANSACTIONAL_TABLES: list[tuple[str, object]] = [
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


def _describe_database_target(db_url: str) -> tuple[str, str]:
    parsed = urlsplit(db_url)
    host = parsed.hostname or "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    db_name = (parsed.path or "").lstrip("/") or "postgres"
    return f"{host}{port}", db_name


def _resolve_kept_emails(keep_emails: list[str] | None) -> set[str]:
    dotenv_map = _load_dotenv_map()
    emails: set[str] = set()
    if keep_emails:
        for em in keep_emails:
            if em and em.strip():
                emails.add(em.strip().lower())
    else:
        for key in ("SEED_DOCTOR_EMAIL", "SEED_RECEPTION_EMAIL"):
            val = (os.getenv(key) or dotenv_map.get(key) or "").strip().lower()
            if val:
                emails.add(val)
    return emails


async def _collect_counts(db: AsyncSession, kept_user_ids: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for tbl, model in TRANSACTIONAL_TABLES:
        counts[tbl] = int(await db.scalar(select(func.count()).select_from(model)) or 0)
    counts["audit_logs"] = int(await db.scalar(text("SELECT COUNT(*) FROM audit_logs")) or 0)
    if kept_user_ids:
        counts["users_to_delete"] = int(
            await db.scalar(select(func.count(User.id)).where(User.id.notin_(kept_user_ids))) or 0
        )
    else:
        counts["users_to_delete"] = int(await db.scalar(select(func.count(User.id))) or 0)
    return counts


async def run_clear_data(
    *,
    keep_emails: list[str] | None = None,
    keep_admin: bool = False,
    wipe_catalogs: bool = False,
    dry_run: bool = False,
    db_session: AsyncSession | None = None,
    delete_storage_files: bool = True,
) -> dict[str, object]:
    emails_to_keep = _resolve_kept_emails(keep_emails)
    if not emails_to_keep:
        raise ValueError(
            "No kept login emails specified. Set SEED_DOCTOR_EMAIL & SEED_RECEPTION_EMAIL or pass --keep-email."
        )

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    try:
        users = (await db.scalars(select(User).order_by(User.email.asc()))).all()
        kept_users = [
            u
            for u in users
            if u.email.strip().lower() in emails_to_keep or (keep_admin and u.role == "admin")
        ]
        kept_ids = [u.id for u in kept_users]
        if not kept_users:
            raise RuntimeError(
                "None of the specified keep emails match existing users in the database. Refusing to wipe all logins."
            )

        pre_counts = await _collect_counts(db, kept_ids)
        doc_records = list(
            (await db.execute(select(Document.storage_key, Document.storage_backend, Document.storage_meta))).all()
        )

        if dry_run:
            return {
                "dryRun": True,
                "keptEmails": [u.email for u in kept_users],
                "countsToDelete": pre_counts,
                "documentFilesCount": len(doc_records),
            }

        deleted_counts: dict[str, int] = {}
        for tbl, model in TRANSACTIONAL_TABLES:
            res = await db.execute(delete(model))
            deleted_counts[tbl] = int(res.rowcount or 0)

        # Row-level trigger trg_audit_logs_immutable blocks UPDATE/DELETE; TRUNCATE inside the transaction resets cleanly.
        audit_cnt = pre_counts["audit_logs"]
        await db.execute(text("TRUNCATE TABLE audit_logs RESTART IDENTITY"))
        deleted_counts["audit_logs"] = audit_cnt

        # Remove non-kept users
        res_users = await db.execute(delete(User).where(User.id.notin_(kept_ids)))
        deleted_counts["users_deleted"] = int(res_users.rowcount or 0)

        catalogs_reset = False
        if wipe_catalogs:
            await db.execute(delete(MedicineCatalogItem))
            await db.execute(delete(ChargeCatalogItem))
            await db.execute(delete(BodyRegionTemplate))
            await db.flush()

            for idx, med in enumerate(get_default_medicines(), start=101):
                db.add(MedicineCatalogItem(id=f"MED-{idx}", **med, is_active=True))
            for cid, name, cat, price, unit, dept_id in STARTER_CHARGES:
                db.add(ChargeCatalogItem(id=cid, name=name, category=cat, price=price, unit=unit, department=dept_id))
            for idx, (region, fields) in enumerate(STARTER_BODY_REGIONS):
                db.add(BodyRegionTemplate(region=region, fields=fields, medications=[], sort_order=idx))
            catalogs_reset = True

        # Reset transactional counters (preserve non-transactional catalog counters unless wiped)
        today_str = today_ist().isoformat()
        await db.execute(text("DELETE FROM counters WHERE name LIKE 'token:%'"))
        transactional_counter_resets: dict[str, int] = {
            "patient": 1000,
            "appointment": 7200,
            "visit": 8800,
            "invoice": 3400,
            "payment": 0,
            "refund": 0,
            "followup": 500,
            "document": 100,
            "queue": 100,
            "enquiry": 100,
            "investigation_order": 1000,
            f"token:orthopaedics:{today_str}": 100,
        }
        if wipe_catalogs:
            transactional_counter_resets["charge"] = 310
            transactional_counter_resets["medicine"] = 100 + len(get_default_medicines())

        for cname, cval in transactional_counter_resets.items():
            await db.execute(
                insert(Counter)
                .values(name=cname, value=cval)
                .on_conflict_do_update(index_elements=["name"], set_={"value": cval})
            )

        db.expire_all()
        if owns_session:
            await db.commit()
        else:
            await db.flush()

        # Verify post-clear counts inside DB
        remaining_users = [u.email for u in (await db.scalars(select(User).order_by(User.email.asc()))).all()]
        post_counts = await _collect_counts(db, kept_ids)

        deleted_files = 0
        if delete_storage_files:
            for key, backend_name, meta in doc_records:
                backend = get_storage_backend(backend_name)
                try:
                    await backend.delete(key, meta=meta)
                    deleted_files += 1
                except Exception:
                    pass
            active_backend = get_storage_backend()
            deleted_files += await active_backend.delete_prefix("patients/")
            settings = get_settings()
            if settings.STORAGE_BACKEND == "local":
                # Also remove any legacy flat files stored before patient-prefix keys
                for leftover_key in await active_backend.list_keys(""):
                    try:
                        await active_backend.delete(leftover_key)
                        deleted_files += 1
                    except Exception:
                        pass

        return {
            "dryRun": False,
            "deletedCounts": deleted_counts,
            "deletedFiles": deleted_files,
            "catalogsReset": catalogs_reset,
            "remainingUsers": remaining_users,
            "postCounts": post_counts,
        }
    finally:
        if owns_session:
            await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Wipe all clinic transactional data while keeping only configured doctor/reception logins and reference data."
    )
    parser.add_argument("--yes", action="store_true", help="Confirm destructive clear.")
    parser.add_argument("--dry-run", action="store_true", help="Print target DB and row counts without modifying data.")
    parser.add_argument("--force-production", action="store_true", help="Allow running in production.")
    parser.add_argument(
        "--confirm-db-name",
        default="",
        help="Non-interactive database name confirmation required in production.",
    )
    parser.add_argument(
        "--keep-email",
        action="append",
        dest="keep_emails",
        help="Email of a login user to keep (repeatable). Defaults to SEED_DOCTOR_EMAIL & SEED_RECEPTION_EMAIL.",
    )
    parser.add_argument("--keep-admin", action="store_true", help="Also keep admin users.")
    parser.add_argument(
        "--wipe-catalogs",
        action="store_true",
        help="Also wipe editable medicine & charge catalogs and restore starter defaults.",
    )
    args = parser.parse_args()

    settings = get_settings()
    db_host, db_name = _describe_database_target(settings.DATABASE_URL)
    print(f"Target database: host={db_host}, database={db_name}, env={settings.active_env}")
    print("REMINDER: Take a database backup before running destructive clear operations.")

    if not args.dry_run and not args.yes:
        print("ERROR: Refusing to run without --yes (or use --dry-run to inspect counts).", file=sys.stderr)
        sys.exit(1)

    if not args.dry_run and settings.is_production:
        if not args.force_production:
            print("ERROR: Refusing to run in production without --force-production.", file=sys.stderr)
            sys.exit(1)
        typed_name = args.confirm_db_name.strip()
        if not typed_name:
            if sys.stdin.isatty():
                typed_name = input(f"Type the database name '{db_name}' to confirm wipe: ").strip()
            else:
                print(
                    f"ERROR: In production non-interactive mode, pass --confirm-db-name {db_name}",
                    file=sys.stderr,
                )
                sys.exit(1)
        if typed_name != db_name:
            print(f"ERROR: Database name confirmation mismatch (expected '{db_name}').", file=sys.stderr)
            sys.exit(1)

    try:
        result = asyncio.run(
            run_clear_data(
                keep_emails=args.keep_emails,
                keep_admin=args.keep_admin,
                wipe_catalogs=args.wipe_catalogs,
                dry_run=args.dry_run,
            )
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    if result.get("dryRun"):
        print("=== DRY RUN (no changes made) ===")
        print(f"Would keep users: {', '.join(result['keptEmails'])}")  # type: ignore[arg-type]
        print(f"Document files in DB to delete from storage: {result['documentFilesCount']}")
        print("Row counts to delete:")
        for tbl, cnt in result["countsToDelete"].items():  # type: ignore[union-attr]
            print(f"  - {tbl}: {cnt}")
        return

    print("=== OrthoNova Data Clear Summary ===")
    print("WARNING: Transactional ID counters were reset to starting values; subsequent IDs (UHID-1001, INV-3401, etc.) will reuse earlier numbering.")
    print("Deleted rows:")
    for tbl, cnt in result["deletedCounts"].items():  # type: ignore[union-attr]
        print(f"  - {tbl}: {cnt}")
    print(f"Uploaded document files deleted from storage: {result['deletedFiles']}")
    print(f"Catalogs reset (--wipe-catalogs): {result['catalogsReset']}")
    print(f"Remaining user logins: {', '.join(result['remainingUsers'])}")  # type: ignore[arg-type]
    print("Post-clear table verification (should all be 0):")
    for tbl, cnt in result["postCounts"].items():  # type: ignore[union-attr]
        print(f"  - {tbl}: {cnt}")


if __name__ == "__main__":
    main()
