from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.extras import MedicineCatalogItem
from app.schemas.common import CamelModel, PaginatedResponse
from app.services.audit import log_audit
from app.services.counters import next_medicine_id

router = APIRouter(prefix="/catalog/medicines", tags=["medicines"])

MedicineFormLiteral = Literal["Tablet", "Capsule", "Syrup", "Injection", "Ointment/Gel", "Drops", "Other"]


class MedicineCatalogCreate(CamelModel):
    name: str = Field(..., min_length=1, max_length=200)
    strength: str = Field(default="", max_length=100)
    form: MedicineFormLiteral = "Tablet"
    default_dosage: str = Field(default="", max_length=100)
    default_route: str = Field(default="Oral", max_length=64)
    default_frequency: str = Field(default="", max_length=100)
    default_duration: str = Field(default="", max_length=100)
    default_instructions: str = Field(default="", max_length=500)
    is_active: bool = True


class MedicineCatalogSchema(CamelModel):
    id: str
    name: str
    strength: str
    form: MedicineFormLiteral
    default_dosage: str
    default_route: str
    default_frequency: str
    default_duration: str
    default_instructions: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


def _serialize(item: MedicineCatalogItem) -> MedicineCatalogSchema:
    return MedicineCatalogSchema(
        id=item.id,
        name=item.name,
        strength=item.strength,
        form=item.form,  # type: ignore[arg-type]
        default_dosage=item.default_dosage,
        default_route=item.default_route,
        default_frequency=item.default_frequency,
        default_duration=item.default_duration,
        default_instructions=item.default_instructions,
        is_active=item.is_active,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("", response_model=PaginatedResponse[MedicineCatalogSchema])
async def list_medicines(
    query: str | None = Query(default=None),
    active_only: bool = Query(default=False, alias="activeOnly"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    _user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(MedicineCatalogItem).where(MedicineCatalogItem.deleted_at.is_(None))
    count_stmt = select(func.count(MedicineCatalogItem.id)).where(MedicineCatalogItem.deleted_at.is_(None))

    if active_only:
        stmt = stmt.where(MedicineCatalogItem.is_active.is_(True))
        count_stmt = count_stmt.where(MedicineCatalogItem.is_active.is_(True))

    if query and query.strip():
        q = f"%{query.strip().lower()}%"
        cond = or_(
            func.lower(MedicineCatalogItem.name).like(q),
            func.lower(MedicineCatalogItem.strength).like(q),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(MedicineCatalogItem.name.asc(), MedicineCatalogItem.strength.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return PaginatedResponse(items=[_serialize(r) for r in rows], page=page, page_size=page_size, total=total)


@router.post("", response_model=MedicineCatalogSchema, status_code=status.HTTP_201_CREATED)
async def create_medicine(
    request: Request,
    payload: MedicineCatalogCreate,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    clean_name = payload.name.strip()
    clean_strength = payload.strength.strip()

    existing = await db.scalar(
        select(MedicineCatalogItem).where(
            MedicineCatalogItem.deleted_at.is_(None),
            func.lower(MedicineCatalogItem.name) == clean_name.lower(),
            func.lower(MedicineCatalogItem.strength) == clean_strength.lower(),
        )
    )
    if existing is not None:
        raise AppError(
            "A medicine with this name and strength already exists.",
            status.HTTP_409_CONFLICT,
            "DUPLICATE_MEDICINE",
        )

    med_id = await next_medicine_id(db)
    item = MedicineCatalogItem(
        id=med_id,
        name=clean_name,
        strength=clean_strength,
        form=payload.form,
        default_dosage=payload.default_dosage.strip(),
        default_route=payload.default_route.strip() or "Oral",
        default_frequency=payload.default_frequency.strip(),
        default_duration=payload.default_duration.strip(),
        default_instructions=payload.default_instructions.strip(),
        is_active=payload.is_active,
        created_by=user.id,
    )
    db.add(item)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_MEDICINE",
        entity_type="medicine_catalog",
        entity_id=item.id,
        request=request,
        after_data={"name": item.name, "strength": item.strength, "form": item.form},
    )
    await db.commit()
    await db.refresh(item)
    await ws_manager.broadcast("medicine.updated", {"id": item.id, "action": "created"})
    return _serialize(item)


@router.put("/{medicine_id}", response_model=MedicineCatalogSchema)
async def update_medicine(
    medicine_id: str,
    request: Request,
    payload: MedicineCatalogCreate,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    item = await db.scalar(
        select(MedicineCatalogItem).where(
            MedicineCatalogItem.id == medicine_id,
            MedicineCatalogItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise AppError("Medicine not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    clean_name = payload.name.strip()
    clean_strength = payload.strength.strip()
    dup = await db.scalar(
        select(MedicineCatalogItem).where(
            MedicineCatalogItem.id != medicine_id,
            MedicineCatalogItem.deleted_at.is_(None),
            func.lower(MedicineCatalogItem.name) == clean_name.lower(),
            func.lower(MedicineCatalogItem.strength) == clean_strength.lower(),
        )
    )
    if dup is not None:
        raise AppError(
            "Another medicine with this name and strength already exists.",
            status.HTTP_409_CONFLICT,
            "DUPLICATE_MEDICINE",
        )

    before = {"name": item.name, "strength": item.strength, "form": item.form, "isActive": item.is_active}
    item.name = clean_name
    item.strength = clean_strength
    item.form = payload.form
    item.default_dosage = payload.default_dosage.strip()
    item.default_route = payload.default_route.strip() or "Oral"
    item.default_frequency = payload.default_frequency.strip()
    item.default_duration = payload.default_duration.strip()
    item.default_instructions = payload.default_instructions.strip()
    item.is_active = payload.is_active

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_MEDICINE",
        entity_type="medicine_catalog",
        entity_id=item.id,
        request=request,
        before_data=before,
        after_data={"name": item.name, "strength": item.strength, "form": item.form, "isActive": item.is_active},
    )
    await db.commit()
    await db.refresh(item)
    await ws_manager.broadcast("medicine.updated", {"id": item.id, "action": "updated"})
    return _serialize(item)


@router.delete("/{medicine_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_medicine(
    medicine_id: str,
    request: Request,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    item = await db.scalar(
        select(MedicineCatalogItem).where(
            MedicineCatalogItem.id == medicine_id,
            MedicineCatalogItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise AppError("Medicine not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = {"name": item.name, "strength": item.strength, "form": item.form}
    item.deleted_at = datetime.now(UTC)

    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_MEDICINE",
        entity_type="medicine_catalog",
        entity_id=item.id,
        request=request,
        before_data=before,
    )
    await db.commit()
    await ws_manager.broadcast("medicine.updated", {"id": item.id, "action": "deleted"})
    return None
