import os
from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_async_database_url(url: str) -> str:
    """Convert postgres:// or postgresql:// URLs (e.g. Render managed Postgres) to asyncpg format."""
    raw = (url or "").strip()
    if not raw:
        return raw
    if raw.startswith("postgres://"):
        raw = "postgresql+asyncpg://" + raw[len("postgres://"):]
    elif raw.startswith("postgresql://"):
        raw = "postgresql+asyncpg://" + raw[len("postgresql://"):]

    parts = urlsplit(raw)
    if parts.query:
        params = parse_qsl(parts.query, keep_blank_values=True)
        normalized_params: list[tuple[str, str]] = []
        has_ssl = any(k.lower() == "ssl" for k, _ in params)
        for k, v in params:
            if k.lower() == "sslmode":
                if not has_ssl:
                    ssl_val = "disable" if v.lower() == "disable" else "require"
                    normalized_params.append(("ssl", ssl_val))
                    has_ssl = True
            else:
                normalized_params.append((k, v))
        raw = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(normalized_params), parts.fragment))
    return raw


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    ENVIRONMENT: str | None = None
    APP_NAME: str = "OrthoNova Clinic API"
    API_V1_PREFIX: str = "/api/v1"
    PORT: int = 8000

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/orthonova"
    TEST_DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/orthonova_test"

    JWT_SECRET: str = "dev-secret-change-in-production-at-least-32-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    CORS_ORIGINS: str | list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    APPOINTMENT_SLOT_MINUTES: int = 15
    MAX_UPLOAD_BYTES: int | None = None
    MAX_REQUEST_BODY_BYTES: int = 30 * 1024 * 1024
    UPLOAD_DIR: str = "./storage/documents"

    STORAGE_BACKEND: Literal["local", "s3", "cloudinary"] = "local"
    ALLOW_LOCAL_STORAGE_IN_PRODUCTION: bool = False

    S3_BUCKET: str | None = None
    S3_ENDPOINT_URL: str | None = None
    S3_REGION: str = "auto"
    S3_ACCESS_KEY_ID: str | None = None
    S3_SECRET_ACCESS_KEY: str | None = None
    S3_PREFIX: str = ""
    S3_FORCE_PATH_STYLE: bool = False
    S3_SERVER_SIDE_ENCRYPTION: str | None = None

    CLOUDINARY_CLOUD_NAME: str | None = None
    CLOUDINARY_API_KEY: str | None = None
    CLOUDINARY_API_SECRET: str | None = None
    CLOUDINARY_URL: str | None = None
    CLOUDINARY_FOLDER: str = "orthonova"

    AUTO_MIGRATE: bool = True
    AUTO_SEED: bool = False
    AUTO_SEED_ON_STARTUP: bool = True
    AUTO_SEED_MODE: Literal["production", "demo"] = "production"
    LOCAL_DEV: bool = False
    RELOAD: bool = False

    SEED_ADMIN_EMAIL: str | None = None
    SEED_ADMIN_PASSWORD: str | None = None
    SEED_ADMIN_NAME: str = "Clinic Administrator"

    @field_validator("MAX_UPLOAD_BYTES", mode="before")
    @classmethod
    def parse_optional_int(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v

    @field_validator("DATABASE_URL", "TEST_DATABASE_URL", mode="before")
    @classmethod
    def normalize_db_urls(cls, v: str) -> str:
        return normalize_async_database_url(v)

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @property
    def active_env(self) -> str:
        raw = (self.ENVIRONMENT or "").strip().lower()
        if raw:
            return raw
        if os.getenv("RENDER", "").strip():
            return "production"
        return (self.APP_ENV or "development").strip().lower()

    @property
    def is_production(self) -> bool:
        return self.active_env in {"production", "prod"}

    @property
    def effective_max_upload_bytes(self) -> int:
        if self.MAX_UPLOAD_BYTES is not None and self.MAX_UPLOAD_BYTES > 0:
            return int(self.MAX_UPLOAD_BYTES)
        if self.STORAGE_BACKEND == "cloudinary":
            return 10 * 1024 * 1024
        return 25 * 1024 * 1024

    @property
    def ist_tz(self) -> ZoneInfo:
        return ZoneInfo("Asia/Kolkata")


@lru_cache
def get_settings() -> Settings:
    return Settings()
