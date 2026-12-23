from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.api.v1.queue import _resolve_doctor
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import Patient
from app.models.extras import FollowUp
from app.schemas.clinic import DepartmentLiteral
from app.schemas.common import CamelModel, PaginatedResponse
from app.services.audit import log_audit
from app.services.counters import next_counter
from app.services.time_utils import today_ist

router = APIRouter(prefix="/follow-ups", tags=["follow-ups"])

FollowUpStatusLiteral = Literal["Upcoming", "Completed", "Overdue", "Rescheduled", "Cancelled"]
ReminderStatusLiteral = Literal["Not sent", "Queued", "Sent"]
ReminderActionLiteral = Literal["queue", "send", "two-days-before", "on-date", "manual"]


class FollowUpCreateRequest(CamelModel):
    patient_id: str
    department: DepartmentLiteral
    doctor: str
    date: str
    note: str | None = Field(default=None, max_length=240)


class FollowUpUpdateRequest(CamelModel):
    status: FollowUpStatusLiteral | None = None
    date: str | None = None
    note: str | None = Field(default=None, max_length=240)
    reminder_status: ReminderStatusLiteral | None = None
    reminder_action: ReminderActionLiteral | None = None


class FollowUpSchema(CamelModel):
    id: str
    patient_id: str
    department: DepartmentLiteral
    doctor: str
    date: str
    status: FollowUpStatusLiteral
    reminder_status: ReminderStatusLiteral
    note: str | None = None


def _derive_status(stored_status: str, date_str: str) -> str:
    if stored_status in ("Upcoming", "Rescheduled") and date_str < today_ist().isoformat():
        return "Overdue"
    return stored_status


def _serialize(fu: FollowUp) -> FollowUpSchema:
    return FollowUpSchema(
        id=fu.id,
        patient_id=fu.patient_id,
        department=fu.department,  # type: ignore[arg-type]
        doctor=fu.doctor_name,
        date=fu.date,
        status=_derive_status(fu.status, fu.date),  # type: ignore[arg-type]
        reminder_status=fu.reminder_status,  # type: ignore[arg-type]
        note=fu.note,
    )


@router.get("", response_model=PaginatedResponse[FollowUpSchema])
async def list_follow_ups(
    department: DepartmentLiteral | None = Query(default=None),
    status_filter: FollowUpStatusLiteral | None = Query(default=None, alias="status"),
    due_before: str | None = Query(default=None, alias="dueBefore"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(FollowUp).where(FollowUp.deleted_at.is_(None))
    effective_dept = department
    if user.role == "orthopaedics":
        effective_dept = user.department or user.role  # type: ignore[assignment]
    if effective_dept:
        stmt = stmt.where(FollowUp.department == effective_dept)
    if due_before:
        stmt = stmt.where(FollowUp.date <= due_before[:10])

    rows = (await db.scalars(stmt.order_by(FollowUp.date.asc()))).all()
    items = [_serialize(fu) for fu in rows]
    if status_filter:
        items = [x for x in items if x.status == status_filter]

    total = len(items)
    paged = items[(page - 1) * page_size : page * page_size]
    return PaginatedResponse(items=paged, page=page, page_size=page_size, total=total)


@router.post("", response_model=FollowUpSchema, status_code=status.HTTP_201_CREATED)
async def create_follow_up(
    request: Request,
    payload: FollowUpCreateRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    if user.role == "orthopaedics" and payload.department != (user.department or user.role):
        raise AppError("Cannot create follow-up for another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    patient = await db.scalar(select(Patient).where(Patient.id == payload.patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    doc_id, doc_name = await _resolve_doctor(db, payload.doctor, payload.department)
    fu_num = await next_counter(db, "followup", start_at=500)
    fu = FollowUp(
        id=f"FU-{fu_num}",
        patient_id=patient.id,
        department=payload.department,
        doctor_id=doc_id,
        doctor_name=doc_name,
        date=payload.date[:10],
        status="Upcoming",
        reminder_status="Not sent",
        note=payload.note,
    )
    db.add(fu)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_FOLLOW_UP",
        entity_type="follow_up",
        entity_id=fu.id,
        request=request,
        after_data={"patientId": patient.id, "date": fu.date, "department": fu.department},
    )
    await db.commit()
    await db.refresh(fu)
    await ws_manager.broadcast("follow_up.created", {"id": fu.id})
    return _serialize(fu)


@router.patch("/{follow_up_id}", response_model=FollowUpSchema)
async def update_follow_up(
    follow_up_id: str,
    request: Request,
    payload: FollowUpUpdateRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    fu = await db.scalar(select(FollowUp).where(FollowUp.id == follow_up_id, FollowUp.deleted_at.is_(None)))
    if fu is None:
        raise AppError("Follow-up not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    if user.role == "orthopaedics" and fu.department != (user.department or user.role):
        raise AppError("Cannot update follow-up from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    if user.role == "reception" and payload.note is not None:
        raise AppError("Only doctors can edit follow-up notes.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    next_date = payload.date[:10] if payload.date is not None else None
    if fu.status == "Completed":
        if (next_date is not None and next_date != fu.date) or (
            payload.status is not None and payload.status != fu.status
        ):
            raise AppError(
                "Completed follow-ups cannot change date or status.",
                status.HTTP_409_CONFLICT,
                "INVALID_TRANSITION",
            )
    elif next_date is not None and next_date < today_ist().isoformat():
        raise AppError(
            "Follow-up date cannot be in the past.",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VALIDATION_ERROR",
        )

    before = {"status": fu.status, "date": fu.date, "note": fu.note, "reminderStatus": fu.reminder_status}
    if payload.status is not None:
        fu.status = payload.status
    if next_date is not None:
        fu.date = next_date
    if payload.note is not None:
        fu.note = payload.note.strip() or None

    if payload.reminder_action == "send":
        fu.reminder_status = "Sent"
    elif payload.reminder_action in ("queue", "two-days-before", "on-date", "manual"):
        fu.reminder_status = "Queued"
    if payload.reminder_status is not None:
        fu.reminder_status = payload.reminder_status

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_FOLLOW_UP",
        entity_type="follow_up",
        entity_id=fu.id,
        patient_id=fu.patient_id,
        request=request,
        before_data=before,
        after_data={"status": fu.status, "date": fu.date, "note": fu.note, "reminderStatus": fu.reminder_status},
    )
    await db.commit()
    await db.refresh(fu)
    await ws_manager.broadcast("follow_up.updated", {"id": fu.id})
    return _serialize(fu)


@router.delete("/{follow_up_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_follow_up(
    follow_up_id: str,
    request: Request,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    fu = await db.scalar(select(FollowUp).where(FollowUp.id == follow_up_id, FollowUp.deleted_at.is_(None)))
    if fu is None:
        raise AppError("Follow-up not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    if user.role == "orthopaedics" and fu.department != (user.department or user.role):
        raise AppError("Cannot delete follow-up from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    before = {"status": fu.status, "date": fu.date, "note": fu.note, "patientId": fu.patient_id}
    fu.deleted_at = datetime.now(UTC)
    fu.deleted_by = user.id

    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_FOLLOW_UP",
        entity_type="follow_up",
        entity_id=fu.id,
        patient_id=fu.patient_id,
        request=request,
        before_data=before,
    )
    await db.commit()
    await ws_manager.broadcast("follow_up.deleted", {"id": fu.id})
    return None
