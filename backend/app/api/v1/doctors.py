from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.models.auth import User
from app.schemas.clinic import DoctorRecordSchema

router = APIRouter(prefix="/doctors", tags=["doctors"])


@router.get("", response_model=list[DoctorRecordSchema])
async def list_doctors(
    _user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.scalars(
            select(User)
            .where(User.is_active.is_(True), User.role == "orthopaedics")
            .order_by(User.display_name.asc())
        )
    ).all()
    return [
        DoctorRecordSchema(
            id=u.id,
            display_name=u.display_name,
            department=u.department or u.role,  # type: ignore[arg-type]
            email=u.email,
        )
        for u in rows
    ]
