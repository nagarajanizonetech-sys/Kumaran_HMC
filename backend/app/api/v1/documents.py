import re
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import filetype
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import Patient, QueueEntry, Visit
from app.models.extras import Document
from app.schemas.common import CamelModel, PaginatedResponse
from app.schemas.visits import PatientDocumentSchema, PendingInvestigationOut
from app.services.audit import log_audit
from app.services.storage import StorageError, build_patient_storage_key, get_storage_backend
from app.services.time_utils import ist_day_bounds_utc, today_ist

router = APIRouter(tags=["documents"])
settings = get_settings()
_CHUNK_SIZE = 1024 * 1024
_SNIFF_HEAD_BYTES = 65536

_ALLOWED_EXT_MIMES: dict[str, set[str]] = {
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".png": {"image/png"},
    ".webp": {"image/webp"},
    ".gif": {"image/gif"},
    ".bmp": {"image/bmp", "image/x-ms-bmp"},
    ".tiff": {"image/tiff"},
    ".tif": {"image/tiff"},
    ".ico": {"image/x-icon", "image/vnd.microsoft.icon"},
    ".heic": {"image/heic", "image/heif"},
    ".heif": {"image/heif", "image/heic"},
    ".avif": {"image/avif"},
    ".svg": {"image/svg+xml"},
    ".pdf": {"application/pdf"},
}


class RenameDocumentRequest(CamelModel):
    name: str


def _serialize_doc(d: Document, *, unskipped_order: bool = False) -> PatientDocumentSchema:
    return PatientDocumentSchema(
        id=d.id,
        patient_id=d.patient_id,
        visit_id=d.visit_id,
        investigation_order_id=d.investigation_order_id,
        requested_label=d.requested_label,
        unskipped_order=unskipped_order,
        name=d.name,
        mime_type=d.mime_type,
        size=d.size,
        category=d.category,
        uploaded_at=d.uploaded_at,
        url=f"/api/v1/documents/files/{d.id}",
    )


def _default_category_for_modality(modality: str | None) -> str:
    m = (modality or "").strip().lower()
    if m in {"x-ray", "mri", "ct", "ultrasound", "dexa"}:
        return "Imaging"
    if m == "blood test":
        return "Lab report"
    return "Other"


def _format_order_label(order: dict) -> str:
    name = str(order.get("name") or "Requested report").strip()
    part = " ".join(x for x in (order.get("side"), order.get("bodyPart")) if x).strip()
    return f"{name} ({part})" if part else name


def _sniff_and_validate_header(filename: str, head: bytes, total_size: int) -> tuple[str, str]:
    if total_size == 0:
        raise AppError("Uploaded file is empty.", status.HTTP_422_UNPROCESSABLE_ENTITY, "EMPTY_FILE")
    max_bytes = settings.effective_max_upload_bytes
    if total_size > max_bytes:
        max_mb = max(1, round(max_bytes / (1024 * 1024)))
        raise AppError(
            f"File exceeds maximum allowed size ({max_mb} MB).",
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "FILE_TOO_LARGE",
        )

    ext = Path(filename or "").suffix.lower()
    if ext not in _ALLOWED_EXT_MIMES:
        raise AppError(
            f"Unsupported file extension '{ext or 'none'}'. Allowed: images and PDF.",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "UNSUPPORTED_FILE_TYPE",
        )

    kind = filetype.guess(head)
    sniffed_mime = kind.mime if kind else None
    if sniffed_mime is None and ext == ".pdf" and head.lstrip().startswith(b"%PDF-"):
        sniffed_mime = "application/pdf"
    if sniffed_mime is None and ext == ".svg":
        head_text = head[:4096].decode("utf-8", errors="ignore").lower()
        if "<svg" in head_text:
            sniffed_mime = "image/svg+xml"
    if sniffed_mime is None and ext == ".ico" and head[:4] in (b"\x00\x00\x01\x00", b"\x00\x00\x02\x00"):
        sniffed_mime = "image/x-icon"

    if sniffed_mime not in _ALLOWED_EXT_MIMES[ext]:
        raise AppError(
            "File content does not match its declared extension.",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "MIME_MISMATCH",
        )
    return ext, sniffed_mime


def _sniff_and_validate(filename: str, content: bytes) -> tuple[str, str]:
    return _sniff_and_validate_header(filename, content[:_SNIFF_HEAD_BYTES], len(content))


def _check_doc_access(user: User, doc: Document, patient: Patient | None) -> None:
    if user.role in ("reception", "admin"):
        return
    user_dept = user.department or user.role
    if doc.department and doc.department != user_dept:
        raise AppError("Cannot access document from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")
    if patient is not None and user_dept not in patient.departments:
        raise AppError("Cannot access document for patient outside your department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")


@router.get("/patients/{patient_id}/documents", response_model=PaginatedResponse[PatientDocumentSchema])
async def list_patient_documents(
    patient_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    if user.role == "orthopaedics" and (user.department or user.role) not in patient.departments:
        raise AppError("Cannot access patient outside your department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    stmt = select(Document).where(
        Document.patient_id == patient_id,
        Document.deleted_at.is_(None),
        Document.purged_at.is_(None),
    )
    count_stmt = select(func.count(Document.id)).where(
        Document.patient_id == patient_id,
        Document.deleted_at.is_(None),
        Document.purged_at.is_(None),
    )
    if user.role == "orthopaedics":
        dept = user.department or user.role
        stmt = stmt.where((Document.department == dept) | (Document.department.is_(None)))
        count_stmt = count_stmt.where((Document.department == dept) | (Document.department.is_(None)))

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(Document.uploaded_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()
    return PaginatedResponse(items=[_serialize_doc(d) for d in rows], page=page, page_size=page_size, total=total)


@router.get("/patients/{patient_id}/pending-investigations", response_model=PaginatedResponse[PendingInvestigationOut])
async def list_pending_investigations(
    patient_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    dept = user.department or user.role if user.role == "orthopaedics" else "orthopaedics"
    if user.role == "orthopaedics" and dept not in patient.departments:
        raise AppError("Cannot access patient outside your department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    visits = (
        await db.scalars(
            select(Visit)
            .where(Visit.patient_id == patient_id, Visit.department == dept)
            .order_by(Visit.visited_at.desc())
        )
    ).all()

    linked_counts_rows = (
        await db.execute(
            select(Document.investigation_order_id, func.count(Document.id))
            .where(
                Document.patient_id == patient_id,
                Document.deleted_at.is_(None),
                Document.investigation_order_id.is_not(None),
            )
            .group_by(Document.investigation_order_id)
        )
    ).all()
    linked_counts = {str(oid): int(cnt) for oid, cnt in linked_counts_rows if oid}

    pending_items: list[PendingInvestigationOut] = []
    for v in visits:
        for raw_ord in (v.investigation_orders or []):
            if not isinstance(raw_ord, dict):
                continue
            oid = str(raw_ord.get("id") or "").strip()
            if not oid:
                continue
            if bool(raw_ord.get("skipped")):
                continue
            if linked_counts.get(oid, 0) > 0:
                continue
            pending_items.append(
                PendingInvestigationOut(
                    visit_id=v.id,
                    visited_at=v.visited_at,
                    visit_status=v.status,  # type: ignore[arg-type]
                    order_id=oid,
                    name=str(raw_ord.get("name") or ""),
                    modality=str(raw_ord.get("modality") or "Other"),
                    default_view=str(raw_ord.get("defaultView") or ""),
                    body_part=raw_ord.get("bodyPart"),
                    side=raw_ord.get("side"),
                    reason=str(raw_ord.get("reason") or ""),
                    priority=raw_ord.get("priority"),
                    advised_at=raw_ord.get("advisedAt"),
                )
            )

    total = len(pending_items)
    start = (page - 1) * page_size
    return PaginatedResponse(
        items=pending_items[start : start + page_size],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("/documents", response_model=PatientDocumentSchema, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    patient_id: str = Form(..., alias="patientId"),
    category: str | None = Form(default=None),
    visit_id: str | None = Form(default=None, alias="visitId"),
    investigation_order_id: str | None = Form(default=None, alias="investigationOrderId"),
    name: str | None = Form(default=None),
    file: UploadFile = File(...),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    clean_order_id = investigation_order_id.strip() if investigation_order_id else ""
    clean_visit_id = visit_id.strip() if visit_id else ""
    if not clean_visit_id or clean_visit_id.lower() in {"null", "undefined"} or clean_visit_id.startswith("DRAFT-"):
        resolved_visit_id: str | None = None
    else:
        resolved_visit_id = clean_visit_id

    dept: str | None = None
    requested_label: str | None = None
    matched_order_modality: str | None = None
    unskipped_order = False
    target_visit_for_unskip: Visit | None = None

    if clean_order_id:
        v_stmt = select(Visit).where(Visit.patient_id == patient_id)
        if user.role == "orthopaedics":
            v_stmt = v_stmt.where(Visit.department == (user.department or user.role))
        candidate_visits = (await db.scalars(v_stmt.order_by(Visit.visited_at.desc()))).all()

        matched_visit: Visit | None = None
        matched_order: dict | None = None
        matched_idx: int | None = None
        for v in candidate_visits:
            for idx, raw_ord in enumerate(v.investigation_orders or []):
                if isinstance(raw_ord, dict) and str(raw_ord.get("id") or "") == clean_order_id:
                    matched_visit = v
                    matched_order = raw_ord
                    matched_idx = idx
                    break
            if matched_visit is not None:
                break

        if matched_visit is None or matched_order is None or matched_idx is None:
            raise AppError(
                "Investigation order not found for this patient and department.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "VALIDATION_ERROR",
                {"field": "investigationOrderId", "message": "Invalid or unknown investigation order."},
            )

        resolved_visit_id = matched_visit.id
        dept = matched_visit.department
        requested_label = _format_order_label(matched_order)[:255]
        matched_order_modality = str(matched_order.get("modality") or "")

        if matched_order.get("skipped"):
            orders_copy = list(matched_visit.investigation_orders or [])
            updated_ord = dict(matched_order)
            updated_ord["skipped"] = False
            updated_ord["skippedReason"] = None
            updated_ord["skippedBy"] = None
            updated_ord["skippedAt"] = None
            orders_copy[matched_idx] = updated_ord
            matched_visit.investigation_orders = orders_copy
            matched_visit.version += 1
            unskipped_order = True
            target_visit_for_unskip = matched_visit
    elif resolved_visit_id:
        visit = await db.scalar(select(Visit).where(Visit.id == resolved_visit_id))
        if visit is None or visit.patient_id != patient_id:
            raise AppError("Visit not found for patient.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
        dept = visit.department
    else:
        # If patient has an active visit (queue entry created today with visitId), attach upload to it
        start_utc, end_utc = ist_day_bounds_utc(today_ist())
        q_stmt = select(QueueEntry).where(
            QueueEntry.patient_id == patient_id,
            QueueEntry.arrival_at >= start_utc,
            QueueEntry.arrival_at <= end_utc,
            QueueEntry.visit_id.is_not(None),
            QueueEntry.status != "Completed",
        )
        if user.role == "orthopaedics":
            q_stmt = q_stmt.where(QueueEntry.department == (user.department or user.role))
        active_q = await db.scalar(q_stmt.order_by(QueueEntry.arrival_at.desc()))
        if active_q is not None and active_q.visit_id:
            resolved_visit_id = active_q.visit_id
            dept = active_q.department
        elif user.role == "orthopaedics":
            dept = user.department or user.role

    if user.role == "orthopaedics" and dept and dept != (user.department or user.role):
        raise AppError("Cannot upload document to another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    max_bytes = settings.effective_max_upload_bytes
    max_mb = max(1, round(max_bytes / (1024 * 1024)))
    spooled = tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b")
    total_size = 0
    head = bytearray()
    storage = get_storage_backend()
    storage_key = build_patient_storage_key(patient.id)
    storage_meta: dict | None = None

    try:
        while True:
            chunk = await file.read(_CHUNK_SIZE)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > max_bytes:
                raise AppError(
                    f"File exceeds maximum allowed size ({max_mb} MB).",
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    "FILE_TOO_LARGE",
                )
            if len(head) < _SNIFF_HEAD_BYTES:
                need = _SNIFF_HEAD_BYTES - len(head)
                head.extend(chunk[:need])
            spooled.write(chunk)

        ext, sniffed_mime = _sniff_and_validate_header(file.filename or "upload", bytes(head), total_size)
        spooled.seek(0)
        try:
            storage_meta = await storage.put(storage_key, spooled, sniffed_mime, total_size)
        except StorageError as exc:
            raise AppError(
                str(exc) or "Document storage is temporarily unavailable.",
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "STORAGE_UNAVAILABLE",
            )
        except OSError as exc:
            raise AppError(
                f"Could not write document to storage: {exc}",
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "STORAGE_UNAVAILABLE",
            )
    finally:
        spooled.close()

    resolved_category = (category.strip() if category and category.strip() else None) or (
        _default_category_for_modality(matched_order_modality) if clean_order_id else "Other"
    )

    doc_id = f"DOC-{uuid.uuid4().hex[:12].upper()}"
    display_name = (name.strip() if name and name.strip() else None) or (file.filename or f"document{ext}")
    doc = Document(
        id=doc_id,
        patient_id=patient.id,
        visit_id=resolved_visit_id,
        investigation_order_id=clean_order_id or None,
        requested_label=requested_label,
        department=dept,
        name=display_name[:255],
        mime_type=sniffed_mime,
        size=total_size,
        category=resolved_category,
        storage_key=storage_key,
        storage_backend=settings.STORAGE_BACKEND,
        storage_meta=storage_meta,
        uploaded_by=user.id,
    )
    db.add(doc)
    try:
        audit_summary = (
            f"Uploaded report for {requested_label} on {resolved_visit_id}"
            if requested_label and resolved_visit_id
            else None
        )
        await log_audit(
            db,
            user_id=user.id,
            action="UPLOAD_DOCUMENT",
            entity_type="document",
            entity_id=doc.id,
            patient_id=patient.id,
            summary=audit_summary,
            request=request,
            after_data={
                "patientId": patient.id,
                "visitId": resolved_visit_id,
                "investigationOrderId": clean_order_id or None,
                "requestedLabel": requested_label,
                "category": doc.category,
                "mimeType": doc.mime_type,
                "size": doc.size,
                "storageBackend": doc.storage_backend,
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()
        try:
            await storage.delete(storage_key, meta=storage_meta)
        except Exception:
            pass
        raise
    await db.refresh(doc)
    await ws_manager.broadcast("document.uploaded", {"id": doc.id, "patientId": patient.id, "visitId": resolved_visit_id})
    if target_visit_for_unskip is not None:
        await ws_manager.broadcast(
            "visit.updated",
            {
                "visitId": target_visit_for_unskip.id,
                "patientId": target_visit_for_unskip.patient_id,
                "department": target_visit_for_unskip.department,
                "status": target_visit_for_unskip.status,
            },
        )
    return _serialize_doc(doc, unskipped_order=unskipped_order)


def _parse_byte_range(range_header: str | None, total_len: int | None) -> tuple[int, int] | None:
    if not range_header or not range_header.startswith("bytes="):
        return None
    if total_len is None or total_len <= 0:
        return None
    spec = range_header[6:].split(",")[0].strip()
    start_s, _, end_s = spec.partition("-")
    try:
        if not start_s:
            suffix_len = int(end_s)
            if suffix_len <= 0:
                return None
            start = max(0, total_len - suffix_len)
            end = total_len - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else total_len - 1
    except ValueError:
        return None
    if start < 0 or start >= total_len:
        return None
    end = min(end, total_len - 1)
    if start > end:
        return None
    return start, end


async def _serve_document(
    document_id: str,
    request: Request,
    inline: bool,
    range_header: str | None,
    user: User,
    db: AsyncSession,
) -> Response:
    doc = await db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
            Document.purged_at.is_(None),
        )
    )
    if doc is None:
        raise AppError("Document not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    patient = await db.scalar(select(Patient).where(Patient.id == doc.patient_id))
    _check_doc_access(user, doc, patient)

    byte_range = _parse_byte_range(range_header, doc.size)
    storage = get_storage_backend(doc.storage_backend)
    try:
        stream_iter, content_len, total_len = await storage.open(
            doc.storage_key,
            byte_range=byte_range,
            meta=doc.storage_meta,
        )
    except FileNotFoundError:
        raise AppError("Document file missing from storage.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    except StorageError as exc:
        raise AppError(
            str(exc) or "Document storage is temporarily unavailable.",
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "STORAGE_UNAVAILABLE",
        )

    await log_audit(
        db,
        user_id=user.id,
        action="VIEW_DOCUMENT",
        entity_type="document",
        entity_id=doc.id,
        patient_id=doc.patient_id,
        request=request,
    )
    await db.commit()

    safe_name = re.sub(r'[^A-Za-z0-9._ -]', "_", doc.name)
    encoded_name = quote(doc.name)
    is_svg = doc.mime_type == "image/svg+xml"
    disposition = "attachment" if (not inline or is_svg) else "inline"
    base_headers = {
        "Content-Disposition": f"{disposition}; filename=\"{safe_name}\"; filename*=UTF-8''{encoded_name}",
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
    }
    if is_svg:
        base_headers["Content-Security-Policy"] = "sandbox"

    eff_total = total_len if total_len is not None else doc.size
    if byte_range is not None:
        start, end = byte_range
        headers = {
            **base_headers,
            "Content-Range": f"bytes {start}-{end}/{eff_total}",
            "Content-Length": str(content_len),
        }
        return StreamingResponse(
            stream_iter,
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=doc.mime_type,
            headers=headers,
        )

    return StreamingResponse(
        stream_iter,
        status_code=status.HTTP_200_OK,
        media_type=doc.mime_type,
        headers={**base_headers, "Content-Length": str(content_len)},
    )


@router.get("/documents/files/{document_id}/view")
async def view_document_inline(
    document_id: str,
    request: Request,
    range_header: str | None = Header(default=None, alias="Range"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    return await _serve_document(document_id, request, inline=True, range_header=range_header, user=user, db=db)


@router.get("/documents/files/{document_id}")
async def get_document_file(
    document_id: str,
    request: Request,
    download: bool = Query(default=False),
    range_header: str | None = Header(default=None, alias="Range"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    return await _serve_document(document_id, request, inline=not download, range_header=range_header, user=user, db=db)


@router.patch("/documents/{document_id}", response_model=PatientDocumentSchema)
async def rename_document(
    document_id: str,
    request: Request,
    payload: RenameDocumentRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    doc = await db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
            Document.purged_at.is_(None),
        )
    )
    if doc is None:
        raise AppError("Document not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    patient = await db.scalar(select(Patient).where(Patient.id == doc.patient_id))
    _check_doc_access(user, doc, patient)

    before = {"name": doc.name}
    doc.name = payload.name.strip()[:255]
    await log_audit(
        db,
        user_id=user.id,
        action="RENAME_DOCUMENT",
        entity_type="document",
        entity_id=doc.id,
        patient_id=doc.patient_id,
        request=request,
        before_data=before,
        after_data={"name": doc.name},
    )
    await db.commit()
    await db.refresh(doc)
    await ws_manager.broadcast("document.uploaded", {"id": doc.id, "patientId": patient.id})
    return _serialize_doc(doc)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    request: Request,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    doc = await db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
            Document.purged_at.is_(None),
        )
    )
    if doc is None:
        raise AppError("Document not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    patient = await db.scalar(select(Patient).where(Patient.id == doc.patient_id))
    _check_doc_access(user, doc, patient)

    doc.deleted_at = datetime.now(UTC)
    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_DOCUMENT",
        entity_type="document",
        entity_id=doc.id,
        patient_id=doc.patient_id,
        request=request,
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
