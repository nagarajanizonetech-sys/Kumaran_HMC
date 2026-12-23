
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import Patient
from app.schemas.clinic import (
    DepartmentLiteral,
    PatientAreaCountSchema,
    PatientCreateRequest,
    PatientSchema,
    PatientUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.audit import log_audit
from app.services.counters import next_uhid

router = APIRouter(prefix="/patients", tags=["patients"])


def _serialize_patient(p: Patient) -> PatientSchema:
    return PatientSchema(
        id=p.id,
        full_name=p.full_name,
        date_of_birth=p.date_of_birth.isoformat(),
        gender=p.gender,  # type: ignore[arg-type]
        phone=p.phone,
        email=p.email,
        address=p.address,
        area=p.area,
        emergency_contact=p.emergency_contact,
        departments=p.departments,  # type: ignore[arg-type]
        registered_at=p.registered_at,
        latest_visit_at=p.latest_visit_at,
    )


@router.get("/areas", response_model=list[PatientAreaCountSchema])
async def list_patient_areas(
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(
            func.trim(Patient.area).label("area"),
            func.count(Patient.id).label("count"),
        )
        .where(Patient.area.is_not(None), func.length(func.trim(Patient.area)) > 0)
    )
    if user.role == "orthopaedics":
        dept = user.department or user.role
        stmt = stmt.where(Patient.departments.contains([dept]))
    stmt = stmt.group_by(func.trim(Patient.area)).order_by(func.count(Patient.id).desc(), func.lower(func.trim(Patient.area)).asc())
    rows = (await db.execute(stmt)).all()
    return [PatientAreaCountSchema(area=row.area, count=int(row.count)) for row in rows]


@router.get("", response_model=PaginatedResponse[PatientSchema])
async def list_patients(
    query: str | None = Query(default=None),
    area: str | None = Query(default=None),
    department: DepartmentLiteral | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Patient)
    count_stmt = select(func.count(Patient.id))

    effective_dept = department
    if user.role == "orthopaedics":
        effective_dept = user.department or user.role  # type: ignore[assignment]

    if effective_dept:
        stmt = stmt.where(Patient.departments.contains([effective_dept]))
        count_stmt = count_stmt.where(Patient.departments.contains([effective_dept]))

    if query and query.strip():
        q = f"%{query.strip().lower()}%"
        cond = or_(
            func.lower(Patient.id).like(q),
            func.lower(Patient.full_name).like(q),
            func.lower(Patient.phone).like(q),
            func.lower(func.coalesce(Patient.email, "")).like(q),
            func.lower(func.coalesce(Patient.area, "")).like(q),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    if area and area.strip():
        area_norm = " ".join(area.split()).lower()
        area_cond = func.lower(func.trim(func.coalesce(Patient.area, ""))) == area_norm
        stmt = stmt.where(area_cond)
        count_stmt = count_stmt.where(area_cond)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(Patient.registered_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()

    return PaginatedResponse(
        items=[_serialize_patient(p) for p in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("", response_model=PatientSchema, status_code=status.HTTP_201_CREATED)
async def create_patient(
    request: Request,
    payload: PatientCreateRequest,
    force: bool = Query(default=False),
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    if not force:
        dup = await db.scalar(
            select(Patient).where(
                Patient.phone == payload.phone,
                or_(
                    func.lower(Patient.full_name) == payload.full_name.strip().lower(),
                    Patient.date_of_birth == payload.date_of_birth,
                ),
            )
        )
        if dup is not None:
            raise AppError(
                "A patient with this phone number and matching name or date of birth already exists.",
                status.HTTP_409_CONFLICT,
                "POSSIBLE_DUPLICATE",
                {"existingPatient": {"id": dup.id, "fullName": dup.full_name, "phone": dup.phone, "area": dup.area}},
            )

    uhid = await next_uhid(db)
    patient = Patient(
        id=uhid,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        phone=payload.phone,
        email=payload.email,
        address=payload.address.strip(),
        area=payload.area,
        emergency_contact=payload.emergency_contact,
        departments=[payload.department],
    )
    db.add(patient)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_PATIENT",
        entity_type="patient",
        entity_id=patient.id,
        patient_id=patient.id,
        request=request,
        after_data={"fullName": patient.full_name, "phone": patient.phone, "area": patient.area, "departments": patient.departments},
    )
    await db.commit()
    await db.refresh(patient)
    await ws_manager.broadcast("patient.created", {"id": patient.id})
    return _serialize_patient(patient)


@router.patch("/{patient_id}", response_model=PatientSchema)
async def update_patient(
    patient_id: str,
    request: Request,
    payload: PatientUpdateRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError("Patient not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = {
        "fullName": patient.full_name,
        "phone": patient.phone,
        "address": patient.address,
        "area": patient.area,
        "departments": patient.departments,
    }

    if payload.full_name is not None:
        patient.full_name = payload.full_name.strip()
    if payload.date_of_birth is not None:
        patient.date_of_birth = payload.date_of_birth
    if payload.gender is not None:
        patient.gender = payload.gender
    if payload.phone is not None:
        patient.phone = payload.phone
    if payload.email is not None:
        patient.email = payload.email.strip() or None
    if payload.address is not None:
        patient.address = payload.address.strip()
    if payload.area is not None:
        patient.area = payload.area
    if payload.emergency_contact is not None:
        patient.emergency_contact = payload.emergency_contact
    if payload.departments is not None:
        patient.departments = list(dict.fromkeys(payload.departments))

    after = {
        "fullName": patient.full_name,
        "phone": patient.phone,
        "address": patient.address,
        "area": patient.area,
        "departments": patient.departments,
    }
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_PATIENT",
        entity_type="patient",
        entity_id=patient.id,
        patient_id=patient.id,
        request=request,
        before_data=before,
        after_data=after,
    )
    await db.commit()
    await db.refresh(patient)
    await ws_manager.broadcast("patient.created", {"id": patient.id})
    return _serialize_patient(patient)
