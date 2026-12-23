from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.models.auth import User
from app.models.extras import BodyRegionTemplate
from app.schemas.common import CamelModel
from app.services.audit import log_audit

router = APIRouter(prefix="/templates/body-regions", tags=["templates"])


class BodyRegionMedicationSchema(CamelModel):
    id: str
    medicine_name: str
    strength: str = ""
    dosage: str = ""
    route: str = ""
    frequency: str = ""
    duration: str = ""
    instructions: str = ""


class BodyRegionDefinitionSchema(CamelModel):
    region: str = Field(..., min_length=1, max_length=80)
    fields: list[str] = Field(default_factory=list)
    medications: list[BodyRegionMedicationSchema] = Field(default_factory=list)


@router.get("", response_model=list[BodyRegionDefinitionSchema])
async def get_body_region_templates(
    _user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.scalars(select(BodyRegionTemplate).order_by(BodyRegionTemplate.sort_order.asc()))
    ).all()
    return [
        BodyRegionDefinitionSchema(
            region=r.region,
            fields=r.fields,
            medications=[BodyRegionMedicationSchema.model_validate(m) for m in r.medications],
        )
        for r in rows
    ]


@router.put("", response_model=list[BodyRegionDefinitionSchema])
async def put_body_region_templates(
    request: Request,
    payload: list[BodyRegionDefinitionSchema],
    user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(BodyRegionTemplate))
    for idx, item in enumerate(payload):
        db.add(
            BodyRegionTemplate(
                region=item.region.strip(),
                fields=item.fields,
                medications=[m.model_dump(by_alias=True) for m in item.medications],
                sort_order=idx,
            )
        )

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_BODY_REGION_TEMPLATES",
        entity_type="body_region_templates",
        entity_id="all",
        request=request,
        after_data={"count": len(payload)},
    )
    await db.commit()
    return payload
