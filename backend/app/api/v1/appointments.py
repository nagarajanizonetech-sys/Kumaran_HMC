from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.api.v1.queue import _resolve_doctor
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import Appointment, Patient
from app.schemas.appointments import (
    AppointmentCreateRequest,
    AppointmentSchema,
    AppointmentStatusLiteral,
    AppointmentUpdateRequest,
)
from app.schemas.clinic import DepartmentLiteral
from app.schemas.common import PaginatedResponse
from app.services.audit import log_audit
from app.services.counters import next_appointment_id
from app.services.time_utils import ist_day_bounds_utc, parse_ist_date

router = APIRouter(prefix="/appointments", tags=["appointments"])
settings = get_settings()

_ALLOWED_APPT_TRANSITIONS = {
    "Scheduled": {"Checked-in", "Cancelled", "No-show"},
    "Checked-in": {"In progress", "Cancelled", "No-show"},
    "In progress": {"Completed"},
    "Completed": set(),
    "Cancelled": set(),
    "No-show": set(),
}


def _serialize(a: Appointment) -> AppointmentSchema:
    return AppointmentSchema(
        id=a.id,
        patient_id=a.patient_id,
        department=a.department,  # type: ignore[arg-type]
        doctor=a.doctor_name,
        starts_at=a.starts_at,
        visit_type=a.visit_type,  # type: ignore[arg-type]
        note=a.note,
        status=a.status,  # type: ignore[arg-type]
    )


async def _check_double_booking(
    db: AsyncSession,
    *,
    doctor_id: str | None,
    doctor_name: str,
    starts_at,
    exclude_id: str | None = None,
) -> None:
    window = timedelta(minutes=settings.APPOINTMENT_SLOT_MINUTES)
    stmt = select(Appointment).where(
        Appointment.status.notin_(("Cancelled", "No-show")),
        Appointment.starts_at > starts_at - window,
        Appointment.starts_at < starts_at + window,
    )
    if doctor_id:
        stmt = stmt.where(Appointment.doctor_id == doctor_id)
    else:
        stmt = stmt.where(func.lower(Appointment.doctor_name) == doctor_name.strip().lower())
    if exclude_id:
        stmt = stmt.where(Appointment.id != exclude_id)

    conflict = await db.scalar(stmt)
    if conflict is not None:
        raise AppError(
            "Doctor already has an appointment scheduled within this time slot.",
            status.HTTP_409_CONFLICT,
            "DOUBLE_BOOKING",
            {"conflictingAppointmentId": conflict.id},
        )


@router.get("", response_model=PaginatedResponse[AppointmentSchema])
async def list_appointments(
    department: DepartmentLiteral | None = Query(default=None),
    date: str | None = Query(default=None),
    status_filter: AppointmentStatusLiteral | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Appointment)
    count_stmt = select(func.count(Appointment.id))

    effective_dept = department
    if user.role == "orthopaedics":
        effective_dept = user.department or user.role  # type: ignore[assignment]

    if effective_dept:
        stmt = stmt.where(Appointment.department == effective_dept)
        count_stmt = count_stmt.where(Appointment.department == effective_dept)

    if status_filter:
        stmt = stmt.where(Appointment.status == status_filter)
        count_stmt = count_stmt.where(Appointment.status == status_filter)

    if date:
        start_utc, end_utc = ist_day_bounds_utc(parse_ist_date(date))
        stmt = stmt.where(Appointment.starts_at >= start_utc, Appointment.starts_at <= end_utc)
        count_stmt = count_stmt.where(Appointment.starts_at >= start_utc, Appointment.starts_at <= end_utc)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(Appointment.starts_at.asc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()

    return PaginatedResponse(
        items=[_serialize(a) for a in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("", response_model=AppointmentSchema, status_code=status.HTTP_201_CREATED)
async def create_appointment(
    request: Request,
    payload: AppointmentCreateRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == payload.patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    doctor_id, doctor_name = await _resolve_doctor(db, payload.doctor, payload.department)
    await _check_double_booking(
        db,
        doctor_id=doctor_id,
        doctor_name=doctor_name,
        starts_at=payload.starts_at,
    )

    appt_id = await next_appointment_id(db)
    appt = Appointment(
        id=appt_id,
        patient_id=patient.id,
        department=payload.department,
        doctor_id=doctor_id,
        doctor_name=doctor_name,
        starts_at=payload.starts_at,
        visit_type=payload.visit_type,
        note=payload.note,
        status="Scheduled",
    )
    db.add(appt)

    if payload.department not in patient.departments:
        patient.departments = [*patient.departments, payload.department]

    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_APPOINTMENT",
        entity_type="appointment",
        entity_id=appt.id,
        request=request,
        after_data={"patientId": patient.id, "startsAt": appt.starts_at.isoformat(), "doctor": doctor_name},
    )
    await db.commit()
    await db.refresh(appt)
    await ws_manager.broadcast("appointment.created", {"id": appt.id})
    return _serialize(appt)


@router.patch("/{appointment_id}", response_model=AppointmentSchema)
async def update_appointment(
    appointment_id: str,
    request: Request,
    payload: AppointmentUpdateRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    appt = await db.scalar(select(Appointment).where(Appointment.id == appointment_id))
    if appt is None:
        raise AppError("Appointment not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    if user.role == "orthopaedics" and appt.department != (user.department or user.role):
        raise AppError("Cannot modify appointment from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    before = {"status": appt.status, "startsAt": appt.starts_at.isoformat(), "doctor": appt.doctor_name}

    is_reschedule = payload.starts_at is not None and payload.starts_at != appt.starts_at
    if payload.status is not None and payload.status != appt.status:
        allowed = _ALLOWED_APPT_TRANSITIONS.get(appt.status, set())
        # Allow reschedule back to Scheduled if current status is Checked-in and startsAt is updated
        if is_reschedule and payload.status == "Scheduled" and appt.status in ("Scheduled", "Checked-in", "In progress"):
            pass
        elif payload.status not in allowed:
            raise AppError(
                f"Cannot transition appointment from {appt.status} to {payload.status}.",
                status.HTTP_409_CONFLICT,
                "INVALID_TRANSITION",
            )
        appt.status = payload.status

    new_dept = payload.department or appt.department
    new_doc_id = appt.doctor_id
    new_doc_name = appt.doctor_name
    if payload.doctor is not None or payload.department is not None:
        new_doc_id, new_doc_name = await _resolve_doctor(db, payload.doctor or appt.doctor_name, new_dept)

    new_starts_at = payload.starts_at or appt.starts_at
    if (is_reschedule or payload.doctor is not None) and appt.status not in ("Cancelled", "No-show"):
        await _check_double_booking(
            db,
            doctor_id=new_doc_id,
            doctor_name=new_doc_name,
            starts_at=new_starts_at,
            exclude_id=appt.id,
        )

    appt.department = new_dept
    appt.doctor_id = new_doc_id
    appt.doctor_name = new_doc_name
    appt.starts_at = new_starts_at
    if payload.visit_type is not None:
        appt.visit_type = payload.visit_type
    if payload.note is not None:
        appt.note = payload.note

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_APPOINTMENT",
        entity_type="appointment",
        entity_id=appt.id,
        request=request,
        before_data=before,
        after_data={"status": appt.status, "startsAt": appt.starts_at.isoformat(), "doctor": appt.doctor_name},
    )
    await db.commit()
    await db.refresh(appt)
    await ws_manager.broadcast("appointment.created", {"id": appt.id})
    return _serialize(appt)
