import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Body, Depends, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.limiter import limiter
from app.core.security import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    set_refresh_cookie,
    verify_password,
)
from app.models.auth import RefreshToken, User
from app.schemas.auth import (
    AuthUserSchema,
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    RefreshRequest,
)
from app.services.audit import log_audit

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()

# In-memory IP+account failure counter for lockout alongside DB user failed_login_attempts
_LOCKOUT_THRESHOLD = 5
_LOCKOUT_MINUTES = 15


def _user_to_schema(user: User) -> AuthUserSchema:
    return AuthUserSchema(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,  # type: ignore[arg-type]
        department=user.department,  # type: ignore[arg-type]
        must_change_password=user.must_change_password,
    )


async def _issue_tokens(db: AsyncSession, user: User, response: Response) -> tuple[str, str]:
    access_token = create_access_token(user.id, user.role, user.department)
    raw_refresh = generate_refresh_token()
    expires_at = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    db.add(
        RefreshToken(
            id=f"RT-{uuid.uuid4().hex}",
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=expires_at,
        )
    )
    set_refresh_cookie(response, raw_refresh)
    return access_token, raw_refresh


@router.post("/login", response_model=LoginResponse)
@limiter.limit("20/minute")
async def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    identifier = payload.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == identifier))
    now = datetime.now(UTC)

    if user is not None and user.locked_until is not None and user.locked_until > now:
        await log_audit(
            db,
            user_id=user.id,
            action="LOGIN_LOCKED",
            entity_type="auth",
            entity_id=user.id,
            request=request,
        )
        await db.commit()
        raise AppError(
            "Account temporarily locked due to repeated failed login attempts. Try again later.",
            status.HTTP_429_TOO_MANY_REQUESTS,
            "ACCOUNT_LOCKED",
        )

    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        if user is not None:
            attempts = user.failed_login_attempts + 1
            user.failed_login_attempts = attempts
            if attempts >= _LOCKOUT_THRESHOLD:
                user.locked_until = now + timedelta(minutes=_LOCKOUT_MINUTES)
            await log_audit(
                db,
                user_id=user.id,
                action="LOGIN_FAILED",
                entity_type="auth",
                entity_id=user.id,
                request=request,
                after_data={"attempts": attempts},
            )
        else:
            await log_audit(
                db,
                user_id=None,
                action="LOGIN_FAILED",
                entity_type="auth",
                entity_id=identifier,
                request=request,
            )
        await db.commit()
        raise AppError("Invalid email or password.", status.HTTP_401_UNAUTHORIZED, "INVALID_CREDENTIALS")

    user.failed_login_attempts = 0
    user.locked_until = None
    access_token, raw_refresh = await _issue_tokens(db, user, response)
    await log_audit(
        db,
        user_id=user.id,
        action="LOGIN_SUCCESS",
        entity_type="auth",
        entity_id=user.id,
        request=request,
    )
    await db.commit()

    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        refresh_token=raw_refresh,
        user=_user_to_schema(user),
    )


@router.post("/refresh", response_model=LoginResponse)
async def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
):
    raw_token = (payload.refresh_token if payload else None) or request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_token:
        raise AppError("Refresh token missing.", status.HTTP_401_UNAUTHORIZED, "TOKEN_MISSING")

    token_row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    now = datetime.now(UTC)

    if token_row is None:
        raise AppError("Invalid refresh token.", status.HTTP_401_UNAUTHORIZED, "TOKEN_INVALID")

    if token_row.revoked_at is not None:
        # Reuse detected: revoke all active tokens for this user
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == token_row.user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        clear_refresh_cookie(response)
        raise AppError("Refresh token has been revoked.", status.HTTP_401_UNAUTHORIZED, "TOKEN_REVOKED")

    if token_row.expires_at <= now:
        token_row.revoked_at = now
        await db.commit()
        clear_refresh_cookie(response)
        raise AppError("Refresh token expired.", status.HTTP_401_UNAUTHORIZED, "TOKEN_EXPIRED")

    user = await db.scalar(select(User).where(User.id == token_row.user_id))
    if user is None or not user.is_active:
        raise AppError("User account is inactive.", status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED")

    new_access, new_refresh = await _issue_tokens(db, user, response)
    token_row.revoked_at = now
    await db.commit()

    return LoginResponse(
        access_token=new_access,
        token_type="bearer",
        refresh_token=new_refresh,
        user=_user_to_schema(user),
    )


@router.get("/me", response_model=AuthUserSchema)
async def me(current_user: User = Depends(get_current_user)):
    return _user_to_schema(current_user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
):
    raw_token = (payload.refresh_token if payload else None) or request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_token:
        token_row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
        if token_row is not None and token_row.revoked_at is None:
            token_row.revoked_at = datetime.now(UTC)
            await log_audit(
                db,
                user_id=token_row.user_id,
                action="LOGOUT",
                entity_type="auth",
                entity_id=token_row.user_id,
                request=request,
            )
            await db.commit()
    clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/change-password", response_model=LoginResponse)
async def change_password(
    request: Request,
    response: Response,
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.old_password, current_user.password_hash):
        raise AppError("Current password is incorrect.", status.HTTP_400_BAD_REQUEST, "INVALID_PASSWORD")

    now = datetime.now(UTC)
    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False

    # Revoke all existing refresh tokens for this user
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    access_token, raw_refresh = await _issue_tokens(db, current_user, response)
    await log_audit(
        db,
        user_id=current_user.id,
        action="PASSWORD_CHANGED",
        entity_type="user",
        entity_id=current_user.id,
        request=request,
    )
    await db.commit()
    await db.refresh(current_user)

    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        refresh_token=raw_refresh,
        user=_user_to_schema(current_user),
    )
