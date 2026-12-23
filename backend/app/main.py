import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.api.v1.admin import router as admin_router
from app.api.v1.appointments import router as appointments_router
from app.api.v1.audit_logs import router as audit_logs_router
from app.api.v1.auth import router as auth_router
from app.api.v1.catalog import router as catalog_router
from app.api.v1.doctors import router as doctors_router
from app.api.v1.documents import router as documents_router
from app.api.v1.enquiries import router as enquiries_router
from app.api.v1.exam_catalog import router as exam_catalog_router
from app.api.v1.follow_ups import router as follow_ups_router
from app.api.v1.health import router as health_router
from app.api.v1.invoices import router as invoices_router
from app.api.v1.medicines import router as medicines_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.past_history import router as past_history_router
from app.api.v1.patients import router as patients_router
from app.api.v1.queue import router as queue_router
from app.api.v1.reports import router as reports_router
from app.api.v1.settings import bmi_router as bmi_settings_router
from app.api.v1.settings import router as settings_router
from app.api.v1.settings import upload_limits_router
from app.api.v1.templates import router as templates_router
from app.api.v1.visits import router as visits_router
from app.api.v1.ws import router as ws_router
from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import error_response, register_exception_handlers
from app.core.limiter import limiter
from app.core.logging import request_id_ctx, setup_logging
from app.services.auto_seed import ensure_seeded_on_startup
from app.services.storage import StorageError

settings = get_settings()
setup_logging()
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    active_settings = get_settings()
    if active_settings.is_production and active_settings.STORAGE_BACKEND == "local":
        if not active_settings.ALLOW_LOCAL_STORAGE_IN_PRODUCTION:
            raise RuntimeError(
                "STORAGE_BACKEND=local is not allowed in production. "
                "Set STORAGE_BACKEND=s3 (recommended) or cloudinary, or set "
                "ALLOW_LOCAL_STORAGE_IN_PRODUCTION=true when using a persistent disk."
            )
        logger.warning(
            "ALLOW_LOCAL_STORAGE_IN_PRODUCTION=true: using local disk storage in production "
            "(ensure a persistent volume is mounted at UPLOAD_DIR)."
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await ensure_seeded_on_startup(active_settings)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title=active_settings.APP_NAME,
        version="0.1.0",
        docs_url=None if active_settings.is_production else "/docs",
        redoc_url=None if active_settings.is_production else "/redoc",
        openapi_url=None if active_settings.is_production else "/openapi.json",
        lifespan=lifespan,
    )

    app.state.limiter = limiter

    @app.exception_handler(StorageError)
    async def storage_error_handler(_request: Request, exc: StorageError):
        return error_response(503, "STORAGE_UNAVAILABLE", str(exc) or "Document storage service unavailable.")

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_request: Request, exc: RateLimitExceeded):
        return error_response(429, "RATE_LIMITED", "Too many requests. Please try again later.", {"limit": str(exc.detail)})

    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "Content-Length", "Content-Range", "Accept-Ranges"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()

        cur_settings = get_settings()
        is_doc_upload = request.method == "POST" and request.url.path.endswith("/documents")
        max_bytes = (
            (cur_settings.effective_max_upload_bytes + 2 * 1024 * 1024)
            if is_doc_upload
            else min(cur_settings.MAX_REQUEST_BODY_BYTES, 5 * 1024 * 1024)
        )

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    request_id_ctx.reset(token)
                    return error_response(413, "PAYLOAD_TOO_LARGE", "Request body exceeds maximum allowed size.")
            except ValueError:
                pass

        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)

        duration_ms = (time.perf_counter() - started) * 1000.0
        logger.info(
            "%s %s -> %d (%.1fms) [req=%s]",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            req_id,
        )

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self)"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    app.include_router(health_router)
    app.include_router(health_router, prefix=settings.API_V1_PREFIX)
    app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_router, prefix=settings.API_V1_PREFIX)
    app.include_router(doctors_router, prefix=settings.API_V1_PREFIX)
    app.include_router(settings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(bmi_settings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(upload_limits_router, prefix=settings.API_V1_PREFIX)
    app.include_router(patients_router, prefix=settings.API_V1_PREFIX)
    app.include_router(past_history_router, prefix=settings.API_V1_PREFIX)
    app.include_router(queue_router, prefix=settings.API_V1_PREFIX)
    app.include_router(appointments_router, prefix=settings.API_V1_PREFIX)
    app.include_router(visits_router, prefix=settings.API_V1_PREFIX)
    app.include_router(invoices_router, prefix=settings.API_V1_PREFIX)
    app.include_router(documents_router, prefix=settings.API_V1_PREFIX)
    app.include_router(follow_ups_router, prefix=settings.API_V1_PREFIX)
    app.include_router(catalog_router, prefix=settings.API_V1_PREFIX)
    app.include_router(medicines_router, prefix=settings.API_V1_PREFIX)
    app.include_router(exam_catalog_router, prefix=settings.API_V1_PREFIX)
    app.include_router(templates_router, prefix=settings.API_V1_PREFIX)
    app.include_router(reports_router, prefix=settings.API_V1_PREFIX)
    app.include_router(ws_router, prefix=settings.API_V1_PREFIX)
    app.include_router(enquiries_router, prefix=settings.API_V1_PREFIX)
    app.include_router(notifications_router, prefix=settings.API_V1_PREFIX)
    app.include_router(audit_logs_router, prefix=settings.API_V1_PREFIX)

    return app


app = create_app()
