# ruff: noqa: E402
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.models.extras import Document
from app.services.storage import StorageBackend, get_storage_backend


async def run_storage_reconcile(
    *,
    backend_name: str | None = None,
    delete_orphans: bool = False,
    dry_run: bool = False,
    db_session: AsyncSession | None = None,
    storage_override: StorageBackend | None = None,
) -> dict[str, object]:
    settings = get_settings()
    target_backend = (backend_name or settings.STORAGE_BACKEND).strip().lower()
    storage = storage_override or get_storage_backend(target_backend)

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    try:
        rows = (
            await db.execute(
                select(
                    Document.id,
                    Document.patient_id,
                    Document.storage_key,
                    Document.storage_backend,
                    Document.storage_meta,
                    Document.deleted_at,
                ).where(Document.purged_at.is_(None))
            )
        ).all()

        db_keys_for_target: set[str] = set()
        missing_in_storage: list[dict[str, str]] = []

        for doc_id, patient_id, key, doc_backend, meta, _deleted_at in rows:
            eff_backend = (doc_backend or "local").strip().lower()
            if eff_backend == target_backend:
                db_keys_for_target.add(key)
                check_store = storage
            elif backend_name is not None:
                # Filter DB->storage existence check to the inspected backend when explicitly requested
                continue
            else:
                check_store = get_storage_backend(eff_backend)

            exists = await check_store.exists(key, meta=meta)
            if not exists:
                missing_in_storage.append(
                    {
                        "documentId": doc_id,
                        "patientId": patient_id,
                        "storageBackend": eff_backend,
                        "storageKey": key,
                    }
                )

        if target_backend == "local":
            storage_keys = await storage.list_keys("")
        else:
            storage_keys = await storage.list_keys("patients/")

        orphan_keys = sorted(k for k in storage_keys if k not in db_keys_for_target)

        deleted_orphans: list[str] = []
        failed_deletes: list[dict[str, str]] = []
        if delete_orphans and not dry_run and orphan_keys:
            for key in orphan_keys:
                try:
                    await storage.delete(key)
                    deleted_orphans.append(key)
                except Exception as exc:
                    failed_deletes.append({"storageKey": key, "error": str(exc)})

        return {
            "backend": target_backend,
            "checkedDbRows": len(rows),
            "storageObjectsScanned": len(storage_keys),
            "missingInStorage": missing_in_storage,
            "orphansInStorage": orphan_keys,
            "deletedOrphans": deleted_orphans,
            "failedDeletes": failed_deletes,
        }
    finally:
        if owns_session:
            await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconcile Document rows against objects in the configured storage backend."
    )
    parser.add_argument(
        "--backend",
        choices=["local", "s3", "cloudinary"],
        default=None,
        help="Inspect a specific storage backend instead of active STORAGE_BACKEND.",
    )
    parser.add_argument("--delete-orphans", action="store_true", help="Delete objects in storage with no DB row.")
    parser.add_argument("--dry-run", action="store_true", help="Report mismatches without deleting anything.")
    parser.add_argument("--yes", action="store_true", help="Required with --delete-orphans to actually delete objects.")
    args = parser.parse_args()

    if args.delete_orphans and not args.dry_run and not args.yes:
        print("ERROR: --delete-orphans requires --yes (or pass --dry-run).", file=sys.stderr)
        sys.exit(1)

    report = asyncio.run(
        run_storage_reconcile(
            backend_name=args.backend,
            delete_orphans=args.delete_orphans,
            dry_run=args.dry_run,
        )
    )

    missing = report["missingInStorage"]
    orphans = report["orphansInStorage"]
    print(f"=== Storage Reconciliation ({report['backend']}) ===")
    print(f"DB rows scanned (purged_at IS NULL): {report['checkedDbRows']}")
    print(f"Storage objects scanned: {report['storageObjectsScanned']}")
    print(f"Missing in storage (DB row exists, object absent): {len(missing)}")
    for item in missing:
        print(f"  - MISSING doc={item['documentId']} patient={item['patientId']} backend={item['storageBackend']} key={item['storageKey']}")
    print(f"Orphans in storage (object exists, no DB row): {len(orphans)}")
    for key in orphans:
        print(f"  - ORPHAN key={key}")
    if args.delete_orphans and not args.dry_run:
        print(f"Deleted orphans: {len(report['deletedOrphans'])}")
        for fail in report["failedDeletes"]:
            print(f"  - FAILED delete key={fail['storageKey']}: {fail['error']}", file=sys.stderr)


if __name__ == "__main__":
    main()
