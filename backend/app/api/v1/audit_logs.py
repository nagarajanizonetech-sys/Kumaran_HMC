from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.models.auth import AuditLog, User
from app.models.clinic import Patient
from app.schemas.common import CamelModel, PaginatedResponse
from app.services.audit import build_audit_summary, sanitize_audit_payload
from app.services.time_utils import ist_day_bounds_utc, parse_ist_date

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])

_RECEPTION_ENTITY_TYPES = (
    "patient",
    "queue",
    "invoice",
    "payment",
    "refund",
    "charge",
    "invoice_charge",
    "document",
    "follow_up",
    "enquiry",
    "settings",
    "fee_setting",
)

_DOCTOR_ENTITY_TYPES = (
    "visit",
    "consultation",
    "vitals",
    "document",
    "prescription",
    "follow_up",
    "medicine",
    "patient",
    "queue",
)

_AUTH_ENTITY_TYPES = ("auth", "user")


class AuditLogItemSchema(CamelModel):
    id: int
    timestamp: datetime
    user_id: str | None = None
    user_name: str | None = None
    role: str | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    patient_id: str | None = None
    patient_name: str | None = None
    summary: str
    ip: str | None = None


class AuditLogDetailSchema(AuditLogItemSchema):
    before_data: dict[str, Any] | None = None
    after_data: dict[str, Any] | None = None


def _scope_filter(user: User):
    if user.role == "admin":
        return None
    if user.role == "reception":
        return or_(
            AuditLog.entity_type.in_(_RECEPTION_ENTITY_TYPES),
            and_(AuditLog.entity_type.in_(_AUTH_ENTITY_TYPES), AuditLog.user_id == user.id),
        )
    if user.role == "orthopaedics":
        dept = user.department or user.role
        dept_patients = select(Patient.id).where(Patient.departments.contains([dept]))
        return or_(
            and_(
                AuditLog.entity_type.in_(_DOCTOR_ENTITY_TYPES),
                or_(AuditLog.patient_id.is_(None), AuditLog.patient_id.in_(dept_patients)),
            ),
            and_(AuditLog.entity_type.in_(_AUTH_ENTITY_TYPES), AuditLog.user_id == user.id),
        )
    return false()


def _serialize_item(
    entry: AuditLog,
    user_map: dict[str, User],
    patient_map: dict[str, str],
) -> AuditLogItemSchema:
    actor = user_map.get(entry.user_id) if entry.user_id else None
    summary = entry.summary or build_audit_summary(
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        before_data=entry.before_data,
        after_data=entry.after_data,
        patient_id=entry.patient_id,
    )
    return AuditLogItemSchema(
        id=entry.id,
        timestamp=entry.created_at,
        user_id=entry.user_id,
        user_name=actor.display_name if actor else ("System" if entry.user_id is None else entry.user_id),
        role=actor.role if actor else None,
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        patient_id=entry.patient_id,
        patient_name=patient_map.get(entry.patient_id) if entry.patient_id else None,
        summary=summary,
        ip=entry.ip_address,
    )


@router.get("", response_model=PaginatedResponse[AuditLogItemSchema])
async def list_audit_logs(
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None, alias="entityType"),
    entity_id: str | None = Query(default=None, alias="entityId"),
    patient_id: str | None = Query(default=None, alias="patientId"),
    user_id: str | None = Query(default=None, alias="userId"),
    q: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditLog)
    count_stmt = select(func.count(AuditLog.id))

    scope = _scope_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
        count_stmt = count_stmt.where(scope)

    if from_date:
        start_utc, _ = ist_day_bounds_utc(parse_ist_date(from_date))
        stmt = stmt.where(AuditLog.created_at >= start_utc)
        count_stmt = count_stmt.where(AuditLog.created_at >= start_utc)
    if to_date:
        _, end_utc = ist_day_bounds_utc(parse_ist_date(to_date))
        stmt = stmt.where(AuditLog.created_at < end_utc)
        count_stmt = count_stmt.where(AuditLog.created_at < end_utc)
    if action and action.strip():
        stmt = stmt.where(AuditLog.action == action.strip())
        count_stmt = count_stmt.where(AuditLog.action == action.strip())
    if entity_type and entity_type.strip():
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip())
        count_stmt = count_stmt.where(AuditLog.entity_type == entity_type.strip())
    if entity_id and entity_id.strip():
        stmt = stmt.where(AuditLog.entity_id == entity_id.strip())
        count_stmt = count_stmt.where(AuditLog.entity_id == entity_id.strip())
    if patient_id and patient_id.strip():
        stmt = stmt.where(AuditLog.patient_id == patient_id.strip())
        count_stmt = count_stmt.where(AuditLog.patient_id == patient_id.strip())
    if user_id and user_id.strip():
        stmt = stmt.where(AuditLog.user_id == user_id.strip())
        count_stmt = count_stmt.where(AuditLog.user_id == user_id.strip())
    if q and q.strip():
        pat = f"%{q.strip().lower()}%"
        q_cond = or_(
            func.lower(func.coalesce(AuditLog.summary, "")).like(pat),
            func.lower(func.coalesce(AuditLog.entity_id, "")).like(pat),
            func.lower(func.coalesce(AuditLog.patient_id, "")).like(pat),
            func.lower(AuditLog.action).like(pat),
        )
        stmt = stmt.where(q_cond)
        count_stmt = count_stmt.where(q_cond)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    user_ids = {r.user_id for r in rows if r.user_id}
    patient_ids = {r.patient_id for r in rows if r.patient_id}

    user_map: dict[str, User] = {}
    if user_ids:
        for u in (await db.scalars(select(User).where(User.id.in_(user_ids)))).all():
            user_map[u.id] = u

    patient_map: dict[str, str] = {}
    if patient_ids:
        for pid, pname in (
            await db.execute(select(Patient.id, Patient.full_name).where(Patient.id.in_(patient_ids)))
        ).all():
            patient_map[pid] = pname

    return PaginatedResponse(
        items=[_serialize_item(r, user_map, patient_map) for r in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/{audit_id}", response_model=AuditLogDetailSchema)
async def get_audit_log_detail(
    audit_id: int,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    entry = await db.scalar(select(AuditLog).where(AuditLog.id == audit_id))
    if entry is None:
        raise AppError("Audit log entry not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    scope = _scope_filter(user)
    if scope is not None:
        allowed = await db.scalar(
            select(AuditLog.id).where(AuditLog.id == audit_id, scope)
        )
        if allowed is None:
            raise AppError("You do not have permission to view this audit entry.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")

    user_map: dict[str, User] = {}
    if entry.user_id:
        u = await db.scalar(select(User).where(User.id == entry.user_id))
        if u:
            user_map[u.id] = u

    patient_map: dict[str, str] = {}
    if entry.patient_id:
        pname = await db.scalar(select(Patient.full_name).where(Patient.id == entry.patient_id))
        if pname:
            patient_map[entry.patient_id] = pname

    base = _serialize_item(entry, user_map, patient_map)
    return AuditLogDetailSchema(
        **base.model_dump(),
        before_data=sanitize_audit_payload(entry.before_data, truncate_clinical=True),
        after_data=sanitize_audit_payload(entry.after_data, truncate_clinical=True),
    )
