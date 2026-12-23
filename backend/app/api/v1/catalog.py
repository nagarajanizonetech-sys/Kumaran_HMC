from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.models.auth import User
from app.models.extras import ChargeCatalogItem
from app.schemas.common import CamelModel
from app.services.audit import log_audit
from app.services.counters import next_charge_id

router = APIRouter(prefix="/catalog/charges", tags=["catalog"])

CategoryLiteral = Literal["Injection", "Consumable", "Procedure", "Service", "Other"]
CatalogDeptLiteral = Literal["orthopaedics", "all"]


class CatalogChargeCreate(CamelModel):
    name: str = Field(..., min_length=1, max_length=200)
    category: CategoryLiteral
    price: Decimal = Field(..., gt=0)
    unit: str | None = Field(default=None, max_length=64)
    department: CatalogDeptLiteral = "all"


class CatalogChargeSchema(CamelModel):
    id: str
    name: str
    category: CategoryLiteral
    price: float
    unit: str | None = None
    department: CatalogDeptLiteral


def _serialize(item: ChargeCatalogItem) -> CatalogChargeSchema:
    return CatalogChargeSchema(
        id=item.id,
        name=item.name,
        category=item.category,  # type: ignore[arg-type]
        price=float(item.price),
        unit=item.unit,
        department=item.department,  # type: ignore[arg-type]
    )


@router.get("", response_model=list[CatalogChargeSchema])
async def list_catalog_charges(
    _user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.scalars(select(ChargeCatalogItem).order_by(ChargeCatalogItem.id.asc()))).all()
    return [_serialize(r) for r in rows]


@router.post("", response_model=CatalogChargeSchema, status_code=status.HTTP_201_CREATED)
async def create_catalog_charge(
    request: Request,
    payload: CatalogChargeCreate,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    chg_id = await next_charge_id(db)
    item = ChargeCatalogItem(
        id=chg_id,
        name=payload.name.strip(),
        category=payload.category,
        price=payload.price,
        unit=payload.unit.strip() if payload.unit else None,
        department=payload.department,
    )
    db.add(item)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_CATALOG_CHARGE",
        entity_type="charge_catalog",
        entity_id=item.id,
        request=request,
        after_data={"name": item.name, "price": float(item.price)},
    )
    await db.commit()
    await db.refresh(item)
    return _serialize(item)


@router.put("/{charge_id}", response_model=CatalogChargeSchema)
async def update_catalog_charge(
    charge_id: str,
    request: Request,
    payload: CatalogChargeCreate,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    item = await db.scalar(select(ChargeCatalogItem).where(ChargeCatalogItem.id == charge_id))
    if item is None:
        raise AppError("Catalog charge not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    item.name = payload.name.strip()
    item.category = payload.category
    item.price = payload.price
    item.unit = payload.unit.strip() if payload.unit else None
    item.department = payload.department

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_CATALOG_CHARGE",
        entity_type="charge_catalog",
        entity_id=item.id,
        request=request,
        after_data={"name": item.name, "price": float(item.price)},
    )
    await db.commit()
    await db.refresh(item)
    return _serialize(item)


@router.delete("/{charge_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_catalog_charge(
    charge_id: str,
    request: Request,
    user: User = Depends(require_roles("orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    item = await db.scalar(select(ChargeCatalogItem).where(ChargeCatalogItem.id == charge_id))
    if item is None:
        raise AppError("Catalog charge not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    await db.delete(item)
    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_CATALOG_CHARGE",
        entity_type="charge_catalog",
        entity_id=charge_id,
        request=request,
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
