# ruff: noqa: E402
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import AsyncSessionLocal
from app.models.extras import Document
from app.services.storage import StorageBackend, get_storage_backend


async def run_purge_deleted_documents(
    *,
    days: int = 30,
    dry_run: bool = False,
    db_session: AsyncSession | None = None,
    storage_override: StorageBackend | None = None,
) -> dict[str, object]:
    if days < 0:
        raise ValueError("--days must be >= 0.")

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    cutoff = datetime.now(UTC) - timedelta(days=days)
    try:
        candidates = (
            await db.scalars(
                select(Document)
                .where(
                    Document.deleted_at.is_not(None),
                    Document.deleted_at < cutoff,
                    Document.purged_at.is_(None),
                )
                .order_by(Document.deleted_at.asc())
            )
        ).all()

        if dry_run:
            return {
                "dryRun": True,
                "cutoff": cutoff.isoformat(),
                "candidateCount": len(candidates),
                "candidateIds": [d.id for d in candidates],
                "purgedCount": 0,
                "failed": [],
            }

        purged_ids: list[str] = []
        failed: list[dict[str, str]] = []
        now = datetime.now(UTC)

        for doc in candidates:
            backend = storage_override or get_storage_backend(doc.storage_backend)
            try:
                await backend.delete(doc.storage_key, meta=doc.storage_meta)
                doc.purged_at = now
                purged_ids.append(doc.id)
            except Exception as exc:
                failed.append({"documentId": doc.id, "storageKey": doc.storage_key, "error": str(exc)})

        if owns_session:
            await db.commit()
        else:
            await db.flush()

        return {
            "dryRun": False,
            "cutoff": cutoff.isoformat(),
            "candidateCount": len(candidates),
            "candidateIds": [d.id for d in candidates],
            "purgedCount": len(purged_ids),
            "purgedIds": purged_ids,
            "failed": failed,
        }
    finally:
        if owns_session:
            await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Permanently delete storage objects for soft-deleted documents older than N days."
    )
    parser.add_argument("--days", type=int, default=30, help="Retention window in days (default: 30).")
    parser.add_argument("--dry-run", action="store_true", help="List documents that would be purged without deleting.")
    parser.add_argument("--yes", action="store_true", help="Required to delete storage objects and mark purged_at.")
    args = parser.parse_args()

    if not args.dry_run and not args.yes:
        print("ERROR: Refusing to purge without --yes (or pass --dry-run).", file=sys.stderr)
        sys.exit(1)

    report = asyncio.run(run_purge_deleted_documents(days=args.days, dry_run=args.dry_run))
    print("=== Purge Soft-Deleted Documents ===")
    print(f"Cutoff (deleted_at < {report['cutoff']}): {report['candidateCount']} eligible document(s)")
    if args.dry_run:
        for doc_id in report["candidateIds"]:
            print(f"  - WOULD PURGE {doc_id}")
        return

    print(f"Purged: {report['purgedCount']}")
    for fail in report["failed"]:
        print(f"  - FAILED {fail['documentId']} ({fail['storageKey']}): {fail['error']}", file=sys.stderr)
    if report["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
