import hashlib
import http.server
import io
import socketserver
import threading
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.main import create_app
from app.models.extras import Document
from app.services.storage import (
    CloudinaryStorageBackend,
    LocalStorageBackend,
    S3StorageBackend,
    StorageError,
    build_patient_storage_key,
)
from scripts.migrate_storage import run_migrate_storage
from scripts.purge_deleted_documents import run_purge_deleted_documents
from scripts.storage_reconcile import run_storage_reconcile
from tests.test_patients_and_queue import _make_user_and_token

_VALID_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
    b"\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _InMemoryS3HTTPServer:
    """Lightweight in-process HTTP S3-compatible server for real boto3 path-style tests."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict] = {}
        self.lock = threading.Lock()
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002
                return

            def _split(self) -> tuple[str, str, str]:
                path_part, _, query = self.path.partition("?")
                clean = path_part.lstrip("/")
                bucket, _, key = clean.partition("/")
                return bucket, key, query

            def _send(self, code: int, body: bytes = b"", headers: dict[str, str] | None = None):
                self.send_response(code)
                hdrs = dict(headers or {})
                for k, v in hdrs.items():
                    self.send_header(k, v)
                if "Content-Length" not in hdrs:
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body and self.command != "HEAD":
                    self.wfile.write(body)

            def _read_body(self) -> bytes:
                if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                    chunks: list[bytes] = []
                    while True:
                        line = self.rfile.readline().strip()
                        if not line:
                            continue
                        size = int(line.split(b";", 1)[0], 16)
                        if size == 0:
                            self.rfile.readline()
                            break
                        chunks.append(self.rfile.read(size))
                        self.rfile.readline()
                    return b"".join(chunks)
                cl = int(self.headers.get("Content-Length") or "0")
                return self.rfile.read(cl) if cl > 0 else b""

            def do_HEAD(self):  # noqa: N802
                bucket, key, _ = self._split()
                if not key:
                    self._send(200)
                    return
                with parent.lock:
                    item = parent.objects.get((bucket, key))
                if item is None:
                    self._send(404)
                    return
                self._send(200, b"", {"Content-Type": item["contentType"], "Content-Length": str(len(item["data"]))})

            def do_GET(self):  # noqa: N802
                bucket, key, query = self._split()
                if "list-type=2" in query:
                    prefix = ""
                    for part in query.split("&"):
                        if part.startswith("prefix="):
                            from urllib.parse import unquote

                            prefix = unquote(part.split("=", 1)[1])
                    with parent.lock:
                        keys = sorted(k for (b, k) in parent.objects if b == bucket and k.startswith(prefix))
                    contents = "".join(f"<Contents><Key>{k}</Key></Contents>" for k in keys)
                    xml_body = (
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        f"<ListBucketResult><IsTruncated>false</IsTruncated>{contents}</ListBucketResult>"
                    ).encode()
                    self._send(200, xml_body, {"Content-Type": "application/xml"})
                    return

                with parent.lock:
                    item = parent.objects.get((bucket, key))
                if item is None:
                    self._send(404, b"<Error><Code>NoSuchKey</Code></Error>", {"Content-Type": "application/xml"})
                    return

                data = item["data"]
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    s_str, _, e_str = rng[6:].partition("-")
                    start = int(s_str) if s_str else 0
                    end = int(e_str) if e_str else len(data) - 1
                    end = min(end, len(data) - 1)
                    sliced = data[start : end + 1]
                    self.send_response(206)
                    self.send_header("Content-Type", item["contentType"])
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                    self.send_header("Content-Length", str(len(sliced)))
                    self.end_headers()
                    self.wfile.write(sliced)
                    return

                self._send(200, data, {"Content-Type": item["contentType"]})

            def do_PUT(self):  # noqa: N802
                bucket, key, _ = self._split()
                data = self._read_body()
                with parent.lock:
                    parent.objects[(bucket, key)] = {
                        "data": data,
                        "contentType": self.headers.get("Content-Type", "application/octet-stream"),
                        "sse": self.headers.get("x-amz-server-side-encryption"),
                    }
                self._send(200, b"", {"ETag": f'"{hashlib.md5(data).hexdigest()}"'})

            def do_POST(self):  # noqa: N802
                bucket, _, query = self._split()
                if "delete" in query:
                    body = self._read_body()
                    root = ET.fromstring(body)
                    deleted_xml = []
                    with parent.lock:
                        for elem in root.iter():
                            if elem.tag.endswith("Key") and elem.text:
                                parent.objects.pop((bucket, elem.text), None)
                                deleted_xml.append(f"<Deleted><Key>{elem.text}</Key></Deleted>")
                    resp = (
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        f"<DeleteResult>{''.join(deleted_xml)}</DeleteResult>"
                    ).encode()
                    self._send(200, resp, {"Content-Type": "application/xml"})
                    return
                self._send(400)

            def do_DELETE(self):  # noqa: N802
                bucket, key, _ = self._split()
                with parent.lock:
                    parent.objects.pop((bucket, key), None)
                self._send(204)

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self.httpd = _Server(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def endpoint_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.mark.asyncio
async def test_local_storage_backend_streaming_range_and_prefix(tmp_path):
    store = LocalStorageBackend(str(tmp_path))
    key = build_patient_storage_key("UHID-1001")
    assert key.startswith("patients/UHID-1001/")

    payload = b"0123456789ABCDEF"
    await store.put(key, io.BytesIO(payload), "application/octet-stream", len(payload))
    assert await store.exists(key) is True

    stream, length, total = await store.open(key, byte_range=(4, 9))
    part = b"".join([chunk async for chunk in stream])
    assert part == b"456789"
    assert length == 6
    assert total == 16

    assert await store.list_keys("patients/") == [key]
    assert await store.delete_prefix("patients/") == 1
    assert await store.exists(key) is False
    assert await store.exists("../escape") is False

    with pytest.raises(ValueError):
        await store.open("../escape")


@pytest.mark.asyncio
async def test_s3_storage_backend_real_boto3_http_and_sse():
    with _InMemoryS3HTTPServer() as srv:
        s3 = S3StorageBackend(
            bucket="orthonova-private",
            access_key_id="minioadmin",
            secret_access_key="minioadmin",
            region="us-east-1",
            endpoint_url=srv.endpoint_url,
            prefix="documents",
            force_path_style=True,
            server_side_encryption="AES256",
        )
        health = await s3.check_health()
        assert health == {"backend": "s3", "status": "ok"}

        key = build_patient_storage_key("UHID-2002")
        payload = _VALID_PNG + (b"X" * 1024)
        meta = await s3.put(key, io.BytesIO(payload), "image/png", len(payload))
        assert meta == {"sse": "AES256"}
        assert srv.objects[("orthonova-private", f"documents/{key}")]["sse"] == "AES256"

        stream, content_len, total_len = await s3.open(key, byte_range=(0, 7), meta=meta)
        head = b"".join([c async for c in stream])
        assert head == _VALID_PNG[:8]
        assert content_len == 8
        assert total_len == len(payload)

        assert await s3.exists(key) is True
        assert await s3.list_keys("patients/") == [key]
        assert await s3.delete_prefix("patients/") == 1
        assert await s3.exists(key) is False


@pytest.mark.asyncio
async def test_cloudinary_storage_backend_authenticated_raw_and_image_mocked():
    cloud_store: dict[tuple[str, str], bytes] = {}
    upload_calls: list[dict] = []

    def fake_upload(stream, **kwargs):
        data = stream.read()
        upload_calls.append(kwargs)
        pub_id = kwargs["public_id"]
        rtype = kwargs["resource_type"]
        cloud_store[(rtype, pub_id)] = data
        return {"public_id": pub_id, "resource_type": rtype}

    def fake_destroy(pub_id, **kwargs):
        cloud_store.pop((kwargs["resource_type"], pub_id), None)
        return {"result": "ok"}

    def fake_resource(pub_id, **kwargs):
        import cloudinary.exceptions

        key = (kwargs["resource_type"], pub_id)
        if key not in cloud_store:
            raise cloudinary.exceptions.NotFound("Not found")
        return {"public_id": pub_id}

    def transport_handler(request: httpx.Request) -> httpx.Response:
        # Must fetch raw or image via HTTPS signed URL
        assert request.url.scheme == "https"
        rtype = "raw" if "/raw/authenticated/" in request.url.path else "image"
        # Match stored key suffix
        matched = None
        for (stored_rt, pid), val in cloud_store.items():
            if stored_rt == rtype and pid in request.url.path:
                matched = val
                break
        if matched is None:
            return httpx.Response(404)
        rng = request.headers.get("Range")
        if rng and rng.startswith("bytes="):
            s_s, _, e_s = rng[6:].partition("-")
            s, e = int(s_s), min(int(e_s), len(matched) - 1)
            chunk = matched[s : e + 1]
            return httpx.Response(
                206,
                content=chunk,
                headers={"Content-Range": f"bytes {s}-{e}/{len(matched)}", "Content-Length": str(len(chunk))},
            )
        return httpx.Response(200, content=matched, headers={"Content-Length": str(len(matched))})

    with (
        patch("cloudinary.uploader.upload", side_effect=fake_upload),
        patch("cloudinary.uploader.destroy", side_effect=fake_destroy),
        patch("cloudinary.api.resource", side_effect=fake_resource),
        patch("cloudinary.api.ping", return_value={"status": "ok"}),
    ):
        backend = CloudinaryStorageBackend(
            cloud_name="demo-cloud",
            api_key="123456",
            api_secret="secret-key",
            folder="orthonova/documents",
            http_transport=httpx.MockTransport(transport_handler),
        )
        assert await backend.check_health() == {"backend": "cloudinary", "status": "ok"}

        pdf_bytes = b"%PDF-1.4\n%fake-pdf\n" + b"Z" * 100
        pdf_key = build_patient_storage_key("UHID-3003")
        pdf_meta = await backend.put(pdf_key, io.BytesIO(pdf_bytes), "application/pdf", len(pdf_bytes))
        assert pdf_meta == {"publicId": f"orthonova/documents/{pdf_key}", "resourceType": "raw"}
        assert upload_calls[-1]["type"] == "authenticated"
        assert upload_calls[-1]["overwrite"] is False

        img_key = build_patient_storage_key("UHID-3003")
        img_meta = await backend.put(img_key, io.BytesIO(_VALID_PNG), "image/png", len(_VALID_PNG))
        assert img_meta["resourceType"] == "image"

        stream, clen, total = await backend.open(pdf_key, byte_range=(0, 8), meta=pdf_meta)
        assert b"".join([c async for c in stream]) == pdf_bytes[:9]
        assert clen == 9
        assert total == len(pdf_bytes)

        assert await backend.exists(pdf_key, meta=pdf_meta) is True
        await backend.delete(pdf_key, meta=pdf_meta)
        assert await backend.exists(pdf_key, meta=pdf_meta) is False


@pytest.mark.asyncio
async def test_documents_api_s3_upload_range_mixed_backends_and_error_cleanup(client, db_session, tmp_path):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    ortho_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"91{uuid.uuid4().int % 100000000:08d}"
    p_res = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Cloud Storage Patient",
            "dateOfBirth": "1988-06-15",
            "gender": "Male",
            "phone": phone,
            "address": "12 Gandhi Rd",
            "area": "Thillai Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert p_res.status_code == 201
    patient_id = p_res.json()["id"]

    with _InMemoryS3HTTPServer() as srv:
        s3_backend = S3StorageBackend(
            bucket="clinic-docs",
            access_key_id="minioadmin",
            secret_access_key="minioadmin",
            region="us-east-1",
            endpoint_url=srv.endpoint_url,
            prefix="documents",
            force_path_style=True,
        )
        local_backend = LocalStorageBackend(str(tmp_path))

        # 1. Spooled large valid PNG (~2.5 MB, >2 MB spool threshold) uploaded under S3 backend
        big_png = _VALID_PNG + (b"\x00" * (2_500_000))
        with (
            patch("app.api.v1.documents.get_storage_backend", return_value=s3_backend),
            patch("app.api.v1.documents.settings", SimpleNamespace(**{**get_settings().model_dump(), "STORAGE_BACKEND": "s3", "effective_max_upload_bytes": 26214400})),
        ):
            up = await client.post(
                "/api/v1/documents",
                data={"patientId": patient_id, "category": "Imaging", "name": "../../weird name (scan).png"},
                files={"file": ("../../evil filename.png", big_png, "image/png")},
                headers={"Authorization": f"Bearer {rec_token}"},
            )
            assert up.status_code == 201, up.text
            doc_json = up.json()
            assert doc_json["url"] == f"/api/v1/documents/files/{doc_json['id']}"
            assert "amazonaws" not in doc_json["url"] and "cloudinary" not in doc_json["url"]

        row = await db_session.scalar(select(Document).where(Document.id == doc_json["id"]))
        assert row is not None
        assert row.storage_backend == "s3"
        assert row.storage_key.startswith(f"patients/{patient_id}/")
        assert "evil" not in row.storage_key and ".." not in row.storage_key
        assert row.name == "../../weird name (scan).png"

        # 2. Range request via API streams 206 Partial Content without exposing storage URLs
        def pick_backend(name=None):
            return local_backend if name == "local" else s3_backend

        with patch("app.api.v1.documents.get_storage_backend", side_effect=pick_backend):
            r206 = await client.get(
                f"/api/v1/documents/files/{doc_json['id']}/view",
                headers={"Authorization": f"Bearer {ortho_token}", "Range": "bytes=0-15"},
            )
            assert r206.status_code == 206
            assert r206.headers["Cache-Control"] == "private, no-store"
            assert r206.headers["Accept-Ranges"] == "bytes"
            assert r206.headers["Content-Range"].startswith(f"bytes 0-15/{len(big_png)}")
            assert r206.content == big_png[:16]

        # 3. Mixed backend: legacy local doc coexists and streams cleanly for the same patient
        local_key = build_patient_storage_key(patient_id)
        local_pdf = b"%PDF-1.4\nhello local legacy doc"
        await local_backend.put(local_key, local_pdf, "application/pdf", len(local_pdf))
        local_doc = Document(
            id=f"DOC-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient_id,
            department="orthopaedics",
            name="legacy-local.pdf",
            mime_type="application/pdf",
            size=len(local_pdf),
            category="Referral",
            storage_key=local_key,
            storage_backend="local",
        )
        db_session.add(local_doc)
        await db_session.commit()

        with patch("app.api.v1.documents.get_storage_backend", side_effect=pick_backend):
            local_resp = await client.get(
                f"/api/v1/documents/files/{local_doc.id}",
                headers={"Authorization": f"Bearer {ortho_token}"},
            )
            assert local_resp.status_code == 200
            assert local_resp.content == local_pdf

        # 4. Storage put failure -> 503 STORAGE_UNAVAILABLE and zero DB row
        class FailingPutBackend(LocalStorageBackend):
            async def put(self, key, stream, content_type, size):
                raise StorageError("Simulated bucket outage")

        fail_store = FailingPutBackend(str(tmp_path))
        before_count = len((await db_session.scalars(select(Document).where(Document.patient_id == patient_id))).all())
        with patch("app.api.v1.documents.get_storage_backend", return_value=fail_store):
            fail_resp = await client.post(
                "/api/v1/documents",
                data={"patientId": patient_id, "category": "Other"},
                files={"file": ("scan.png", _VALID_PNG, "image/png")},
                headers={"Authorization": f"Bearer {rec_token}"},
            )
        assert fail_resp.status_code == 503
        assert fail_resp.json()["code"] == "STORAGE_UNAVAILABLE"
        after_count = len((await db_session.scalars(select(Document).where(Document.patient_id == patient_id))).all())
        assert after_count == before_count

        # 5. DB failure after storage.put -> deletes stored object cleanly (no orphan)
        keys_before = set(await s3_backend.list_keys("patients/"))
        with (
            patch("app.api.v1.documents.get_storage_backend", return_value=s3_backend),
            patch("app.models.extras.Document.__init__", side_effect=lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("Simulated DB failure"))) if False else patch("sqlalchemy.ext.asyncio.AsyncSession.commit", side_effect=RuntimeError("Simulated DB failure")),
        ):
            with pytest.raises(RuntimeError, match="Simulated DB failure"):
                await client.post(
                    "/api/v1/documents",
                    data={"patientId": patient_id, "category": "Other"},
                    files={"file": ("orphan-check.png", _VALID_PNG, "image/png")},
                    headers={"Authorization": f"Bearer {rec_token}"},
                )
        keys_after = set(await s3_backend.list_keys("patients/"))
        assert keys_after == keys_before


@pytest.mark.asyncio
async def test_upload_limits_endpoint_and_production_local_guard(client, db_session, tmp_path):
    rec_token = await _make_user_and_token(client, db_session, role="reception")

    # Default upload limits endpoint returns 25 MB for local/s3
    res = await client.get("/api/v1/settings/upload-limits", headers={"Authorization": f"Bearer {rec_token}"})
    assert res.status_code == 200
    assert res.json()["maxUploadMb"] == 25

    # Cloudinary config defaults to 10 MB when MAX_UPLOAD_BYTES is unset
    cloud_settings = Settings(STORAGE_BACKEND="cloudinary", MAX_UPLOAD_BYTES=None)
    assert cloud_settings.effective_max_upload_bytes == 10 * 1024 * 1024

    with patch("app.api.v1.settings.get_settings", return_value=cloud_settings):
        res_cloud = await client.get("/api/v1/settings/upload-limits", headers={"Authorization": f"Bearer {rec_token}"})
        assert res_cloud.status_code == 200
        assert res_cloud.json() == {
            "maxUploadBytes": 10 * 1024 * 1024,
            "maxUploadMb": 10,
            "storageBackend": "cloudinary",
        }

    # Production refuses local storage unless ALLOW_LOCAL_STORAGE_IN_PRODUCTION=true
    prod_local_blocked = Settings(
        ENVIRONMENT="production",
        APP_ENV="production",
        STORAGE_BACKEND="local",
        ALLOW_LOCAL_STORAGE_IN_PRODUCTION=False,
        UPLOAD_DIR=str(tmp_path),
    )
    with patch("app.main.get_settings", return_value=prod_local_blocked):
        with pytest.raises(RuntimeError, match="ALLOW_LOCAL_STORAGE_IN_PRODUCTION"):
            create_app()

    prod_local_allowed = Settings(
        ENVIRONMENT="production",
        APP_ENV="production",
        STORAGE_BACKEND="local",
        ALLOW_LOCAL_STORAGE_IN_PRODUCTION=True,
        AUTO_SEED_ON_STARTUP=False,
        UPLOAD_DIR=str(tmp_path),
    )
    with patch("app.main.get_settings", return_value=prod_local_allowed):
        ok_app = create_app()
        async with ok_app.router.lifespan_context(ok_app):
            pass

    # /health/ready handles slow/failing storage gracefully within 2s
    slow_health = SimpleNamespace(check_health=lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    s3_settings = Settings(STORAGE_BACKEND="s3", S3_BUCKET="b", S3_ACCESS_KEY_ID="k", S3_SECRET_ACCESS_KEY="s")
    with (
        patch("app.api.v1.health.get_settings", return_value=s3_settings),
        patch("app.api.v1.health.get_storage_backend", return_value=slow_health),
    ):
        ready = await client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["database"] == "connected"
        assert ready.json()["storage"]["status"] == "degraded"


@pytest.mark.asyncio
async def test_reconcile_purge_and_migrate_storage_scripts(client, db_session, tmp_path):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    phone = f"93{uuid.uuid4().int % 100000000:08d}"
    p_res = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Ops Script Patient",
            "dateOfBirth": "1985-01-10",
            "gender": "Female",
            "phone": phone,
            "address": "99 Main St",
            "area": "Woraiyur",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    patient_id = p_res.json()["id"]

    local_store = LocalStorageBackend(str(tmp_path))
    key_active = build_patient_storage_key(patient_id)
    key_old_deleted = build_patient_storage_key(patient_id)
    key_recent_deleted = build_patient_storage_key(patient_id)
    key_orphan = build_patient_storage_key(patient_id)

    await local_store.put(key_active, _VALID_PNG, "image/png", len(_VALID_PNG))
    await local_store.put(key_old_deleted, b"%PDF-1.4\nold", "application/pdf", 12)
    await local_store.put(key_recent_deleted, b"%PDF-1.4\nnew", "application/pdf", 12)
    await local_store.put(key_orphan, b"orphan-bytes", "application/octet-stream", 12)

    now = datetime.now(UTC)
    doc_active = Document(
        id=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        patient_id=patient_id,
        department="orthopaedics",
        name="active.png",
        mime_type="image/png",
        size=len(_VALID_PNG),
        category="Imaging",
        storage_key=key_active,
        storage_backend="local",
    )
    doc_old = Document(
        id=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        patient_id=patient_id,
        department="orthopaedics",
        name="old-deleted.pdf",
        mime_type="application/pdf",
        size=12,
        category="Other",
        storage_key=key_old_deleted,
        storage_backend="local",
        deleted_at=now - timedelta(days=45),
    )
    doc_recent = Document(
        id=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        patient_id=patient_id,
        department="orthopaedics",
        name="recent-deleted.pdf",
        mime_type="application/pdf",
        size=12,
        category="Other",
        storage_key=key_recent_deleted,
        storage_backend="local",
        deleted_at=now - timedelta(days=5),
    )
    doc_missing = Document(
        id=f"DOC-{uuid.uuid4().hex[:8].upper()}",
        patient_id=patient_id,
        department="orthopaedics",
        name="missing.pdf",
        mime_type="application/pdf",
        size=12,
        category="Other",
        storage_key=build_patient_storage_key(patient_id),
        storage_backend="local",
    )
    db_session.add_all([doc_active, doc_old, doc_recent, doc_missing])
    await db_session.commit()

    # 1. Reconcile finds missing doc + orphan object, and --delete-orphans removes only orphan
    rec_report = await run_storage_reconcile(
        backend_name="local",
        delete_orphans=True,
        db_session=db_session,
        storage_override=local_store,
    )
    missing_ids = [m["documentId"] for m in rec_report["missingInStorage"]]
    assert doc_missing.id in missing_ids
    assert doc_active.id not in missing_ids
    assert doc_old.id not in missing_ids
    assert doc_recent.id not in missing_ids
    assert key_orphan in rec_report["orphansInStorage"]
    assert key_orphan in rec_report["deletedOrphans"]
    assert await local_store.exists(key_orphan) is False

    # 2. Purge deletes only >30d deleted doc and stamps purged_at
    purge_dry = await run_purge_deleted_documents(days=30, dry_run=True, db_session=db_session, storage_override=local_store)
    assert doc_old.id in purge_dry["candidateIds"]
    assert doc_recent.id not in purge_dry["candidateIds"]
    assert await local_store.exists(key_old_deleted) is True

    purge_res = await run_purge_deleted_documents(days=30, dry_run=False, db_session=db_session, storage_override=local_store)
    await db_session.commit()
    assert doc_old.id in purge_res["purgedIds"]
    assert await local_store.exists(key_old_deleted) is False
    assert await local_store.exists(key_recent_deleted) is True
    assert await local_store.exists(key_active) is True

    await db_session.refresh(doc_old)
    assert doc_old.purged_at is not None

    # Remove missing doc row (and any leftover local rows from prior tests without files in tmp_path) before migration test
    for m_id in missing_ids:
        stale_doc = await db_session.get(Document, m_id)
        if stale_doc is not None:
            await db_session.delete(stale_doc)
    await db_session.commit()

    # 3. Migrate local -> s3 with SHA-256 verification and --delete-source
    with _InMemoryS3HTTPServer() as srv:
        s3_store = S3StorageBackend(
            bucket="mig-bucket",
            access_key_id="minioadmin",
            secret_access_key="minioadmin",
            region="us-east-1",
            endpoint_url=srv.endpoint_url,
            prefix="documents",
            force_path_style=True,
        )
        mig_res = await run_migrate_storage(
            source_backend="local",
            target_backend="s3",
            delete_source=True,
            db_session=db_session,
            source_override=local_store,
            target_override=s3_store,
        )
        await db_session.commit()
        assert mig_res["copied"] >= 2
        assert mig_res["failed"] == []

        await db_session.refresh(doc_active)
        assert doc_active.storage_backend == "s3"
        assert await s3_store.exists(key_active) is True
        assert await local_store.exists(key_active) is False
