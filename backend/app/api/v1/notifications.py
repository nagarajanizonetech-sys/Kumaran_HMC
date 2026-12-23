import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.models.auth import NotificationState, User
from app.schemas.common import CamelModel

router = APIRouter(prefix="/notifications", tags=["notifications"])

_KEY_RE = re.compile(r"^[a-z0-9_]+:[A-Za-z0-9._-]+:[a-z0-9_]+$")
_MAX_KEYS = 500
_RETENTION_DAYS = 60


class NotificationKeysRequest(CamelModel):
    keys: list[str] = Field(..., min_length=1, max_length=_MAX_KEYS)

    @field_validator("keys")
    @classmethod
    def validate_keys(cls, v: list[str]) -> list[str]:
        if len(v) > _MAX_KEYS:
            raise ValueError(f"At most {_MAX_KEYS} keys allowed per request.")
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in v:
            key = raw.strip()
            if not key or len(key) > 160 or not _KEY_RE.fullmatch(key):
                raise ValueError(f"Invalid notification key format: '{raw}'.")
            if key not in seen:
                seen.add(key)
                cleaned.append(key)
        return cleaned


class NotificationStateResponse(CamelModel):
    read_keys: list[str]
    dismissed_keys: list[str]


async def _cleanup_old_states(db: AsyncSession, user_id: str) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=_RETENTION_DAYS)
    await db.execute(
        delete(NotificationState).where(
            NotificationState.user_id == user_id,
            NotificationState.updated_at < cutoff,
        )
    )


async def _get_user_state(db: AsyncSession, user_id: str) -> NotificationStateResponse:
    rows = (
        await db.scalars(
            select(NotificationState).where(NotificationState.user_id == user_id)
        )
    ).all()
    read_keys = [r.notification_key for r in rows if r.read_at is not None]
    dismissed_keys = [r.notification_key for r in rows if r.dismissed_at is not None]
    return NotificationStateResponse(read_keys=read_keys, dismissed_keys=dismissed_keys)


@router.get("/state", response_model=NotificationStateResponse)
async def get_notification_state(
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    await _cleanup_old_states(db, user.id)
    await db.commit()
    return await _get_user_state(db, user.id)


@router.post("/read", response_model=NotificationStateResponse)
async def mark_notifications_read(
    payload: NotificationKeysRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(UTC)
    for key in payload.keys:
        stmt = (
            insert(NotificationState)
            .values(user_id=user.id, notification_key=key, read_at=now, updated_at=now)
            .on_conflict_do_update(
                constraint="uq_notification_states_user_key",
                set_={"read_at": func.coalesce(NotificationState.read_at, now), "updated_at": now},
            )
        )
        await db.execute(stmt)
    await db.commit()
    return await _get_user_state(db, user.id)


@router.post("/dismiss", response_model=NotificationStateResponse)
async def dismiss_notifications(
    payload: NotificationKeysRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(UTC)
    for key in payload.keys:
        stmt = (
            insert(NotificationState)
            .values(
                user_id=user.id,
                notification_key=key,
                read_at=now,
                dismissed_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_notification_states_user_key",
                set_={
                    "read_at": func.coalesce(NotificationState.read_at, now),
                    "dismissed_at": now,
                    "updated_at": now,
                },
            )
        )
        await db.execute(stmt)
    await db.commit()
    return await _get_user_state(db, user.id)


@router.post("/clear-all", response_model=NotificationStateResponse)
async def clear_all_notifications(
    payload: NotificationKeysRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    return await dismiss_notifications(payload=payload, user=user, db=db)
