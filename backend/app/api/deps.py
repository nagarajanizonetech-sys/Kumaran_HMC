from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.models.auth import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise AppError("Authentication required.", status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED")

    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise AppError("Invalid or expired access token.", status.HTTP_401_UNAUTHORIZED, "TOKEN_INVALID")

    if payload.get("type") != "access" or not payload.get("sub"):
        raise AppError("Invalid access token.", status.HTTP_401_UNAUTHORIZED, "TOKEN_INVALID")

    user = await db.scalar(select(User).where(User.id == payload["sub"]))
    if user is None or not user.is_active:
        raise AppError("User account is inactive or not found.", status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED")

    return user


def require_roles(*allowed_roles: str):
    async def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise AppError(
                "You do not have permission to perform this action.",
                status.HTTP_403_FORBIDDEN,
                "FORBIDDEN",
            )
        return current_user

    return dependency
