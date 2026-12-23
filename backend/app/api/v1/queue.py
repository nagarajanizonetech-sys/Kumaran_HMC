from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.api.v1.settings import get_bmi_scheme, get_fee_map
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import (
    Invoice,
    InvoiceCharge,
    Patient,
    Payment,
    QueueEntry,
    Refund,
    Visit,
)
from app.schemas.clinic import (
    DepartmentLiteral,
    QueueCreateRequest,
    QueueEntrySchema,
    QueueStatusLiteral,
    QueueUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.audit import log_audit
from app.services.bmi import BmiSchemeLiteral, enrich_vitals_for_write, resolve_vitals_for_response
from app.services.counters import (
    next_daily_token,
    next_invoice_id,
    next_queue_id,
    next_visit_id,
)
from app.services.invoice_calc import compute_invoice_totals
from app.services.time_utils import ist_day_bounds_utc, parse_ist_date, today_ist

router = APIRouter(prefix="/queue", tags=["queue"])

_ALLOWED_TRANSITIONS = {
    "Waiting": {"Consulting"},
    "Consulting": {"Completed"},
    "Completed": set(),
}


async def _payment_status_for_visit(db: AsyncSession, visit_id: str | None) -> str:
    if not visit_id:
        return "Due"
    inv = await db.scalar(select(Invoice).where(Invoice.visit_id == visit_id))
    if inv is None:
        return "Due"
    charges = (await db.scalars(select(InvoiceCharge).where(InvoiceCharge.invoice_id == inv.id))).all()
    payments = (await db.scalars(select(Payment).where(Payment.invoice_id == inv.id))).all()
    refunds = (await db.scalars(select(Refund).where(Refund.invoice_id == inv.id))).all()
    _, _, _, inv_status = compute_invoice_totals(inv.consultation_fee, charges, payments, refunds)
    return inv_status


def _serialize_queue(
    q: QueueEntry,
    payment_status: str,
    *,
    patient_dob=None,
    bmi_scheme: BmiSchemeLiteral = "asia_pacific",
) -> QueueEntrySchema:
    resolved_vitals = resolve_vitals_for_response(
        q.vitals,
        dob=patient_dob,
        at_dt=q.arrival_at,
        scheme=bmi_scheme,
    )
    return QueueEntrySchema(
        id=q.id,
        token=q.token,
        patient_id=q.patient_id,
        visit_id=q.visit_id,
        department=q.department,  # type: ignore[arg-type]
        doctor=q.doctor_name,
        arrival_at=q.arrival_at,
        status=q.status,  # type: ignore[arg-type]
        payment_status=payment_status,  # type: ignore[arg-type]
        visit_type=q.visit_type,  # type: ignore[arg-type]
        note=q.note,
        vitals=resolved_vitals,
    )


async def _resolve_doctor(db: AsyncSession, doctor_name: str, department: str) -> tuple[str | None, str]:
    doc = await db.scalar(
        select(User).where(
            User.is_active.is_(True),
            User.role == "orthopaedics",
            func.lower(User.display_name) == doctor_name.strip().lower(),
        )
    )
    if doc is not None:
        return doc.id, doc.display_name
    fallback = await db.scalar(
        select(User).where(User.is_active.is_(True), User.role == department)
    )
    if fallback is not None:
        return fallback.id, doctor_name.strip() or fallback.display_name
    return None, doctor_name.strip()


@router.get("", response_model=PaginatedResponse[QueueEntrySchema])
async def list_queue(
    department: DepartmentLiteral | None = Query(default=None),
    status_filter: QueueStatusLiteral | None = Query(default=None, alias="status"),
    date: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(QueueEntry)
    count_stmt = select(func.count(QueueEntry.id))

    effective_dept = department
    if user.role == "orthopaedics":
        effective_dept = user.department or user.role  # type: ignore[assignment]

    if effective_dept:
        stmt = stmt.where(QueueEntry.department == effective_dept)
        count_stmt = count_stmt.where(QueueEntry.department == effective_dept)

    if status_filter:
        stmt = stmt.where(QueueEntry.status == status_filter)
        count_stmt = count_stmt.where(QueueEntry.status == status_filter)

    if date:
        start_utc, end_utc = ist_day_bounds_utc(parse_ist_date(date))
        stmt = stmt.where(QueueEntry.arrival_at >= start_utc, QueueEntry.arrival_at <= end_utc)
        count_stmt = count_stmt.where(QueueEntry.arrival_at >= start_utc, QueueEntry.arrival_at <= end_utc)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(QueueEntry.arrival_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()

    bmi_scheme = await get_bmi_scheme(db)
    patient_ids = list({row.patient_id for row in rows})
    dob_map: dict[str, Any] = {}
    if patient_ids:
        pat_rows = (
            await db.execute(select(Patient.id, Patient.date_of_birth).where(Patient.id.in_(patient_ids)))
        ).all()
        dob_map = {pid: dob for pid, dob in pat_rows}

    items: list[QueueEntrySchema] = []
    for row in rows:
        p_status = await _payment_status_for_visit(db, row.visit_id)
        items.append(
            _serialize_queue(
                row,
                p_status,
                patient_dob=dob_map.get(row.patient_id),
                bmi_scheme=bmi_scheme,
            )
        )

    return PaginatedResponse(items=items, page=page, page_size=page_size, total=total)


@router.post("", response_model=QueueEntrySchema, status_code=status.HTTP_201_CREATED)
async def create_queue_entry(
    request: Request,
    payload: QueueCreateRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == payload.patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    start_utc, end_utc = ist_day_bounds_utc(today_ist())
    active_dup = await db.scalar(
        select(QueueEntry).where(
            QueueEntry.patient_id == payload.patient_id,
            QueueEntry.department == payload.department,
            QueueEntry.status.in_(("Waiting", "Consulting")),
            QueueEntry.arrival_at >= start_utc,
            QueueEntry.arrival_at <= end_utc,
        )
    )
    if active_dup is not None:
        raise AppError(
            "Patient already has an active queue entry in this department today.",
            status.HTTP_409_CONFLICT,
            "DUPLICATE_ACTIVE_QUEUE",
        )

    now = datetime.now(UTC)
    token = await next_daily_token(db, payload.department)
    queue_id = await next_queue_id(db)
    visit_id = await next_visit_id(db)
    invoice_id = await next_invoice_id(db)

    doctor_id, doctor_name = await _resolve_doctor(db, payload.doctor, payload.department)
    fee_map = await get_fee_map(db)
    consultation_fee = fee_map[payload.department]

    vitals_dict = enrich_vitals_for_write(
        payload.vitals.model_dump(by_alias=True) if payload.vitals else None
    )

    visit = Visit(
        id=visit_id,
        patient_id=patient.id,
        department=payload.department,
        doctor_id=doctor_id,
        visited_at=now,
        vitals=vitals_dict,
        status="Draft",
        version=1,
    )
    db.add(visit)
    await db.flush()

    invoice = Invoice(
        id=invoice_id,
        patient_id=patient.id,
        visit_id=visit.id,
        department=payload.department,
        visit_label=f"{payload.visit_type} · {token}",
        date=now,
        consultation_fee=consultation_fee,
    )
    db.add(invoice)

    entry = QueueEntry(
        id=queue_id,
        token=token,
        patient_id=patient.id,
        visit_id=visit.id,
        department=payload.department,
        doctor_id=doctor_id,
        doctor_name=doctor_name,
        arrival_at=now,
        status="Waiting",
        visit_type=payload.visit_type,
        note=payload.note,
        vitals=vitals_dict,
    )
    db.add(entry)

    if payload.department not in patient.departments:
        patient.departments = [*patient.departments, payload.department]
    patient.latest_visit_at = now

    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_QUEUE_ENTRY",
        entity_type="queue",
        entity_id=entry.id,
        request=request,
        after_data={"token": token, "visitId": visit.id, "invoiceId": invoice.id, "patientId": patient.id},
    )
    await db.commit()
    await db.refresh(entry)
    await ws_manager.broadcast("queue.created", {"id": entry.id, "token": entry.token, "visitId": visit.id})

    bmi_scheme = await get_bmi_scheme(db)
    return _serialize_queue(entry, "Due", patient_dob=patient.date_of_birth, bmi_scheme=bmi_scheme)


@router.patch("/{queue_id}", response_model=QueueEntrySchema)
async def update_queue_entry(
    queue_id: str,
    request: Request,
    payload: QueueUpdateRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    entry = await db.scalar(select(QueueEntry).where(QueueEntry.id == queue_id))
    if entry is None:
        raise AppError("Queue entry not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    if user.role == "orthopaedics" and entry.department != (user.department or user.role):
        raise AppError("Cannot modify queue entry from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    before = {"status": entry.status, "doctor": entry.doctor_name, "department": entry.department}
    after: dict[str, Any] = {}

    if payload.status is not None and payload.status != entry.status:
        if payload.status not in _ALLOWED_TRANSITIONS.get(entry.status, set()):
            raise AppError(
                f"Cannot transition queue entry from {entry.status} to {payload.status}.",
                status.HTTP_409_CONFLICT,
                "INVALID_TRANSITION",
            )
        entry.status = payload.status

    if payload.department is not None:
        entry.department = payload.department
    if payload.doctor is not None:
        doc_id, doc_name = await _resolve_doctor(db, payload.doctor, entry.department)
        entry.doctor_id = doc_id
        entry.doctor_name = doc_name
    if payload.visit_type is not None:
        entry.visit_type = payload.visit_type
    if payload.note is not None:
        entry.note = payload.note
    if payload.vitals is not None:
        before["vitals"] = dict(entry.vitals) if isinstance(entry.vitals, dict) else entry.vitals
        vitals_dict = enrich_vitals_for_write(payload.vitals.model_dump(by_alias=True))
        entry.vitals = vitals_dict
        after["vitals"] = vitals_dict
        if entry.visit_id:
            visit = await db.scalar(select(Visit).where(Visit.id == entry.visit_id))
            if visit is not None:
                visit.vitals = vitals_dict

    if payload.patient_phone or payload.patient_full_name or payload.patient_address:
        patient = await db.scalar(select(Patient).where(Patient.id == entry.patient_id))
        if patient is not None:
            if payload.patient_phone:
                patient.phone = payload.patient_phone.strip()
            if payload.patient_full_name:
                patient.full_name = payload.patient_full_name.strip()
            if payload.patient_address:
                patient.address = payload.patient_address.strip()

    after = {"status": entry.status, "doctor": entry.doctor_name, "department": entry.department, **after}
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_QUEUE_ENTRY",
        entity_type="queue",
        entity_id=entry.id,
        patient_id=entry.patient_id,
        request=request,
        before_data=before,
        after_data=after,
    )
    await db.commit()
    await db.refresh(entry)
    await ws_manager.broadcast("queue.updated", {"id": entry.id, "status": entry.status})

    p_status = await _payment_status_for_visit(db, entry.visit_id)
    return _serialize_queue(entry, p_status)
