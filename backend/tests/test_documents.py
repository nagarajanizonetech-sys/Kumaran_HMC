import uuid

import pytest

from tests.test_patients_and_queue import _make_user_and_token

# Minimal valid 1x1 PNG bytes
_VALID_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
    b"\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.mark.asyncio
async def test_document_upload_mime_validation_and_authorization(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    ortho_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"92{uuid.uuid4().int % 100000000:08d}"
    # Skin department rejected with 422 VALIDATION_ERROR
    bad_dept = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Skin Patient",
            "dateOfBirth": "1991-04-11",
            "gender": "Male",
            "phone": phone,
            "address": "77 Trichy Rd",
            "area": "Woraiyur",
            "department": "skin",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert bad_dept.status_code == 422
    assert bad_dept.json()["code"] == "VALIDATION_ERROR"

    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Doc Patient",
            "dateOfBirth": "1991-04-11",
            "gender": "Male",
            "phone": phone,
            "address": "77 Trichy Rd",
            "area": "Woraiyur",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    # Spoofed MIME (text bytes with .png extension) -> 422 MIME_MISMATCH
    bad = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Imaging"},
        files={"file": ("fake.png", b"not actually a png", "image/png")},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert bad.status_code == 422
    assert bad.json()["code"] == "MIME_MISMATCH"

    # Valid PNG upload
    up = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Imaging", "name": "Right Knee X-Ray"},
        files={"file": ("xray.png", _VALID_PNG, "image/png")},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]
    assert up.json()["url"] == f"/api/v1/documents/files/{doc_id}"

    # Unauthenticated file access -> 401
    unauth = await client.get(f"/api/v1/documents/files/{doc_id}/view")
    assert unauth.status_code == 401

    # Authorized view -> 200 inline
    view = await client.get(
        f"/api/v1/documents/files/{doc_id}/view",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert view.status_code == 200
    assert view.content == _VALID_PNG
    assert "inline" in view.headers["Content-Disposition"]

    # Rename & soft delete
    ren = await client.patch(
        f"/api/v1/documents/{doc_id}",
        json={"name": "Knee AP View"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert ren.status_code == 200
    assert ren.json()["name"] == "Knee AP View"

    dele = await client.delete(
        f"/api/v1/documents/{doc_id}",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert dele.status_code == 204

    after_del = await client.get(
        f"/api/v1/documents/files/{doc_id}/view",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert after_del.status_code == 404


@pytest.mark.asyncio
async def test_document_svg_draft_visit_range_and_size_limit(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    ortho_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"92{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "SVG Patient",
            "dateOfBirth": "1990-01-01",
            "gender": "Female",
            "phone": phone,
            "address": "12 Main Rd, Trichy",
            "area": "Thillai Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    # SVG with DRAFT- visitId -> accepted, treated as no visit, served with attachment + sandbox CSP
    svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'
    svg_up = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Clinical photo", "visitId": "DRAFT-123"},
        files={"file": ("diagram.svg", svg_bytes, "image/svg+xml")},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert svg_up.status_code == 201
    svg_id = svg_up.json()["id"]

    svg_view = await client.get(
        f"/api/v1/documents/files/{svg_id}/view",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert svg_view.status_code == 200
    assert "attachment" in svg_view.headers["Content-Disposition"]
    assert svg_view.headers.get("Content-Security-Policy") == "sandbox"

    # Range request on PDF
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    pdf_up = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Lab report"},
        files={"file": ("lab.pdf", pdf_bytes, "application/pdf")},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert pdf_up.status_code == 201
    pdf_id = pdf_up.json()["id"]

    rng = await client.get(
        f"/api/v1/documents/files/{pdf_id}/view",
        headers={"Authorization": f"Bearer {ortho_token}", "Range": "bytes=0-7"},
    )
    assert rng.status_code == 206
    assert rng.content == pdf_bytes[:8]
    assert rng.headers["Content-Range"] == f"bytes 0-7/{len(pdf_bytes)}"

    # >25MB file -> 413
    oversize = b"%PDF-1.4\n" + (b"0" * (26 * 1024 * 1024))
    big = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Imaging"},
        files={"file": ("huge.pdf", oversize, "application/pdf")},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert big.status_code == 413


@pytest.mark.asyncio
async def test_visit_documents_history_active_queue_attachment_and_pagination(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    ortho_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "History Docs Patient",
            "dateOfBirth": "1990-07-01",
            "gender": "Female",
            "phone": f"96{uuid.uuid4().int % 100000000:08d}",
            "address": "10 Kovil Rd, Trichy",
            "area": "Srirangam",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    # 1. Upload with NO active visit -> stays patient-level (visitId is None)
    pat_up = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Referral", "name": "Patient Level Referral"},
        files={"file": ("ref.png", _VALID_PNG, "image/png")},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert pat_up.status_code == 201
    assert pat_up.json()["visitId"] is None
    pat_doc_id = pat_up.json()["id"]

    # 2. Add patient to queue today -> creates active visit
    q = await client.post(
        "/api/v1/queue",
        json={"patientId": pid, "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert q.status_code == 201
    visit_id = q.json()["visitId"]

    # 3. Upload from reception with NO visitId while active queue visit exists -> attaches to active visit
    rec_up = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Imaging", "name": "Reception Queue X-Ray"},
        files={"file": ("queue_xray.png", _VALID_PNG, "image/png")},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert rec_up.status_code == 201
    assert rec_up.json()["visitId"] == visit_id
    q_doc_id = rec_up.json()["id"]

    # 4. Upload second doc to visit & soft-delete it -> excluded from visit and patient docs
    del_up = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Other", "visitId": visit_id, "name": "To Delete"},
        files={"file": ("del.png", _VALID_PNG, "image/png")},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    del_doc_id = del_up.json()["id"]
    del_res = await client.delete(
        f"/api/v1/documents/{del_doc_id}",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert del_res.status_code == 204

    # 5. GET /visits and GET /visits/{id}/consultation include non-deleted docs, exclude soft-deleted
    v_detail = await client.get(
        f"/api/v1/visits/{visit_id}/consultation",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert v_detail.status_code == 200
    detail_doc_ids = [d["id"] for d in v_detail.json()["documents"]]
    assert q_doc_id in detail_doc_ids
    assert del_doc_id not in detail_doc_ids

    v_list = await client.get(
        f"/api/v1/visits?patientId={pid}&department=orthopaedics",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert v_list.status_code == 200
    list_doc_ids = [d["id"] for d in v_list.json()["items"][0]["documents"]]
    assert q_doc_id in list_doc_ids
    assert del_doc_id not in list_doc_ids

    # 6. GET /patients/{id}/documents pagination (total=2: pat_doc_id + q_doc_id, pageSize=1)
    p1 = await client.get(
        f"/api/v1/patients/{pid}/documents?page=1&pageSize=1",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    p2 = await client.get(
        f"/api/v1/patients/{pid}/documents?page=2&pageSize=1",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert p1.status_code == 200 and p2.status_code == 200
    assert p1.json()["total"] == 2
    assert len(p1.json()["items"]) == 1 and len(p2.json()["items"]) == 1
    all_doc_ids = {p1.json()["items"][0]["id"], p2.json()["items"][0]["id"]}
    assert all_doc_ids == {pat_doc_id, q_doc_id}
