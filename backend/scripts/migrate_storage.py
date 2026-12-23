# ruff: noqa: E402
from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys
import tempfile
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import AsyncSessionLocal
from app.models.extras import Document
from app.services.storage import StorageBackend, get_storage_backend


async def run_migrate_storage(
    *,
    source_backend: str,
    target_backend: str,
    dry_run: bool = False,
    delete_source: bool = False,
    db_session: AsyncSession | None = None,
    source_override: StorageBackend | None = None,
    target_override: StorageBackend | None = None,
) -> dict[str, object]:
    src_name = source_backend.strip().lower()
    tgt_name = target_backend.strip().lower()
    if src_name == tgt_name:
        raise ValueError("--from and --to must be different storage backends.")

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    try:
        all_rows = (
            await db.scalars(
                select(Document)
                .where(Document.purged_at.is_(None))
                .order_by(Document.uploaded_at.asc(), Document.id.asc())
            )
        ).all()

        candidates = [d for d in all_rows if (d.storage_backend or "local").strip().lower() == src_name]
        skipped = len(all_rows) - len(candidates)

        if dry_run:
            return {
                "dryRun": True,
                "from": src_name,
                "to": tgt_name,
                "copied": 0,
                "wouldCopy": len(candidates),
                "skipped": skipped,
                "failed": [],
            }

        source = source_override or get_storage_backend(src_name)
        target = target_override or get_storage_backend(tgt_name)

        copied = 0
        failed: list[dict[str, str]] = []

        for doc in candidates:
            old_meta = doc.storage_meta
            spooled = tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b")
            try:
                src_iter, _len, _total = await source.open(doc.storage_key, meta=old_meta)
                src_hasher = hashlib.sha256()
                src_size = 0
                async for chunk in src_iter:
                    src_hasher.update(chunk)
                    src_size += len(chunk)
                    spooled.write(chunk)
                src_digest = src_hasher.hexdigest()

                spooled.seek(0)
                new_meta = await target.put(doc.storage_key, spooled, doc.mime_type, src_size)

                # Read back from target and verify byte size + SHA-256 before updating DB
                verify_iter, _vlen, _vtotal = await target.open(doc.storage_key, meta=new_meta)
                tgt_hasher = hashlib.sha256()
                tgt_size = 0
                async for chunk in verify_iter:
                    tgt_hasher.update(chunk)
                    tgt_size += len(chunk)
                tgt_digest = tgt_hasher.hexdigest()

                if tgt_size != src_size or tgt_digest != src_digest:
                    try:
                        await target.delete(doc.storage_key, meta=new_meta)
                    except Exception:
                        pass
                    raise RuntimeError(
                        f"Verification mismatch (src={src_size}/{src_digest}, tgt={tgt_size}/{tgt_digest})"
                    )

                doc.storage_backend = tgt_name
                doc.storage_meta = new_meta
                if owns_session:
                    await db.commit()
                else:
                    await db.flush()

                if delete_source:
                    try:
                        await source.delete(doc.storage_key, meta=old_meta)
                    except Exception as exc:
                        # DB already points to verified target; record source cleanup warning without failing copy count
                        failed.append(
                            {
                                "documentId": doc.id,
                                "stage": "delete_source",
                                "error": str(exc),
                            }
                        )
                copied += 1
            except Exception as exc:
                if owns_session:
                    await db.rollback()
                failed.append({"documentId": doc.id, "stage": "copy", "error": str(exc)})
            finally:
                spooled.close()

        return {
            "dryRun": False,
            "from": src_name,
            "to": tgt_name,
            "copied": copied,
            "skipped": skipped,
            "failed": failed,
        }
    finally:
        if owns_session:
            await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate document objects from one storage backend to another with SHA-256 verification."
    )
    parser.add_argument("--from", dest="source_backend", required=True, choices=["local", "s3", "cloudinary"])
    parser.add_argument("--to", dest="target_backend", required=True, choices=["local", "s3", "cloudinary"])
    parser.add_argument("--dry-run", action="store_true", help="Report counts without copying.")
    parser.add_argument("--delete-source", action="store_true", help="Delete source objects after verified copy.")
    parser.add_argument("--yes", action="store_true", help="Confirm migration execution.")
    args = parser.parse_args()

    if not args.dry_run and not args.yes:
        print("ERROR: Refusing to migrate without --yes (or pass --dry-run).", file=sys.stderr)
        sys.exit(1)
    if args.delete_source and not args.dry_run and not args.yes:
        print("ERROR: --delete-source requires --yes.", file=sys.stderr)
        sys.exit(1)

    report = asyncio.run(
        run_migrate_storage(
            source_backend=args.source_backend,
            target_backend=args.target_backend,
            dry_run=args.dry_run,
            delete_source=args.delete_source,
        )
    )
    print(f"=== Storage Migration ({report['from']} -> {report['to']}) ===")
    if args.dry_run:
        print(f"Would copy: {report['wouldCopy']}, skipped (other/already on target): {report['skipped']}")
        return

    print(f"copied={report['copied']}, skipped={report['skipped']}, failed={len(report['failed'])}")
    for item in report["failed"]:
        print(f"  - FAILED doc={item['documentId']} stage={item['stage']}: {item['error']}", file=sys.stderr)
    if report["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
