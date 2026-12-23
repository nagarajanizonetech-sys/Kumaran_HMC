from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.limiter import limiter
from app.models.auth import User
from app.models.extras import Enquiry
from app.schemas.common import CamelModel, PaginatedResponse
from app.services.audit import log_audit
from app.services.counters import next_counter

router = APIRouter(tags=["enquiries"])

EnquiryStatusLiteral = Literal["New", "Contacted", "Scheduled", "Closed"]


class PublicEnquiryCreate(CamelModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=7, max_length=24)
    concern: str | None = Field(default=None, max_length=160)
    message: str | None = Field(default=None, max_length=1000)
    website: str | None = Field(default=None, max_length=120)  # honeypot


class EnquirySchema(CamelModel):
    id: str
    name: str
    phone: str
    concern: str | None = None
    message: str | None = None
    status: EnquiryStatusLiteral
    created_at: datetime


class EnquiryUpdateRequest(CamelModel):
    status: EnquiryStatusLiteral


@router.post("/public/enquiries", response_model=EnquirySchema, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def create_public_enquiry(
    request: Request,
    payload: PublicEnquiryCreate,
    db: AsyncSession = Depends(get_db),
):
    # Honeypot triggered -> return synthetic 201 without persisting spam
    if payload.website and payload.website.strip():
        return EnquirySchema(
            id="ENQ-0000",
            name=payload.name.strip(),
            phone=payload.phone.strip(),
            concern=payload.concern,
            message=payload.message,
            status="New",
            created_at=datetime.now().astimezone(),
        )

    enq_num = await next_counter(db, "enquiry", start_at=100)
    enq = Enquiry(
        id=f"ENQ-{enq_num}",
        name=payload.name.strip(),
        phone=payload.phone.strip(),
        concern=payload.concern.strip() if payload.concern else None,
        message=payload.message.strip() if payload.message else None,
        status="New",
    )
    db.add(enq)
    await db.commit()
    await db.refresh(enq)
    return EnquirySchema.model_validate(enq)


@router.get("/enquiries", response_model=PaginatedResponse[EnquirySchema])
async def list_enquiries(
    status_filter: EnquiryStatusLiteral | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    _user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Enquiry)
    count_stmt = select(func.count(Enquiry.id))
    if status_filter:
        stmt = stmt.where(Enquiry.status == status_filter)
        count_stmt = count_stmt.where(Enquiry.status == status_filter)

    total = await db.scalar(count_stmt) or 0
    rows = (
        await db.scalars(
            stmt.order_by(Enquiry.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()
    return PaginatedResponse(
        items=[EnquirySchema.model_validate(r) for r in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.patch("/enquiries/{enquiry_id}", response_model=EnquirySchema)
async def update_enquiry(
    enquiry_id: str,
    request: Request,
    payload: EnquiryUpdateRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    enq = await db.scalar(select(Enquiry).where(Enquiry.id == enquiry_id))
    if enq is None:
        raise AppError("Enquiry not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = {"status": enq.status}
    enq.status = payload.status
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_ENQUIRY",
        entity_type="enquiry",
        entity_id=enq.id,
        request=request,
        before_data=before,
        after_data={"status": enq.status},
    )
    await db.commit()
    await db.refresh(enq)
    return EnquirySchema.model_validate(enq)
