import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import hash_password
from app.models.auth import DepartmentModel, User
from app.schemas.auth import (
    AdminResetPasswordRequest,
    AdminUserCreate,
    AdminUserResponse,
    AdminUserUpdate,
)
from app.schemas.common import PaginatedResponse
from app.services.audit import log_audit

router = APIRouter(prefix="/admin/users", tags=["admin"])


async def _ensure_department(db: AsyncSession, dept_id: str | None) -> None:
    if dept_id is None:
        return
    dept = await db.scalar(select(DepartmentModel).where(DepartmentModel.id == dept_id))
    if dept is None:
        db.add(
            DepartmentModel(
                id=dept_id,
                name="Orthopaedics",
                is_active=(dept_id == "orthopaedics"),
            )
        )
        await db.flush()


@router.get("", response_model=PaginatedResponse[AdminUserResponse])
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    _admin: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    total = await db.scalar(select(func.count(User.id))) or 0
    rows = (
        await db.scalars(
            select(User).order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()
    return PaginatedResponse(
        items=[AdminUserResponse.model_validate(u) for u in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("", response_model=AdminUserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    request: Request,
    payload: AdminUserCreate,
    admin: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    email = payload.email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise AppError("A user with this email already exists.", status.HTTP_409_CONFLICT, "USER_EXISTS")

    dept = payload.department
    if payload.role == "orthopaedics" and dept is None:
        dept = payload.role  # type: ignore[assignment]

    await _ensure_department(db, dept)

    user = User(
        id=f"USR-{uuid.uuid4().hex[:12].upper()}",
        email=email,
        display_name=payload.display_name.strip(),
        role=payload.role,
        department=dept,
        password_hash=hash_password(payload.password),
        is_active=True,
        must_change_password=payload.must_change_password,
    )
    db.add(user)
    await log_audit(
        db,
        user_id=admin.id,
        action="ADMIN_CREATE_USER",
        entity_type="user",
        entity_id=user.id,
        request=request,
        after_data={"email": user.email, "role": user.role, "department": user.department},
    )
    await db.commit()
    await db.refresh(user)
    return AdminUserResponse.model_validate(user)


@router.patch("/{user_id}", response_model=AdminUserResponse)
async def update_user(
    user_id: str,
    request: Request,
    payload: AdminUserUpdate,
    admin: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise AppError("User not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = {
        "displayName": user.display_name,
        "role": user.role,
        "department": user.department,
        "isActive": user.is_active,
        "mustChangePassword": user.must_change_password,
    }

    if payload.display_name is not None:
        user.display_name = payload.display_name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.department is not None:
        await _ensure_department(db, payload.department)
        user.department = payload.department
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.must_change_password is not None:
        user.must_change_password = payload.must_change_password

    after = {
        "displayName": user.display_name,
        "role": user.role,
        "department": user.department,
        "isActive": user.is_active,
        "mustChangePassword": user.must_change_password,
    }
    await log_audit(
        db,
        user_id=admin.id,
        action="ADMIN_UPDATE_USER",
        entity_type="user",
        entity_id=user.id,
        request=request,
        before_data=before,
        after_data=after,
    )
    await db.commit()
    await db.refresh(user)
    return AdminUserResponse.model_validate(user)


@router.post("/{user_id}/reset-password", response_model=AdminUserResponse)
async def reset_user_password(
    user_id: str,
    request: Request,
    payload: AdminResetPasswordRequest,
    admin: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise AppError("User not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    user.password_hash = hash_password(payload.temporary_password)
    user.must_change_password = True
    user.failed_login_attempts = 0
    user.locked_until = None

    await log_audit(
        db,
        user_id=admin.id,
        action="ADMIN_RESET_PASSWORD",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    await db.commit()
    await db.refresh(user)
    return AdminUserResponse.model_validate(user)
