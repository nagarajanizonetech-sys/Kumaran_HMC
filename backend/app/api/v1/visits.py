import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.api.v1.settings import get_bmi_scheme
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import (
    Patient,
    PrescriptionImage,
    PrescriptionItem,
    QueueEntry,
    Visit,
    VisitProcedure,
)
from app.models.extras import Document, PatientPastHistory
from app.schemas.clinic import DepartmentLiteral, VitalsSchema
from app.schemas.common import PaginatedResponse
from app.schemas.past_history import generate_legacy_history_texts
from app.schemas.visits import (
    ChargeItemSchema,
    ConsultationSchema,
    ConsultationStatusLiteral,
    ExamFindingSchema,
    InvestigationOrderSchema,
    PatientDocumentSchema,
    PrescriptionImageSchema,
    PrescriptionItemSchema,
    SaveConsultationRequest,
    SkipInvestigationOrderRequest,
)
from app.services.audit import log_audit
from app.services.bmi import BmiSchemeLiteral, enrich_vitals_for_write, resolve_vitals_for_response
from app.services.counters import next_investigation_order_id

router = APIRouter(prefix="/visits", tags=["visits"])


async def serialize_consultation(
    db: AsyncSession,
    v: Visit,
    *,
    patient_dob: date | None = None,
    bmi_scheme: BmiSchemeLiteral | None = None,
) -> ConsultationSchema:
    rx_rows = (
        await db.scalars(
            select(PrescriptionItem)
            .where(PrescriptionItem.visit_id == v.id)
            .order_by(PrescriptionItem.sort_order.asc())
        )
    ).all()
    rx_imgs = (
        await db.scalars(
            select(PrescriptionImage)
            .where(PrescriptionImage.visit_id == v.id)
            .order_by(PrescriptionImage.uploaded_at.desc())
        )
    ).all()
    procs = (
        await db.scalars(
            select(VisitProcedure)
            .where(VisitProcedure.visit_id == v.id)
            .order_by(VisitProcedure.created_at.asc())
        )
    ).all()
    docs = (
        await db.scalars(
            select(Document)
            .where(Document.visit_id == v.id, Document.deleted_at.is_(None))
            .order_by(Document.uploaded_at.desc())
        )
    ).all()

    order_doc_counts: dict[str, int] = {}
    for d in docs:
        if d.investigation_order_id:
            order_doc_counts[d.investigation_order_id] = order_doc_counts.get(d.investigation_order_id, 0) + 1

    hydrated_orders: list[InvestigationOrderSchema] = []
    for raw_ord in (v.investigation_orders or []):
        if not isinstance(raw_ord, dict):
            continue
        oid = str(raw_ord.get("id") or "")
        doc_count = order_doc_counts.get(oid, 0)
        is_skipped = bool(raw_ord.get("skipped"))
        derived_status = "Received" if doc_count > 0 else ("Skipped" if is_skipped else "Pending")
        hydrated_orders.append(
            InvestigationOrderSchema.model_validate(
                {
                    **raw_ord,
                    "status": derived_status,
                    "documentCount": doc_count,
                }
            )
        )

    if patient_dob is None:
        patient_dob = await db.scalar(select(Patient.date_of_birth).where(Patient.id == v.patient_id))
    if bmi_scheme is None:
        bmi_scheme = await get_bmi_scheme(db)

    resolved_vitals = resolve_vitals_for_response(
        v.vitals,
        dob=patient_dob,
        at_dt=v.visited_at,
        scheme=bmi_scheme,
    )
    return ConsultationSchema(
        id=v.id,
        patient_id=v.patient_id,
        department=v.department,  # type: ignore[arg-type]
        visited_at=v.visited_at,
        vitals=VitalsSchema.model_validate(resolved_vitals),
        symptoms=v.symptoms,
        medical_history=v.medical_history,
        allergies=v.allergies,
        examination=v.examination,
        assessment=v.assessment,
        diagnosis=v.diagnosis,
        treatment_plan=v.treatment_plan,
        investigation=v.investigation,
        prescription=[
            PrescriptionItemSchema(
                id=r.id,
                medicine_name=r.medicine_name,
                strength=r.strength,
                dosage=r.dosage,
                route=r.route,
                frequency=r.frequency,
                duration=r.duration,
                instructions=r.instructions,
                applied_areas=r.applied_areas,
            )
            for r in rx_rows
        ],
        prescription_images=[
            PrescriptionImageSchema(
                id=img.id,
                name=img.name,
                mime_type=img.mime_type,
                size=img.size,
                uploaded_at=img.uploaded_at,
                url=img.url,
            )
            for img in rx_imgs
        ],
        documents=[
            PatientDocumentSchema(
                id=d.id,
                patient_id=d.patient_id,
                visit_id=d.visit_id,
                investigation_order_id=d.investigation_order_id,
                requested_label=d.requested_label,
                name=d.name,
                mime_type=d.mime_type,
                size=d.size,
                category=d.category,
                uploaded_at=d.uploaded_at,
                url=f"/api/v1/documents/files/{d.id}",
            )
            for d in docs
        ],
        procedures=[
            ChargeItemSchema(
                id=p.id,
                description=p.description,
                amount=float(p.amount),
                added_by=p.added_by,
                created_at=p.created_at,
                qty=p.qty,
                unit_price=float(p.unit_price) if p.unit_price is not None else None,
            )
            for p in procs
        ],
        follow_up_date=v.follow_up_date,
        pain_location=v.pain_location,
        side=v.side,  # type: ignore[arg-type]
        body_region_template=v.body_region_template,
        examination_findings=[ExamFindingSchema.model_validate(item) for item in (v.examination_findings or [])],
        investigation_orders=hydrated_orders,
        past_history_snapshot=v.past_history_snapshot,
        past_history_reviewed_at=v.past_history_reviewed_at,
        past_history_reviewed_by_name=v.past_history_reviewed_by,
        status=v.status,  # type: ignore[arg-type]
        version=v.version,
    )


def _check_visit_dept(user: User, visit: Visit) -> None:
    if user.role == "orthopaedics" and visit.department != (user.department or user.role):
        raise AppError("Cannot access visit from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")


@router.get("", response_model=PaginatedResponse[ConsultationSchema])
async def list_visits(
    patient_id: str | None = Query(default=None, alias="patientId"),
    department: DepartmentLiteral | None = Query(default=None),
    status_filter: ConsultationStatusLiteral | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Visit)
    count_stmt = select(func.count(Visit.id))

    effective_dept = department
    if user.role == "orthopaedics":
        effective_dept = user.department or user.role  # type: ignore[assignment]

    if patient_id:
        stmt = stmt.where(Visit.patient_id == patient_id)
        count_stmt = count_stmt.where(Visit.patient_id == patient_id)
    if effective_dept:
        stmt = stmt.where(Visit.department == effective_dept)
        count_stmt = count_stmt.where(Visit.department == effective_dept)
    if status_filter:
        stmt = stmt.where(Visit.status == status_filter)
        count_stmt = count_stmt.where(Visit.status == status_filter)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(Visit.visited_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()

    bmi_scheme = await get_bmi_scheme(db)
    patient_ids = list({v.patient_id for v in rows})
    dob_map: dict[str, date] = {}
    if patient_ids:
        pat_rows = (
            await db.execute(select(Patient.id, Patient.date_of_birth).where(Patient.id.in_(patient_ids)))
        ).all()
        dob_map = {pid: dob for pid, dob in pat_rows}

    items = [
        await serialize_consultation(
            db,
            v,
            patient_dob=dob_map.get(v.patient_id),
            bmi_scheme=bmi_scheme,
        )
        for v in rows
    ]
    return PaginatedResponse(items=items, page=page, page_size=page_size, total=total)


@router.get("/{visit_id}/consultation", response_model=ConsultationSchema)
async def get_consultation(
    visit_id: str,
    request: Request,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    visit = await db.scalar(select(Visit).where(Visit.id == visit_id))
    if visit is None:
        raise AppError("Visit not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_visit_dept(user, visit)

    await log_audit(
        db,
        user_id=user.id,
        action="VIEW_CONSULTATION",
        entity_type="visit",
        entity_id=visit.id,
        request=request,
    )
    await db.commit()
    return await serialize_consultation(db, visit)


@router.put("/{visit_id}/consultation", response_model=ConsultationSchema)
async def save_consultation(
    visit_id: str,
    request: Request,
    payload: SaveConsultationRequest,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    visit = await db.scalar(select(Visit).where(Visit.id == visit_id))
    if visit is None:
        raise AppError("Visit not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_visit_dept(user, visit)

    if payload.version is not None and payload.version != visit.version:
        raise AppError(
            "This consultation was modified by another session. Reload the latest version.",
            status.HTTP_409_CONFLICT,
            "CONFLICT",
            {"currentVersion": visit.version},
        )

    is_reopen = visit.status == "Finalized" and payload.status == "Draft"
    if visit.status == "Finalized" and not is_reopen:
        raise AppError(
            "This consultation is finalized and locked. Reopen as Draft to edit.",
            status.HTTP_409_CONFLICT,
            "VISIT_LOCKED",
        )

    before_status = visit.status
    before_vitals = dict(visit.vitals) if isinstance(visit.vitals, dict) else visit.vitals
    vitals_changed = False
    if payload.vitals is not None:
        vitals_dict = enrich_vitals_for_write(payload.vitals.model_dump(by_alias=True))
        vitals_changed = vitals_dict != before_vitals
        visit.vitals = vitals_dict
        q_vitals_entry = await db.scalar(select(QueueEntry).where(QueueEntry.visit_id == visit.id))
        if q_vitals_entry is not None:
            q_vitals_entry.vitals = vitals_dict
    if payload.symptoms is not None:
        visit.symptoms = payload.symptoms
    if payload.medical_history is not None:
        visit.medical_history = payload.medical_history
    if payload.allergies is not None:
        visit.allergies = payload.allergies
    if payload.examination is not None:
        visit.examination = payload.examination
    if payload.assessment is not None:
        visit.assessment = payload.assessment
    if payload.diagnosis is not None:
        visit.diagnosis = payload.diagnosis
    if payload.treatment_plan is not None:
        visit.treatment_plan = payload.treatment_plan
    if payload.investigation is not None:
        visit.investigation = payload.investigation
    if payload.follow_up_date is not None:
        visit.follow_up_date = payload.follow_up_date
    if payload.pain_location is not None:
        visit.pain_location = payload.pain_location
    if payload.side is not None:
        visit.side = payload.side
    if payload.body_region_template is not None:
        visit.body_region_template = payload.body_region_template
    if payload.examination_findings is not None:
        visit.examination_findings = [item.model_dump(by_alias=True) for item in payload.examination_findings]
        if (payload.examination is None or not payload.examination.strip()) and payload.examination_findings:
            lines = []
            for f in payload.examination_findings:
                summary = (f.path_labels or {}).get("summary") or f.region_code
                note_part = f" — {f.notes.strip()}" if f.notes and f.notes.strip() else ""
                lines.append(f"• {summary}{note_part}")
            visit.examination = "\n".join(lines)
    if payload.investigation_orders is not None:
        existing_by_id = {
            str(o.get("id")): o
            for o in (visit.investigation_orders or [])
            if isinstance(o, dict) and o.get("id")
        }
        saved_orders: list[dict] = []
        for item in payload.investigation_orders:
            dumped = item.model_dump(
                by_alias=True,
                exclude={"status", "document_count"},
            )
            oid = str(dumped.get("id") or "").strip()
            if not oid or oid.startswith("TMP-"):
                oid = await next_investigation_order_id(db)
                dumped["id"] = oid
            prev_ord = existing_by_id.get(oid)
            if prev_ord and not dumped.get("skipped") and prev_ord.get("skipped") and item.skipped is False:
                dumped["skipped"] = bool(prev_ord.get("skipped"))
                dumped["skippedReason"] = prev_ord.get("skippedReason")
                dumped["skippedBy"] = prev_ord.get("skippedBy")
                dumped["skippedAt"] = prev_ord.get("skippedAt")
            saved_orders.append(dumped)
        visit.investigation_orders = saved_orders
        if (payload.investigation is None or not payload.investigation.strip()) and payload.investigation_orders:
            inv_lines = []
            for inv in payload.investigation_orders:
                parts = [inv.name]
                if inv.body_part:
                    parts.append(f"({inv.side} {inv.body_part})" if inv.side else f"({inv.body_part})")
                elif inv.side:
                    parts.append(f"({inv.side})")
                if inv.note and inv.note.strip():
                    parts.append(f"- {inv.note.strip()}")
                inv_lines.append("• " + " ".join(parts))
            visit.investigation = "\n".join(inv_lines)
    if payload.status is not None:
        visit.status = payload.status

    # Generate legacy medical_history and allergies from structured past history if not explicitly provided,
    # and refresh snapshot on Finalize if patient_past_history was updated.
    ph_row = await db.scalar(select(PatientPastHistory).where(PatientPastHistory.patient_id == visit.patient_id))
    if ph_row is not None and isinstance(ph_row.data, dict):
        if visit.status == "Finalized" and (
            visit.past_history_snapshot is None
            or (visit.past_history_reviewed_at and ph_row.updated_at and ph_row.updated_at > visit.past_history_reviewed_at)
        ):
            visit.past_history_snapshot = dict(ph_row.data)
        src_data = visit.past_history_snapshot or ph_row.data
        gen_med, gen_allergy = generate_legacy_history_texts(src_data)
        if gen_med and (payload.medical_history is None or not payload.medical_history.strip()):
            visit.medical_history = gen_med
        if gen_allergy and (payload.allergies is None or not payload.allergies.strip()):
            visit.allergies = gen_allergy

    if payload.prescription is not None:
        await db.execute(delete(PrescriptionItem).where(PrescriptionItem.visit_id == visit.id))
        for idx, item in enumerate(payload.prescription):
            rx_id = item.id or f"RX-{uuid.uuid4().hex[:10].upper()}"
            db.add(
                PrescriptionItem(
                    id=rx_id,
                    visit_id=visit.id,
                    medicine_name=item.medicine_name,
                    strength=item.strength,
                    dosage=item.dosage,
                    route=item.route,
                    frequency=item.frequency,
                    duration=item.duration,
                    instructions=item.instructions,
                    applied_areas=item.applied_areas,
                    sort_order=idx,
                )
            )

    visit.version += 1
    patient = await db.scalar(select(Patient).where(Patient.id == visit.patient_id))
    if patient is not None:
        patient.latest_visit_at = datetime.now(UTC)

    action = "SAVE_CONSULTATION"
    if is_reopen:
        action = "REOPEN_CONSULTATION"
    elif before_status != "Finalized" and visit.status == "Finalized":
        action = "FINALIZE_CONSULTATION"

    queue_completed_entry: QueueEntry | None = None
    if visit.status == "Finalized":
        q_entry = await db.scalar(select(QueueEntry).where(QueueEntry.visit_id == visit.id))
        if q_entry is not None and q_entry.status != "Completed":
            q_before = {"status": q_entry.status}
            q_entry.status = "Completed"
            queue_completed_entry = q_entry
            await log_audit(
                db,
                user_id=user.id,
                action="COMPLETE_QUEUE_ON_FINALIZE",
                entity_type="queue",
                entity_id=q_entry.id,
                patient_id=visit.patient_id,
                request=request,
                before_data=q_before,
                after_data={"status": "Completed", "visitId": visit.id},
            )

    before_audit: dict[str, Any] = {"status": before_status, "version": visit.version - 1}
    after_audit: dict[str, Any] = {"status": visit.status, "version": visit.version}
    if vitals_changed:
        before_audit["vitals"] = before_vitals
        after_audit["vitals"] = visit.vitals

    await log_audit(
        db,
        user_id=user.id,
        action=action,
        entity_type="visit",
        entity_id=visit.id,
        patient_id=visit.patient_id,
        request=request,
        before_data=before_audit,
        after_data=after_audit,
    )
    await db.commit()
    await db.refresh(visit)
    await ws_manager.broadcast("visit.updated", {"id": visit.id, "status": visit.status})
    if queue_completed_entry is not None:
        await ws_manager.broadcast("queue.updated", {"id": queue_completed_entry.id, "status": "Completed"})
    return await serialize_consultation(db, visit)


@router.patch("/{visit_id}/investigation-orders/{order_id}", response_model=ConsultationSchema)
async def update_investigation_order_skip(
    visit_id: str,
    order_id: str,
    payload: SkipInvestigationOrderRequest,
    request: Request,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    visit = await db.scalar(select(Visit).where(Visit.id == visit_id))
    if visit is None:
        raise AppError("Visit not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_visit_dept(user, visit)

    if visit.status == "Finalized":
        raise AppError(
            "This consultation is finalized and locked. Reopen as Draft to skip or un-skip reports.",
            status.HTTP_409_CONFLICT,
            "VISIT_LOCKED",
        )

    orders = list(visit.investigation_orders or [])
    target_idx = next((i for i, o in enumerate(orders) if isinstance(o, dict) and o.get("id") == order_id), None)
    if target_idx is None:
        raise AppError("Investigation order not found on this visit.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    old_order = dict(orders[target_idx])
    new_order = dict(old_order)
    if payload.skipped:
        new_order["skipped"] = True
        new_order["skippedReason"] = (payload.reason or "").strip()[:200] or None
        new_order["skippedBy"] = user.display_name or user.id
        new_order["skippedAt"] = datetime.now(UTC).isoformat()
    else:
        new_order["skipped"] = False
        new_order["skippedReason"] = None
        new_order["skippedBy"] = None
        new_order["skippedAt"] = None

    orders[target_idx] = new_order
    visit.investigation_orders = orders
    visit.version += 1

    action_name = "SKIP_INVESTIGATION_ORDER" if payload.skipped else "UNSKIP_INVESTIGATION_ORDER"
    label = str(new_order.get("name") or order_id)
    summary = (
        f"Skipped report: {label} on {visit.id}"
        if payload.skipped
        else f"Restored report: {label} on {visit.id}"
    )
    await log_audit(
        db,
        user_id=user.id,
        action=action_name,
        entity_type="consultation",
        entity_id=visit.id,
        patient_id=visit.patient_id,
        summary=summary,
        request=request,
        before_data={
            "investigationOrderId": order_id,
            "skipped": bool(old_order.get("skipped")),
            "reason": old_order.get("skippedReason"),
        },
        after_data={
            "investigationOrderId": order_id,
            "skipped": bool(new_order.get("skipped")),
            "reason": new_order.get("skippedReason"),
        },
    )
    await db.commit()
    await db.refresh(visit)
    await ws_manager.broadcast(
        "visit.updated",
        {"id": visit.id, "patientId": visit.patient_id, "department": visit.department, "status": visit.status},
    )
    return await serialize_consultation(db, visit)


@router.patch("/{visit_id}/vitals", response_model=VitalsSchema)
async def update_vitals(
    visit_id: str,
    request: Request,
    payload: VitalsSchema,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    visit = await db.scalar(select(Visit).where(Visit.id == visit_id))
    if visit is None:
        raise AppError("Visit not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_visit_dept(user, visit)

    before_vitals = dict(visit.vitals) if isinstance(visit.vitals, dict) else visit.vitals
    vitals_dict = enrich_vitals_for_write(payload.model_dump(by_alias=True))
    visit.vitals = vitals_dict

    queue_entry = await db.scalar(select(QueueEntry).where(QueueEntry.visit_id == visit.id))
    if queue_entry is not None:
        queue_entry.vitals = vitals_dict

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_VITALS",
        entity_type="visit",
        entity_id=visit.id,
        patient_id=visit.patient_id,
        request=request,
        before_data=before_vitals,
        after_data=vitals_dict,
    )
    await db.commit()
    await ws_manager.broadcast("visit.vitals_updated", {"id": visit.id})

    patient_dob = await db.scalar(select(Patient.date_of_birth).where(Patient.id == visit.patient_id))
    bmi_scheme = await get_bmi_scheme(db)
    resolved = resolve_vitals_for_response(
        vitals_dict,
        dob=patient_dob,
        at_dt=visit.visited_at,
        scheme=bmi_scheme,
    )
    return VitalsSchema.model_validate(resolved)


@router.post("/{visit_id}/charges", response_model=ChargeItemSchema, status_code=status.HTTP_410_GONE)
async def add_visit_charge(
    visit_id: str,
    _user: User = Depends(require_roles("orthopaedics", "admin")),
):
    raise AppError(
        f"Doctor-entered visit procedures for {visit_id} have been removed. Add charges via Reception billing.",
        status.HTTP_410_GONE,
        "GONE",
    )
