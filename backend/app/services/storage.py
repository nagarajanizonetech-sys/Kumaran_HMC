from __future__ import annotations

import hashlib
import hmac
import os
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlsplit

import httpx

from app.core.config import get_settings


class DocumentStorage(Protocol):
    async def save(self, data: bytes, ext: str) -> str: ...
    async def read(self, storage_key: str) -> bytes: ...
    async def delete(self, storage_key: str) -> None: ...
    async def delete_all(self) -> int: ...


class LocalDiskStorage:
    def __init__(self, base_dir: str) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    async def save(self, data: bytes, ext: str) -> str:
        safe_ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}" if ext else ""
        key = f"{uuid.uuid4().hex}{safe_ext}"
        target = (self.base_dir / key).resolve()
        if target.parent != self.base_dir:
            raise ValueError("Invalid storage path")
        target.write_bytes(data)
        return key

    async def read(self, storage_key: str) -> bytes:
        target = (self.base_dir / os.path.basename(storage_key)).resolve()
        if not target.exists():
            raise FileNotFoundError(storage_key)
        return target.read_bytes()

    async def delete(self, storage_key: str) -> None:
        target = (self.base_dir / os.path.basename(storage_key)).resolve()
        if target.exists():
            target.unlink()

    async def delete_all(self) -> int:
        deleted = 0
        if self.base_dir.exists() and self.base_dir.is_dir():
            for entry in self.base_dir.iterdir():
                if entry.is_file():
                    entry.unlink()
                    deleted += 1
        return deleted


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class S3DocumentStorage:
    """Private S3-compatible object storage (AWS S3, Cloudflare R2, MinIO) via AWS SigV4 + httpx."""

    def __init__(
        self,
        *,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "auto",
        endpoint_url: str | None = None,
        prefix: str = "documents",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not bucket or not access_key_id or not secret_access_key:
            raise ValueError("S3_BUCKET, S3_ACCESS_KEY_ID, and S3_SECRET_ACCESS_KEY are required for S3 storage.")
        self.bucket = bucket.strip()
        self.access_key_id = access_key_id.strip()
        self.secret_access_key = secret_access_key.strip()
        self.region = (region or "auto").strip()
        self.prefix = prefix.strip("/")
        raw_ep = (endpoint_url or "").strip().rstrip("/")
        if raw_ep:
            self.base_url = f"{raw_ep}/{self.bucket}"
        else:
            reg = "us-east-1" if self.region == "auto" else self.region
            self.base_url = f"https://{self.bucket}.s3.{reg}.amazonaws.com"
        self.transport = transport

    def _sign_headers(
        self,
        method: str,
        url: str,
        payload: bytes = b"",
    ) -> dict[str, str]:
        parsed = urlsplit(url)
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()

        canonical_uri = quote(parsed.path or "/", safe="/~")
        query_items = []
        if parsed.query:
            for part in parsed.query.split("&"):
                k, _, v = part.partition("=")
                query_items.append((quote(k, safe="~"), quote(v, safe="~")))
            query_items.sort()
        canonical_querystring = "&".join(f"{k}={v}" for k, v in query_items)

        canonical_headers = (
            f"host:{parsed.netloc}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            [
                method.upper(),
                canonical_uri,
                canonical_querystring,
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        k_date = _hmac_sha256(f"AWS4{self.secret_access_key}".encode(), date_stamp)
        k_region = _hmac_sha256(k_date, self.region)
        k_service = _hmac_sha256(k_region, "s3")
        k_signing = _hmac_sha256(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        auth_header = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return {
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": auth_header,
        }

    def _object_url(self, storage_key: str) -> str:
        clean = storage_key.lstrip("/")
        if ".." in clean.split("/"):
            raise ValueError("Invalid storage key")
        return f"{self.base_url}/{clean}"

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=60.0, transport=self.transport)

    async def save(self, data: bytes, ext: str) -> str:
        safe_ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}" if ext else ""
        key = f"{self.prefix}/{uuid.uuid4().hex}{safe_ext}" if self.prefix else f"{uuid.uuid4().hex}{safe_ext}"
        url = self._object_url(key)
        headers = self._sign_headers("PUT", url, data)
        async with self._client() as client:
            res = await client.put(url, content=data, headers=headers)
            res.raise_for_status()
        return key

    async def read(self, storage_key: str) -> bytes:
        url = self._object_url(storage_key)
        headers = self._sign_headers("GET", url)
        async with self._client() as client:
            res = await client.get(url, headers=headers)
            if res.status_code == 404:
                raise FileNotFoundError(storage_key)
            res.raise_for_status()
            return res.content

    async def delete(self, storage_key: str) -> None:
        url = self._object_url(storage_key)
        headers = self._sign_headers("DELETE", url)
        async with self._client() as client:
            res = await client.delete(url, headers=headers)
            if res.status_code not in (200, 202, 204, 404):
                res.raise_for_status()

    async def delete_all(self) -> int:
        deleted = 0
        continuation: str | None = None
        async with self._client() as client:
            while True:
                qs = ["list-type=2"]
                if self.prefix:
                    qs.append(f"prefix={quote(self.prefix + '/', safe='~')}")
                if continuation:
                    qs.append(f"continuation-token={quote(continuation, safe='~')}")
                list_url = f"{self.base_url}?{'&'.join(qs)}"
                res = await client.get(list_url, headers=self._sign_headers("GET", list_url))
                res.raise_for_status()
                root = ET.fromstring(res.text)
                ns = ""
                if root.tag.startswith("{"):
                    ns = root.tag.split("}")[0] + "}"
                keys = [el.text for el in root.findall(f".//{ns}Contents/{ns}Key") if el.text]
                for key in keys:
                    obj_url = self._object_url(key)
                    del_res = await client.delete(obj_url, headers=self._sign_headers("DELETE", obj_url))
                    if del_res.status_code in (200, 202, 204):
                        deleted += 1
                is_truncated = (root.findtext(f"{ns}IsTruncated") or "").lower() == "true"
                continuation = root.findtext(f"{ns}NextContinuationToken")
                if not is_truncated or not continuation:
                    break
        return deleted


def get_document_storage() -> DocumentStorage:
    settings = get_settings()
    if settings.STORAGE_BACKEND == "s3":
        return S3DocumentStorage(
            bucket=settings.S3_BUCKET or "",
            access_key_id=settings.S3_ACCESS_KEY_ID or "",
            secret_access_key=settings.S3_SECRET_ACCESS_KEY or "",
            region=settings.S3_REGION,
            endpoint_url=settings.S3_ENDPOINT_URL,
            prefix=settings.S3_PREFIX,
        )
    return LocalDiskStorage(settings.UPLOAD_DIR)
