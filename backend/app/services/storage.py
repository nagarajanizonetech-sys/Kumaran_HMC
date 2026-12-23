from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, BinaryIO, Protocol
from urllib.parse import urlsplit

import boto3
import cloudinary
import cloudinary.api
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
import httpx
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings

CHUNK_SIZE = 64 * 1024


class StorageError(Exception):
    """Safe storage error whose message never leaks credentials or internal bucket names."""


def build_patient_storage_key(patient_id: str) -> str:
    """Generate an opaque, filename-free provider-independent key: patients/<patientId>/<uuid>."""
    safe_pid = re.sub(r"[^A-Za-z0-9_-]", "", (patient_id or "").strip()) or "unknown"
    return f"patients/{safe_pid}/{uuid.uuid4().hex}"


class StorageBackend(Protocol):
    backend_name: str

    async def put(
        self,
        key: str,
        stream: BinaryIO | bytes,
        content_type: str,
        size: int,
    ) -> dict[str, Any] | None: ...

    async def open(
        self,
        key: str,
        byte_range: tuple[int, int] | None = None,
        *,
        meta: dict[str, Any] | None = None,
    ) -> tuple[AsyncIterator[bytes], int, int | None]: ...

    async def delete(self, key: str, *, meta: dict[str, Any] | None = None) -> None: ...

    async def exists(self, key: str, *, meta: dict[str, Any] | None = None) -> bool: ...

    async def list_keys(self, prefix: str = "") -> list[str]: ...

    async def delete_prefix(self, prefix: str) -> int: ...

    async def check_health(self) -> dict[str, Any]: ...


class LocalStorageBackend:
    backend_name = "local"

    def __init__(self, base_dir: str) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, key: str) -> Path:
        clean = (key or "").lstrip("/").replace("\\", "/")
        if not clean or ".." in clean.split("/"):
            raise ValueError("Invalid storage key")
        target = (self.base_dir / clean).resolve()
        if target != self.base_dir and self.base_dir not in target.parents:
            raise ValueError("Invalid storage path")
        return target

    async def put(
        self,
        key: str,
        stream: BinaryIO | bytes,
        content_type: str,
        size: int,
    ) -> dict[str, Any] | None:
        target = self._resolve_key(key)

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = target.with_name(f".tmp-{uuid.uuid4().hex}")
            try:
                if isinstance(stream, (bytes, bytearray)):
                    tmp_path.write_bytes(bytes(stream))
                else:
                    if hasattr(stream, "seek"):
                        stream.seek(0)
                    with open(tmp_path, "wb") as out:
                        while True:
                            chunk = stream.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            out.write(chunk)
                os.replace(tmp_path, target)
            except Exception:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                raise

        try:
            await asyncio.to_thread(_write)
        except OSError as exc:
            raise StorageError("Could not write document to local storage.") from exc
        return None

    async def open(
        self,
        key: str,
        byte_range: tuple[int, int] | None = None,
        *,
        meta: dict[str, Any] | None = None,
    ) -> tuple[AsyncIterator[bytes], int, int | None]:
        target = self._resolve_key(key)
        if not target.is_file():
            raise FileNotFoundError(key)
        total_size = target.stat().st_size

        if byte_range is not None:
            start, end = byte_range
            end = min(end, total_size - 1) if total_size > 0 else 0
            if start < 0 or start > end or (total_size > 0 and start >= total_size):
                raise ValueError("Invalid byte range")
            content_len = (end - start + 1) if total_size > 0 else 0
        else:
            start = 0
            end = total_size - 1
            content_len = total_size

        async def _iter() -> AsyncIterator[bytes]:
            fh = await asyncio.to_thread(open, target, "rb")
            try:
                if start > 0:
                    await asyncio.to_thread(fh.seek, start)
                remaining = content_len
                while remaining > 0:
                    to_read = min(CHUNK_SIZE, remaining)
                    chunk = await asyncio.to_thread(fh.read, to_read)
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            finally:
                await asyncio.to_thread(fh.close)

        return _iter(), content_len, total_size

    async def delete(self, key: str, *, meta: dict[str, Any] | None = None) -> None:
        target = self._resolve_key(key)

        def _unlink() -> None:
            if target.exists():
                target.unlink()
                parent = target.parent
                while parent != self.base_dir and parent.exists():
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent

        await asyncio.to_thread(_unlink)

    async def exists(self, key: str, *, meta: dict[str, Any] | None = None) -> bool:
        try:
            target = self._resolve_key(key)
        except ValueError:
            return False
        return await asyncio.to_thread(target.is_file)

    async def list_keys(self, prefix: str = "") -> list[str]:
        clean_prefix = (prefix or "").lstrip("/").replace("\\", "/")

        def _scan() -> list[str]:
            if not self.base_dir.exists():
                return []
            keys: list[str] = []
            for p in self.base_dir.rglob("*"):
                if p.is_file():
                    rel = p.relative_to(self.base_dir).as_posix()
                    if not rel.startswith(".tmp-") and (not clean_prefix or rel.startswith(clean_prefix)):
                        keys.append(rel)
            return sorted(keys)

        return await asyncio.to_thread(_scan)

    async def delete_prefix(self, prefix: str) -> int:
        keys = await self.list_keys(prefix)
        for k in keys:
            await self.delete(k)
        return len(keys)

    async def check_health(self) -> dict[str, Any]:
        return {"backend": self.backend_name, "status": "ok" if self.base_dir.exists() else "degraded"}


class S3StorageBackend:
    """Private S3-compatible object storage (AWS S3, Cloudflare R2, Backblaze B2, MinIO) via boto3."""

    backend_name = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "auto",
        endpoint_url: str | None = None,
        prefix: str = "",
        force_path_style: bool = False,
        server_side_encryption: str | None = None,
        boto_client: Any = None,
    ) -> None:
        if not bucket or not access_key_id or not secret_access_key:
            raise StorageError("S3 storage credentials are not fully configured.")
        self.bucket = bucket.strip()
        self.prefix = (prefix or "").strip("/")
        self.sse = (server_side_encryption or "").strip() or (None if endpoint_url else "AES256")
        if boto_client is not None:
            self._client = boto_client
            self._health_client = boto_client
        else:
            addr_style = "path" if force_path_style else "virtual"
            cfg = BotoConfig(
                s3={"addressing_style": addr_style},
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=30,
            )
            health_cfg = BotoConfig(
                s3={"addressing_style": addr_style},
                retries={"max_attempts": 1},
                connect_timeout=2,
                read_timeout=2,
            )
            ep = endpoint_url.strip() if endpoint_url and endpoint_url.strip() else None
            self._client = boto3.client(
                "s3",
                endpoint_url=ep,
                region_name=(region or "auto").strip(),
                aws_access_key_id=access_key_id.strip(),
                aws_secret_access_key=secret_access_key.strip(),
                config=cfg,
            )
            self._health_client = boto3.client(
                "s3",
                endpoint_url=ep,
                region_name=(region or "auto").strip(),
                aws_access_key_id=access_key_id.strip(),
                aws_secret_access_key=secret_access_key.strip(),
                config=health_cfg,
            )

    def _s3_key(self, key: str) -> str:
        clean = (key or "").lstrip("/").replace("\\", "/")
        if not clean or ".." in clean.split("/"):
            raise ValueError("Invalid storage key")
        return f"{self.prefix}/{clean}" if self.prefix else clean

    def _strip_prefix(self, full_key: str) -> str:
        if self.prefix and full_key.startswith(f"{self.prefix}/"):
            return full_key[len(self.prefix) + 1 :]
        return full_key

    async def put(
        self,
        key: str,
        stream: BinaryIO | bytes,
        content_type: str,
        size: int,
    ) -> dict[str, Any] | None:
        obj_key = self._s3_key(key)
        extra: dict[str, Any] = {"ContentType": content_type}
        if self.sse:
            extra["ServerSideEncryption"] = self.sse

        def _upload() -> None:
            import io

            for attempt in range(3):
                try:
                    fileobj: BinaryIO
                    if isinstance(stream, (bytes, bytearray)):
                        fileobj = io.BytesIO(bytes(stream))
                    else:
                        if hasattr(stream, "seek"):
                            stream.seek(0)
                        fileobj = stream
                    self._client.upload_fileobj(fileobj, self.bucket, obj_key, ExtraArgs=extra)
                    return
                except ClientError as exc:
                    code = str(exc.response.get("Error", {}).get("Code", ""))
                    status_code = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
                    if attempt < 2 and (status_code >= 500 or code in {"SlowDown", "RequestTimeout", "InternalError"}):
                        time.sleep(0.15 * (2**attempt))
                        continue
                    raise
                except BotoCoreError:
                    if attempt < 2:
                        time.sleep(0.15 * (2**attempt))
                        continue
                    raise

        try:
            await asyncio.to_thread(_upload)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Document storage service is temporarily unavailable.") from exc
        meta: dict[str, Any] = {}
        if self.sse:
            meta["sse"] = self.sse
        return meta or None

    async def open(
        self,
        key: str,
        byte_range: tuple[int, int] | None = None,
        *,
        meta: dict[str, Any] | None = None,
    ) -> tuple[AsyncIterator[bytes], int, int | None]:
        obj_key = self._s3_key(key)
        kwargs: dict[str, Any] = {"Bucket": self.bucket, "Key": obj_key}
        if byte_range is not None:
            kwargs["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"

        def _get() -> dict[str, Any]:
            return self._client.get_object(**kwargs)

        try:
            resp = await asyncio.to_thread(_get)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
            if status_code == 404 or code in {"NoSuchKey", "NotFound", "404"}:
                raise FileNotFoundError(key) from exc
            raise StorageError("Document storage service is temporarily unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageError("Document storage service is temporarily unavailable.") from exc

        content_len = int(resp.get("ContentLength") or 0)
        total_size: int | None = content_len
        content_range = resp.get("ContentRange")
        if isinstance(content_range, str) and "/" in content_range:
            tail = content_range.rsplit("/", 1)[-1].strip()
            if tail.isdigit():
                total_size = int(tail)

        body = resp["Body"]

        async def _iter() -> AsyncIterator[bytes]:
            iterator = body.iter_chunks(chunk_size=CHUNK_SIZE)
            try:
                while True:
                    chunk = await asyncio.to_thread(next, iterator, None)
                    if chunk is None:
                        break
                    yield chunk
            finally:
                await asyncio.to_thread(body.close)

        return _iter(), content_len, total_size

    async def delete(self, key: str, *, meta: dict[str, Any] | None = None) -> None:
        obj_key = self._s3_key(key)
        try:
            await asyncio.to_thread(self._client.delete_object, Bucket=self.bucket, Key=obj_key)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Could not delete document from storage.") from exc

    async def exists(self, key: str, *, meta: dict[str, Any] | None = None) -> bool:
        obj_key = self._s3_key(key)
        try:
            await asyncio.to_thread(self._client.head_object, Bucket=self.bucket, Key=obj_key)
            return True
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
            if status_code == 404 or code in {"404", "NotFound", "NoSuchKey"}:
                return False
            raise StorageError("Could not check document existence in storage.") from exc
        except BotoCoreError as exc:
            raise StorageError("Could not check document existence in storage.") from exc

    async def list_keys(self, prefix: str = "") -> list[str]:
        s3_prefix = self._s3_key(prefix) if prefix else self.prefix

        def _scan() -> list[str]:
            paginator = self._client.get_paginator("list_objects_v2")
            keys: list[str] = []
            params: dict[str, Any] = {"Bucket": self.bucket}
            if s3_prefix:
                params["Prefix"] = s3_prefix
            for page in paginator.paginate(**params):
                for item in page.get("Contents", []):
                    k = item.get("Key")
                    if k:
                        keys.append(self._strip_prefix(str(k)))
            return sorted(keys)

        try:
            return await asyncio.to_thread(_scan)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Could not list documents in storage.") from exc

    async def delete_prefix(self, prefix: str) -> int:
        keys = await self.list_keys(prefix)
        if not keys:
            return 0

        def _batch_delete() -> int:
            deleted = 0
            for idx in range(0, len(keys), 1000):
                batch = [{"Key": self._s3_key(k)} for k in keys[idx : idx + 1000]]
                resp = self._client.delete_objects(Bucket=self.bucket, Delete={"Objects": batch})
                deleted += len(resp.get("Deleted", []))
            return deleted

        try:
            return await asyncio.to_thread(_batch_delete)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Could not clear prefix from storage.") from exc

    async def check_health(self) -> dict[str, Any]:
        try:
            await asyncio.to_thread(self._health_client.head_bucket, Bucket=self.bucket)
            return {"backend": self.backend_name, "status": "ok"}
        except Exception:
            return {"backend": self.backend_name, "status": "degraded"}


class CloudinaryStorageBackend:
    """Private Cloudinary storage (`type='authenticated'`) streamed server-side via short-lived signed URLs."""

    backend_name = "cloudinary"

    def __init__(
        self,
        *,
        cloud_name: str | None = None,
        api_key: str | None = None,
        api_secret: str | None = None,
        cloudinary_url: str | None = None,
        folder: str = "orthonova",
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if cloudinary_url and cloudinary_url.strip():
            parsed = urlsplit(cloudinary_url.strip())
            cloud_name = parsed.hostname or cloud_name
            api_key = parsed.username or api_key
            api_secret = parsed.password or api_secret

        if not cloud_name or not api_key or not api_secret:
            raise StorageError("Cloudinary credentials are not fully configured.")

        self.cloud_name = cloud_name.strip()
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.folder = (folder or "orthonova").strip("/")
        self.http_transport = http_transport

        cloudinary.config(
            cloud_name=self.cloud_name,
            api_key=self.api_key,
            api_secret=self.api_secret,
            secure=True,
        )

    def _public_id(self, key: str) -> str:
        clean = (key or "").lstrip("/").replace("\\", "/")
        if not clean or ".." in clean.split("/"):
            raise ValueError("Invalid storage key")
        return f"{self.folder}/{clean}" if self.folder else clean

    def _strip_folder(self, public_id: str) -> str:
        if self.folder and public_id.startswith(f"{self.folder}/"):
            return public_id[len(self.folder) + 1 :]
        return public_id

    @staticmethod
    def _resource_type_for(content_type: str, meta: dict[str, Any] | None = None) -> str:
        if meta and meta.get("resourceType") in {"image", "raw"}:
            return str(meta["resourceType"])
        ct = (content_type or "").lower()
        if ct.startswith("image/") and ct != "image/svg+xml":
            return "image"
        return "raw"

    async def put(
        self,
        key: str,
        stream: BinaryIO | bytes,
        content_type: str,
        size: int,
    ) -> dict[str, Any] | None:
        pub_id = self._public_id(key)
        rtype = self._resource_type_for(content_type)

        def _upload() -> dict[str, Any]:
            import io

            for attempt in range(3):
                try:
                    target_stream: BinaryIO
                    if isinstance(stream, (bytes, bytearray)):
                        target_stream = io.BytesIO(bytes(stream))
                    else:
                        if hasattr(stream, "seek"):
                            stream.seek(0)
                        target_stream = stream
                    return cloudinary.uploader.upload(
                        target_stream,
                        public_id=pub_id,
                        resource_type=rtype,
                        type="authenticated",
                        overwrite=False,
                        invalidate=False,
                        unique_filename=False,
                        use_filename=False,
                    )
                except Exception as exc:
                    if attempt < 2:
                        time.sleep(0.15 * (2**attempt))
                        continue
                    raise StorageError("Document upload to cloud media storage failed.") from exc
            raise StorageError("Document upload to cloud media storage failed.")

        res = await asyncio.to_thread(_upload)
        return {
            "publicId": str(res.get("public_id") or pub_id),
            "resourceType": str(res.get("resource_type") or rtype),
        }

    def _signed_delivery_url(self, pub_id: str, rtype: str) -> str:
        expires_at = int(time.time()) + 60
        url, _opts = cloudinary.utils.cloudinary_url(
            pub_id,
            resource_type=rtype,
            type="authenticated",
            sign_url=True,
            secure=True,
            expires_at=expires_at,
        )
        return str(url)

    async def open(
        self,
        key: str,
        byte_range: tuple[int, int] | None = None,
        *,
        meta: dict[str, Any] | None = None,
    ) -> tuple[AsyncIterator[bytes], int, int | None]:
        pub_id = str((meta or {}).get("publicId") or self._public_id(key))
        candidate_types = (
            [str(meta["resourceType"])]
            if meta and meta.get("resourceType") in {"image", "raw"}
            else ["raw", "image"]
        )

        headers: dict[str, str] = {}
        if byte_range is not None:
            headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"

        chosen_client: httpx.AsyncClient | None = None
        chosen_ctx = None
        chosen_resp: httpx.Response | None = None

        for rtype in candidate_types:
            signed_url = self._signed_delivery_url(pub_id, rtype)
            client = httpx.AsyncClient(timeout=60.0, follow_redirects=True, transport=self.http_transport)
            ctx = client.stream("GET", signed_url, headers=headers)
            try:
                resp = await ctx.__aenter__()
            except httpx.HTTPError as exc:
                await client.aclose()
                raise StorageError("Document storage service is temporarily unavailable.") from exc

            if resp.status_code == 404:
                await ctx.__aexit__(None, None, None)
                await client.aclose()
                continue

            if resp.status_code not in (200, 206):
                await ctx.__aexit__(None, None, None)
                await client.aclose()
                raise StorageError("Document storage service returned an error.")

            chosen_client = client
            chosen_ctx = ctx
            chosen_resp = resp
            break

        if chosen_resp is None or chosen_ctx is None or chosen_client is None:
            raise FileNotFoundError(key)

        content_len = int(chosen_resp.headers.get("Content-Length") or 0)
        total_size: int | None = content_len or None
        cr = chosen_resp.headers.get("Content-Range")
        if cr and "/" in cr:
            tail = cr.rsplit("/", 1)[-1].strip()
            if tail.isdigit():
                total_size = int(tail)

        async def _iter() -> AsyncIterator[bytes]:
            try:
                async for chunk in chosen_resp.aiter_bytes(chunk_size=CHUNK_SIZE):
                    yield chunk
            finally:
                await chosen_ctx.__aexit__(None, None, None)
                await chosen_client.aclose()

        return _iter(), content_len, total_size

    async def delete(self, key: str, *, meta: dict[str, Any] | None = None) -> None:
        pub_id = str((meta or {}).get("publicId") or self._public_id(key))
        rtypes = (
            [str(meta["resourceType"])]
            if meta and meta.get("resourceType") in {"image", "raw"}
            else ["raw", "image"]
        )

        def _destroy() -> None:
            for rt in rtypes:
                try:
                    cloudinary.uploader.destroy(
                        pub_id,
                        resource_type=rt,
                        type="authenticated",
                        invalidate=True,
                    )
                except Exception as exc:
                    raise StorageError("Could not delete document from cloud media storage.") from exc

        await asyncio.to_thread(_destroy)

    async def exists(self, key: str, *, meta: dict[str, Any] | None = None) -> bool:
        pub_id = str((meta or {}).get("publicId") or self._public_id(key))
        rtypes = (
            [str(meta["resourceType"])]
            if meta and meta.get("resourceType") in {"image", "raw"}
            else ["raw", "image"]
        )

        def _check() -> bool:
            for rt in rtypes:
                try:
                    cloudinary.api.resource(pub_id, resource_type=rt, type="authenticated")
                    return True
                except cloudinary.exceptions.NotFound:
                    continue
                except Exception as exc:
                    raise StorageError("Could not verify document in cloud media storage.") from exc
            return False

        return await asyncio.to_thread(_check)

    async def list_keys(self, prefix: str = "") -> list[str]:
        full_prefix = self._public_id(prefix) if prefix else self.folder

        def _list() -> list[str]:
            found: list[str] = []
            for rt in ("image", "raw"):
                cursor: str | None = None
                while True:
                    res = cloudinary.api.resources(
                        type="authenticated",
                        resource_type=rt,
                        prefix=full_prefix or None,
                        max_results=500,
                        next_cursor=cursor,
                    )
                    for item in res.get("resources", []):
                        pid = item.get("public_id")
                        if pid:
                            found.append(self._strip_folder(str(pid)))
                    cursor = res.get("next_cursor")
                    if not cursor:
                        break
            return sorted(set(found))

        try:
            return await asyncio.to_thread(_list)
        except Exception as exc:
            raise StorageError("Could not list documents in cloud media storage.") from exc

    async def delete_prefix(self, prefix: str) -> int:
        full_prefix = self._public_id(prefix) if prefix else self.folder

        def _del() -> int:
            deleted = 0
            for rt in ("image", "raw"):
                res = cloudinary.api.delete_resources_by_prefix(
                    full_prefix,
                    resource_type=rt,
                    type="authenticated",
                    invalidate=True,
                )
                deleted_map = res.get("deleted") or {}
                deleted += sum(1 for v in deleted_map.values() if v == "deleted")
            return deleted

        try:
            return await asyncio.to_thread(_del)
        except Exception as exc:
            raise StorageError("Could not clear prefix from cloud media storage.") from exc

    async def check_health(self) -> dict[str, Any]:
        try:
            await asyncio.to_thread(cloudinary.api.ping, timeout=2)
            return {"backend": self.backend_name, "status": "ok"}
        except Exception:
            return {"backend": self.backend_name, "status": "degraded"}


def get_storage_backend(backend_name: str | None = None) -> StorageBackend:
    settings = get_settings()
    chosen = (backend_name or settings.STORAGE_BACKEND or "local").strip().lower()
    if chosen == "s3":
        return S3StorageBackend(
            bucket=settings.S3_BUCKET or "",
            access_key_id=settings.S3_ACCESS_KEY_ID or "",
            secret_access_key=settings.S3_SECRET_ACCESS_KEY or "",
            region=settings.S3_REGION,
            endpoint_url=settings.S3_ENDPOINT_URL,
            prefix=settings.S3_PREFIX,
            force_path_style=settings.S3_FORCE_PATH_STYLE,
            server_side_encryption=settings.S3_SERVER_SIDE_ENCRYPTION,
        )
    if chosen == "cloudinary":
        return CloudinaryStorageBackend(
            cloud_name=settings.CLOUDINARY_CLOUD_NAME,
            api_key=settings.CLOUDINARY_API_KEY,
            api_secret=settings.CLOUDINARY_API_SECRET,
            cloudinary_url=settings.CLOUDINARY_URL,
            folder=settings.CLOUDINARY_FOLDER,
        )
    if chosen == "local":
        return LocalStorageBackend(settings.UPLOAD_DIR)
    raise StorageError(f"Unsupported storage backend '{chosen}'.")


def get_document_storage() -> StorageBackend:
    return get_storage_backend()
