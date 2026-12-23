import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import Patient, Visit
from app.models.extras import (
    PastHistoryCatalogItem,
    PatientPastHistory,
    PatientPastHistoryRevision,
)
from app.schemas.common import PaginatedResponse
from app.schemas.past_history import (
    PastHistoryCatalogCreateRequest,
    PastHistoryCatalogItemOut,
    PastHistoryCatalogResponse,
    PastHistoryCatalogUpdateRequest,
    PastHistoryDataSchema,
    PastHistoryRevisionOut,
    PatientPastHistoryResponse,
    SavePastHistoryRequest,
    default_past_history_data,
    generate_legacy_history_texts,
)
from app.schemas.visits import ConsultationSchema
from app.services.audit import log_audit
from app.services.counters import next_past_history_catalog_id

router = APIRouter(tags=["past-history"])

DRAFT_NOTICE = (
    "Starter Past History catalog & allergy synonym map (contentStatus: draft). "
    "Unreviewed draft content; not medical advice."
)

_SECTION_LABELS = {
    "medical": "Medical history",
    "surgical": "Surgical history",
    "injuries": "Previous injuries",
    "drugs": "Drug history",
    "allergies": "Allergies",
    "family": "Family history",
    "personal": "Personal history",
    "menstrual": "Menstrual & obstetric history",
}


def _check_patient_dept(user: User, patient: Patient) -> None:
    if user.role == "orthopaedics":
        dept = user.department or user.role
        if dept not in (patient.departments or []):
            raise AppError("Cannot access patient outside your department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")


def _truncate_notes_for_audit(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for sec in ("medical", "surgical", "injuries", "drugs", "allergies", "family", "personal", "menstrual"):
        sec_val = data.get(sec)
        if not isinstance(sec_val, dict):
            continue
        notes = str(sec_val.get("notes") or "")
        out[sec] = {
            "status": sec_val.get("status", "not_asked"),
            "itemCount": len(sec_val.get("items") or []),
            "notes": (notes[:80] + "…") if len(notes) > 80 else notes,
        }
    return out


def _ensure_subitem_ids(data_dict: dict[str, Any]) -> dict[str, Any]:
    for sec, key in (
        ("surgical", "items"),
        ("injuries", "items"),
        ("drugs", "medicines"),
        ("allergies", "items"),
    ):
        sec_obj = data_dict.get(sec)
        if isinstance(sec_obj, dict) and isinstance(sec_obj.get(key), list):
            for entry in sec_obj[key]:
                if isinstance(entry, dict) and not str(entry.get("id") or "").strip():
                    entry["id"] = f"PHI-{uuid.uuid4().hex[:10].upper()}"
    return data_dict


def _cat_out(row: PastHistoryCatalogItem) -> PastHistoryCatalogItemOut:
    return PastHistoryCatalogItemOut(
        id=row.id,
        section=row.section,  # type: ignore[arg-type]
        code=row.code,
        label=row.label,
        sort_order=row.sort_order,
        is_active=row.is_active,
        config=row.config or {},
        content_status=row.content_status,  # type: ignore[arg-type]
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
    )


@router.get("/patients/{patient_id}/past-history", response_model=PatientPastHistoryResponse)
async def get_patient_past_history(
    patient_id: str,
    request: Request,
    record_view: bool = Query(default=False, alias="recordView"),
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_patient_dept(user, patient)

    row = await db.scalar(select(PatientPastHistory).where(PatientPastHistory.patient_id == patient_id))
    if row is None:
        data_obj = PastHistoryDataSchema()
        resp = PatientPastHistoryResponse(
            patient_id=patient_id,
            data=data_obj,
            version=1,
            updated_at=None,
            updated_by_name=None,
        )
    else:
        resp = PatientPastHistoryResponse(
            patient_id=patient_id,
            data=PastHistoryDataSchema.model_validate(row.data or default_past_history_data()),
            version=row.version,
            updated_at=row.updated_at,
            updated_by_name=row.updated_by_name,
        )

    if record_view:
        await log_audit(
            db,
            user_id=user.id,
            action="VIEW_PAST_HISTORY",
            entity_type="patient_past_history",
            entity_id=patient_id,
            patient_id=patient_id,
            summary=f"Viewed past history for {patient_id}",
            request=request,
        )
        await db.commit()

    return resp


@router.put("/patients/{patient_id}/past-history", response_model=PatientPastHistoryResponse)
async def save_patient_past_history(
    patient_id: str,
    payload: SavePastHistoryRequest,
    request: Request,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_patient_dept(user, patient)

    row = await db.scalar(
        select(PatientPastHistory).where(PatientPastHistory.patient_id == patient_id).with_for_update()
    )
    current_version = row.version if row is not None else 1
    if payload.version != current_version:
        raise AppError(
            "Past history was updated by another session. Reload the latest version.",
            status.HTTP_409_CONFLICT,
            "CONFLICT",
            {"currentVersion": current_version},
        )

    before_data = dict(row.data) if (row is not None and isinstance(row.data, dict)) else default_past_history_data()
    after_data = _ensure_subitem_ids(payload.data.model_dump(by_alias=True))

    changed_sections: list[str] = []
    for sec in ("medical", "surgical", "injuries", "drugs", "allergies", "family", "personal", "menstrual"):
        if before_data.get(sec) != after_data.get(sec):
            changed_sections.append(sec)

    now = datetime.now(UTC)
    actor_name = user.display_name or user.id

    if row is None:
        new_version = 2
        row = PatientPastHistory(
            patient_id=patient_id,
            data=after_data,
            version=new_version,
            updated_at=now,
            updated_by=user.id,
            updated_by_name=actor_name,
        )
        db.add(row)
    else:
        new_version = row.version + 1
        row.data = after_data
        row.version = new_version
        row.updated_at = now
        row.updated_by = user.id
        row.updated_by_name = actor_name

    rev = PatientPastHistoryRevision(
        patient_id=patient_id,
        version=new_version,
        data=after_data,
        changed_sections=changed_sections,
        changed_by=user.id,
        changed_by_name=actor_name,
        changed_at=now,
    )
    db.add(rev)

    sec_names = ", ".join(_SECTION_LABELS.get(s, s) for s in changed_sections) or "No section changes"
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_PAST_HISTORY",
        entity_type="patient_past_history",
        entity_id=patient_id,
        patient_id=patient_id,
        summary=f"Updated past history: {sec_names} for {patient_id}"[:255],
        request=request,
        before_data=_truncate_notes_for_audit(before_data),
        after_data=_truncate_notes_for_audit(after_data),
    )
    await db.commit()
    await db.refresh(row)
    await ws_manager.broadcast(
        "patient.past_history.updated",
        {"patientId": patient_id, "version": row.version, "updatedByName": row.updated_by_name},
    )
    return PatientPastHistoryResponse(
        patient_id=patient_id,
        data=PastHistoryDataSchema.model_validate(row.data),
        version=row.version,
        updated_at=row.updated_at,
        updated_by_name=row.updated_by_name,
    )


@router.get("/patients/{patient_id}/past-history/revisions", response_model=PaginatedResponse[PastHistoryRevisionOut])
async def list_past_history_revisions(
    patient_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_patient_dept(user, patient)

    total = int(
        await db.scalar(
            select(func.count(PatientPastHistoryRevision.id)).where(PatientPastHistoryRevision.patient_id == patient_id)
        )
        or 0
    )
    rows = (
        await db.scalars(
            select(PatientPastHistoryRevision)
            .where(PatientPastHistoryRevision.patient_id == patient_id)
            .order_by(PatientPastHistoryRevision.version.desc(), PatientPastHistoryRevision.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    return PaginatedResponse(
        items=[
            PastHistoryRevisionOut(
                id=r.id,
                patient_id=r.patient_id,
                version=r.version,
                changed_sections=list(r.changed_sections or []),
                changed_by_name=r.changed_by_name,
                changed_at=r.changed_at,
                data=PastHistoryDataSchema.model_validate(r.data or default_past_history_data()),
            )
            for r in rows
        ],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("/visits/{visit_id}/past-history/review", response_model=ConsultationSchema)
async def review_visit_past_history(
    visit_id: str,
    request: Request,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    from app.api.v1.visits import serialize_consultation

    visit = await db.scalar(select(Visit).where(Visit.id == visit_id))
    if visit is None:
        raise AppError("Visit not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    if user.role == "orthopaedics" and visit.department != (user.department or user.role):
        raise AppError("Cannot access visit from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")
    if visit.status == "Finalized":
        raise AppError(
            "This consultation is finalized and locked. Reopen as Draft to mark past history reviewed.",
            status.HTTP_409_CONFLICT,
            "VISIT_LOCKED",
        )

    ph_row = await db.scalar(select(PatientPastHistory).where(PatientPastHistory.patient_id == visit.patient_id))
    snapshot = dict(ph_row.data) if (ph_row is not None and isinstance(ph_row.data, dict)) else default_past_history_data()

    now = datetime.now(UTC)
    reviewer_name = user.display_name or user.id
    visit.past_history_snapshot = snapshot
    visit.past_history_reviewed_at = now
    visit.past_history_reviewed_by = reviewer_name
    med_txt, allergy_txt = generate_legacy_history_texts(snapshot)
    if med_txt:
        visit.medical_history = med_txt
    if allergy_txt:
        visit.allergies = allergy_txt
    visit.version += 1

    await log_audit(
        db,
        user_id=user.id,
        action="REVIEW_PAST_HISTORY",
        entity_type="consultation",
        entity_id=visit.id,
        patient_id=visit.patient_id,
        summary=f"Reviewed past history on {visit.id}",
        request=request,
        after_data={"visitId": visit.id, "reviewedBy": reviewer_name},
    )
    await db.commit()
    await db.refresh(visit)
    await ws_manager.broadcast(
        "visit.updated",
        {"id": visit.id, "patientId": visit.patient_id, "department": visit.department, "status": visit.status},
    )
    return await serialize_consultation(db, visit)


@router.get("/catalog/past-history", response_model=PastHistoryCatalogResponse)
async def get_past_history_catalog(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("orthopaedics", "admin")),
):
    rows = (
        await db.scalars(
            select(PastHistoryCatalogItem)
            .where(PastHistoryCatalogItem.deleted_at.is_(None), PastHistoryCatalogItem.is_active.is_(True))
            .order_by(PastHistoryCatalogItem.section.asc(), PastHistoryCatalogItem.sort_order.asc(), PastHistoryCatalogItem.id.asc())
        )
    ).all()

    sig_src = "|".join(f"{r.id}:{r.updated_at.isoformat() if r.updated_at else ''}:{r.content_status}" for r in rows)
    etag = f'"{hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:16]}"'
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, max-age=60"
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag, "Cache-Control": "private, max-age=60"})

    sections: dict[str, list[PastHistoryCatalogItemOut]] = {}
    allergy_synonyms: dict[str, list[str]] = {}
    has_draft = False

    for r in rows:
        if r.content_status == "draft":
            has_draft = True
        out = _cat_out(r)
        sections.setdefault(r.section, []).append(out)
        if r.section == "allergy" and isinstance(r.config, dict) and isinstance(r.config.get("synonyms"), list):
            allergy_synonyms[r.code] = [str(s).lower() for s in r.config["synonyms"] if s]

    return PastHistoryCatalogResponse(
        content_status_notice=DRAFT_NOTICE if has_draft else "Reviewed Past History catalog.",
        has_draft_content=has_draft,
        sections=sections,
        allergy_synonyms=allergy_synonyms,
    )


# ---------------------------------------------------------------------------
# Admin-only management endpoints
# ---------------------------------------------------------------------------


@router.post("/catalog/past-history", response_model=PastHistoryCatalogItemOut, status_code=status.HTTP_201_CREATED)
async def create_past_history_catalog_item(
    payload: PastHistoryCatalogCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    existing = await db.scalar(
        select(PastHistoryCatalogItem).where(
            PastHistoryCatalogItem.section == payload.section,
            func.lower(PastHistoryCatalogItem.code) == payload.code.strip().lower(),
            PastHistoryCatalogItem.deleted_at.is_(None),
        )
    )
    if existing is not None:
        raise AppError("Catalog item with this code already exists in section.", status.HTTP_409_CONFLICT, "DUPLICATE_ITEM")

    item_id = await next_past_history_catalog_id(db)
    item = PastHistoryCatalogItem(
        id=item_id,
        section=payload.section,
        code=payload.code.strip(),
        label=payload.label.strip(),
        sort_order=payload.sort_order,
        is_active=payload.is_active,
        config=payload.config,
        content_status="draft",
    )
    db.add(item)
    await db.flush()
    out = _cat_out(item)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_PAST_HISTORY_CATALOG",
        entity_type="past_history_catalog",
        entity_id=item.id,
        summary=f"Created past history catalog item {item.code}",
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "past_history", "id": item.id})
    return out


@router.put("/catalog/past-history/{item_id}", response_model=PastHistoryCatalogItemOut)
async def update_past_history_catalog_item(
    item_id: str,
    payload: PastHistoryCatalogUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    item = await db.scalar(
        select(PastHistoryCatalogItem).where(
            PastHistoryCatalogItem.id == item_id, PastHistoryCatalogItem.deleted_at.is_(None)
        )
    )
    if item is None:
        raise AppError("Past history catalog item not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _cat_out(item).model_dump(by_alias=True, mode="json")
    for field in ("code", "label", "sort_order", "is_active", "config"):
        val = getattr(payload, field)
        if val is not None:
            setattr(item, field, val.strip() if isinstance(val, str) else val)

    await db.flush()
    out = _cat_out(item)
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_PAST_HISTORY_CATALOG",
        entity_type="past_history_catalog",
        entity_id=item.id,
        summary=f"Updated past history catalog item {item.code}",
        request=request,
        before_data=before,
        after_data=out.model_dump(by_alias=True, mode="json"),
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "past_history", "id": item.id})
    return out


@router.delete("/catalog/past-history/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_past_history_catalog_item(
    item_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    item = await db.scalar(
        select(PastHistoryCatalogItem).where(
            PastHistoryCatalogItem.id == item_id, PastHistoryCatalogItem.deleted_at.is_(None)
        )
    )
    if item is None:
        raise AppError("Past history catalog item not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _cat_out(item).model_dump(by_alias=True, mode="json")
    item.deleted_at = datetime.now(UTC)
    item.is_active = False
    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_PAST_HISTORY_CATALOG",
        entity_type="past_history_catalog",
        entity_id=item.id,
        summary=f"Deleted past history catalog item {item.code}",
        request=request,
        before_data=before,
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "past_history", "id": item.id})
    return None


@router.post("/catalog/past-history/{item_id}/review", response_model=PastHistoryCatalogItemOut)
async def mark_past_history_catalog_reviewed(
    item_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    item = await db.scalar(
        select(PastHistoryCatalogItem).where(
            PastHistoryCatalogItem.id == item_id, PastHistoryCatalogItem.deleted_at.is_(None)
        )
    )
    if item is None:
        raise AppError("Past history catalog item not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    item.content_status = "reviewed"
    item.reviewed_by = user.id
    item.reviewed_at = datetime.now(UTC)
    await db.flush()
    out = _cat_out(item)
    await log_audit(
        db,
        user_id=user.id,
        action="REVIEW_PAST_HISTORY_CATALOG",
        entity_type="past_history_catalog",
        entity_id=item.id,
        summary=f"Marked past history catalog item {item.code} as reviewed",
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "past_history", "id": item.id})
    return out
