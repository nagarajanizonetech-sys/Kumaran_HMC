import asyncio

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.services.storage import get_storage_backend

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/health/ready")
async def health_ready(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"code": "DB_UNAVAILABLE", "message": "Database is not ready.", "details": None},
        )

    settings = get_settings()
    payload: dict[str, object] = {"status": "ready", "database": "connected"}
    if settings.STORAGE_BACKEND != "local":
        try:
            storage = get_storage_backend()
            payload["storage"] = await asyncio.wait_for(storage.check_health(), timeout=2.0)
        except TimeoutError:
            payload["storage"] = {"backend": settings.STORAGE_BACKEND, "status": "timeout"}
        except Exception:
            payload["storage"] = {"backend": settings.STORAGE_BACKEND, "status": "degraded"}
    else:
        payload["storage"] = {"backend": "local", "status": "ok"}

    return payload
