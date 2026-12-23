import asyncio
import json
from datetime import UTC, datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from jwt import InvalidTokenError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.core.security import REFRESH_COOKIE_NAME, decode_access_token, hash_token
from app.core.ws_manager import ws_manager
from app.models.auth import RefreshToken, User

router = APIRouter(tags=["websocket"])


async def _verify_access_token(token: str) -> bool:
    try:
        payload = decode_access_token(token)
        return payload.get("type") == "access" and bool(payload.get("sub"))
    except InvalidTokenError:
        return False


async def _verify_refresh_cookie(raw_cookie: str) -> bool:
    async with AsyncSessionLocal() as db:
        row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_cookie)))
        if row is None or row.revoked_at is not None or row.expires_at <= datetime.now(UTC):
            return False
        user = await db.scalar(select(User).where(User.id == row.user_id, User.is_active.is_(True)))
        return user is not None


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    settings = get_settings()
    origin = websocket.headers.get("origin")
    if settings.is_production and origin:
        allowed = {o.rstrip("/") for o in settings.CORS_ORIGINS if isinstance(o, str)}
        if origin.rstrip("/") not in allowed:
            await websocket.close(code=4403)
            return

    await websocket.accept()

    authenticated = False
    token_param = websocket.query_params.get("token")
    if token_param:
        authenticated = await _verify_access_token(token_param)
        if not authenticated:
            await websocket.close(code=4401)
            return

    if not authenticated:
        cookie_token = websocket.cookies.get(REFRESH_COOKIE_NAME)
        if cookie_token:
            authenticated = await _verify_refresh_cookie(cookie_token)

    if not authenticated:
        # Allow first-message auth {"type": "auth", "token": "..."}
        try:
            first_msg = await asyncio.wait_for(websocket.receive_text(), timeout=3.0)
            parsed = json.loads(first_msg)
            if isinstance(parsed, dict) and parsed.get("type") == "auth" and parsed.get("token"):
                authenticated = await _verify_access_token(str(parsed["token"]))
        except Exception:
            authenticated = False

    if not authenticated:
        await websocket.close(code=4401)
        return

    await ws_manager.connect(websocket)
    try:
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)
