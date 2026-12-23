import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models.auth import NotificationState
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_notification_state_endpoints_isolation_and_retention(client, db_session):
    user_a = await _make_user_and_token(client, db_session, role="reception")
    user_b = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    # Empty initial state
    s_a = await client.get("/api/v1/notifications/state", headers={"Authorization": f"Bearer {user_a}"})
    assert s_a.status_code == 200
    assert s_a.json() == {"readKeys": [], "dismissedKeys": []}

    # Invalid key rejected with 422
    bad = await client.post(
        "/api/v1/notifications/read",
        json={"keys": ["invalid key with spaces"]},
        headers={"Authorization": f"Bearer {user_a}"},
    )
    assert bad.status_code == 422

    # Too many keys (>500) rejected with 422
    too_many = await client.post(
        "/api/v1/notifications/read",
        json={"keys": [f"queue:QUE-{i}:waiting" for i in range(501)]},
        headers={"Authorization": f"Bearer {user_a}"},
    )
    assert too_many.status_code == 422

    # Mark read & dismiss for user A
    r1 = await client.post(
        "/api/v1/notifications/read",
        json={"keys": ["followup:FU-501:overdue"]},
        headers={"Authorization": f"Bearer {user_a}"},
    )
    assert r1.status_code == 200
    assert "followup:FU-501:overdue" in r1.json()["readKeys"]
    assert r1.json()["dismissedKeys"] == []

    d1 = await client.post(
        "/api/v1/notifications/dismiss",
        json={"keys": ["queue:QUE-101:waiting"]},
        headers={"Authorization": f"Bearer {user_a}"},
    )
    assert d1.status_code == 200
    assert "queue:QUE-101:waiting" in d1.json()["dismissedKeys"]

    c1 = await client.post(
        "/api/v1/notifications/clear-all",
        json={"keys": ["followup:FU-502:due_today"]},
        headers={"Authorization": f"Bearer {user_a}"},
    )
    assert c1.status_code == 200
    assert "followup:FU-502:due_today" in c1.json()["dismissedKeys"]

    # User B's state is completely isolated
    s_b = await client.get("/api/v1/notifications/state", headers={"Authorization": f"Bearer {user_b}"})
    assert s_b.status_code == 200
    assert s_b.json() == {"readKeys": [], "dismissedKeys": []}

    # 60-day retention cleanup removes old rows on GET /state
    me_a = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_a}"})).json()["id"]
    old_row = NotificationState(
        user_id=me_a,
        notification_key="followup:FU-OLD:overdue",
        read_at=datetime.now(UTC) - timedelta(days=65),
        updated_at=datetime.now(UTC) - timedelta(days=65),
    )
    db_session.add(old_row)
    await db_session.commit()

    after_cleanup = await client.get("/api/v1/notifications/state", headers={"Authorization": f"Bearer {user_a}"})
    assert after_cleanup.status_code == 200
    assert "followup:FU-OLD:overdue" not in after_cleanup.json()["readKeys"]


@pytest.mark.asyncio
async def test_audit_logs_scoping_filters_masking_and_immutability(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    admin_token = await _make_user_and_token(client, db_session, role="admin")

    phone = f"97{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Audit Scope Patient",
            "dateOfBirth": "1985-05-05",
            "gender": "Male",
            "phone": phone,
            "address": "11 Gandhi Rd",
            "area": "Srirangam",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert p.status_code == 201
    pid = p.json()["id"]

    q = await client.post(
        "/api/v1/queue",
        json={"patientId": pid, "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert q.status_code == 201
    visit_id = q.json()["visitId"]

    # Doctor finalizes visit -> creates FINALIZE_CONSULTATION (visit) & COMPLETE_QUEUE_ON_FINALIZE (queue)
    fin = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 1, "symptoms": "A" * 220, "diagnosis": "OA Knee", "status": "Finalized"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert fin.status_code == 200

    # Reception records payment -> creates RECORD_PAYMENT (invoice)
    invs = (await client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {rec_token}"})).json()["items"]
    inv_id = next(i["id"] for i in invs if i["patientId"] == pid)
    pay = await client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": 500, "method": "Cash"},
        headers={"Authorization": f"Bearer {rec_token}", "Idempotency-Key": str(uuid.uuid4())},
    )
    assert pay.status_code == 201

    # Admin sees all entries for this patient
    admin_logs = await client.get(f"/api/v1/audit-logs?patientId={pid}", headers={"Authorization": f"Bearer {admin_token}"})
    assert admin_logs.status_code == 200
    admin_actions = {row["action"] for row in admin_logs.json()["items"]}
    assert "CREATE_PATIENT" in admin_actions
    assert "FINALIZE_CONSULTATION" in admin_actions
    assert "RECORD_PAYMENT" in admin_actions

    # Reception sees payment & patient, NOT visit/consultation
    rec_logs = await client.get(f"/api/v1/audit-logs?patientId={pid}", headers={"Authorization": f"Bearer {rec_token}"})
    assert rec_logs.status_code == 200
    rec_actions = {row["action"] for row in rec_logs.json()["items"]}
    assert "RECORD_PAYMENT" in rec_actions
    assert "FINALIZE_CONSULTATION" not in rec_actions

    # Direct detail fetch of consultation entry by reception -> 403
    visit_log_id = next(r["id"] for r in admin_logs.json()["items"] if r["action"] == "FINALIZE_CONSULTATION")
    rec_forbidden = await client.get(f"/api/v1/audit-logs/{visit_log_id}", headers={"Authorization": f"Bearer {rec_token}"})
    assert rec_forbidden.status_code == 403

    # Doctor sees consultation, NOT invoice/payment
    doc_logs = await client.get(f"/api/v1/audit-logs?patientId={pid}", headers={"Authorization": f"Bearer {doc_token}"})
    assert doc_logs.status_code == 200
    doc_actions = {row["action"] for row in doc_logs.json()["items"]}
    assert "FINALIZE_CONSULTATION" in doc_actions
    assert "RECORD_PAYMENT" not in doc_actions

    # Direct detail fetch of payment entry by doctor -> 403
    pay_log_id = next(r["id"] for r in admin_logs.json()["items"] if r["action"] == "RECORD_PAYMENT")
    doc_forbidden = await client.get(f"/api/v1/audit-logs/{pay_log_id}", headers={"Authorization": f"Bearer {doc_token}"})
    assert doc_forbidden.status_code == 403

    # Doctor cannot see reception's login event
    doc_auth_logs = await client.get("/api/v1/audit-logs?action=LOGIN_SUCCESS", headers={"Authorization": f"Bearer {doc_token}"})
    assert doc_auth_logs.status_code == 200
    doc_me = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {doc_token}"})).json()["id"]
    assert all(r["userId"] == doc_me for r in doc_auth_logs.json()["items"])

    # Database trigger blocks UPDATE and DELETE on audit_logs
    with pytest.raises(DBAPIError):
        await db_session.execute(text(f"UPDATE audit_logs SET summary = 'tampered' WHERE id = {visit_log_id}"))
    await db_session.rollback()

    with pytest.raises(DBAPIError):
        await db_session.execute(text(f"DELETE FROM audit_logs WHERE id = {visit_log_id}"))
    await db_session.rollback()


@pytest.mark.asyncio
async def test_patient_area_validation_search_filter_and_camera_uploads(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")

    # Missing area on create -> 422
    bad_p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "No Area Patient",
            "dateOfBirth": "1990-01-01",
            "gender": "Female",
            "phone": f"93{uuid.uuid4().int % 100000000:08d}",
            "address": "10 Main Rd",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert bad_p.status_code == 422

    # Whitespace collapse on area
    p1 = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Area Test Patient",
            "dateOfBirth": "1991-02-02",
            "gender": "Female",
            "phone": f"93{uuid.uuid4().int % 100000000:08d}",
            "address": "12 Temple St",
            "area": "  Thillai   Nagar  ",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert p1.status_code == 201
    assert p1.json()["area"] == "Thillai Nagar"
    pid = p1.json()["id"]

    # Partial case-insensitive search on ?query=
    search_res = await client.get("/api/v1/patients?query=thillai", headers={"Authorization": f"Bearer {rec_token}"})
    assert search_res.status_code == 200
    assert any(item["id"] == pid for item in search_res.json()["items"])

    # Exact-ish ?area= filter
    area_res = await client.get("/api/v1/patients?area=thillai%20nagar", headers={"Authorization": f"Bearer {rec_token}"})
    assert area_res.status_code == 200
    assert any(item["id"] == pid for item in area_res.json()["items"])

    # GET /patients/areas returns sorted counts
    areas_list = await client.get("/api/v1/patients/areas", headers={"Authorization": f"Bearer {rec_token}"})
    assert areas_list.status_code == 200
    assert any(a["area"] == "Thillai Nagar" and a["count"] >= 1 for a in areas_list.json())

    # Camera-style JPEG & multi-page PDF uploads pass MIME sniffing
    jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    up_jpg = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Clinical photo"},
        files={"file": ("camera-capture.jpg", jpeg_bytes, "image/jpeg")},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert up_jpg.status_code == 201
    assert up_jpg.json()["mimeType"] == "image/jpeg"

    pdf_bytes = b"%PDF-1.7\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 2/Kids[3 0 R 4 0 R]>>endobj\n%%EOF"
    up_pdf = await client.post(
        "/api/v1/documents",
        data={"patientId": pid, "category": "Lab report"},
        files={"file": ("Lab report 2026-12-05.pdf", pdf_bytes, "application/pdf")},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert up_pdf.status_code == 201
    assert up_pdf.json()["mimeType"] == "application/pdf"


@pytest.mark.asyncio
async def test_frontend_exact_patient_create_payloads(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")

    # 1. With optional fields omitted
    r1 = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Frontend Payload One",
            "dateOfBirth": "1992-05-15",
            "gender": "Male",
            "phone": f"91{uuid.uuid4().int % 100000000:08d}",
            "address": "42 Gandhi Road, Trichy",
            "area": "Thillai Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert r1.status_code == 201
    assert r1.json()["area"] == "Thillai Nagar"
    assert r1.json()["email"] is None
    assert r1.json()["emergencyContact"] is None

    # 2. With empty strings "" for optional fields (email, emergencyContact)
    r2 = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Frontend Payload Blank Opts",
            "dateOfBirth": "1993-08-21",
            "gender": "Female",
            "phone": f"91{uuid.uuid4().int % 100000000:08d}",
            "email": "",
            "address": "18 West Masi St, Trichy",
            "area": "Srirangam",
            "emergencyContact": "",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert r2.status_code == 201
    assert r2.json()["email"] is None
    assert r2.json()["emergencyContact"] is None

    # 3. With populated optional fields + PATCH with blank optional fields
    r3 = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Frontend Payload Full",
            "dateOfBirth": "1985-11-02",
            "gender": "Other",
            "phone": f"91{uuid.uuid4().int % 100000000:08d}",
            "email": "full.patient@example.test",
            "address": "5 Riverside Walk, Trichy",
            "area": "Anna Nagar",
            "emergencyContact": "9876543210",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert r3.status_code == 201
    assert r3.json()["email"] == "full.patient@example.test"
    assert r3.json()["emergencyContact"] == "9876543210"

    patch_blank = await client.patch(
        f"/api/v1/patients/{r3.json()['id']}",
        json={"area": "", "email": "", "emergencyContact": ""},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert patch_blank.status_code == 200
