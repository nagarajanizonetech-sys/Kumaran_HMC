import uuid

import pytest

from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_consultation_versioning_lock_reopen_and_visit_charge(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    ortho_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"94{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Consult Patient",
            "dateOfBirth": "1985-03-20",
            "gender": "Male",
            "phone": phone,
            "address": "22 Main Rd, Trichy",
            "area": "Thillai Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    q = await client.post(
        "/api/v1/queue",
        json={
            "patientId": pid,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "visitType": "New",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    visit_id = q.json()["visitId"]

    # Skin department queue rejected with 422 VALIDATION_ERROR
    skin_q = await client.post(
        "/api/v1/queue",
        json={
            "patientId": pid,
            "department": "skin",
            "doctor": "Dr. M. John",
            "visitType": "New",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert skin_q.status_code == 422
    assert skin_q.json()["code"] == "VALIDATION_ERROR"

    # Reception cannot edit consultation
    rec_edit = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"symptoms": "Knee pain"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert rec_edit.status_code == 403

    # Doctor gets consultation (version 1)
    c1 = await client.get(
        f"/api/v1/visits/{visit_id}/consultation",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert c1.status_code == 200
    assert c1.json()["version"] == 1

    # Save draft -> version becomes 2
    s1 = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={
            "version": 1,
            "symptoms": "Right knee pain",
            "diagnosis": "Right knee OA",
            "prescription": [
                {
                    "id": "RX-1",
                    "medicineName": "Tab. Aceclofenac",
                    "strength": "100mg",
                    "dosage": "1 Tab",
                    "route": "Oral",
                    "frequency": "BD",
                    "duration": "5 Days",
                    "instructions": "After food",
                }
            ],
            "status": "Draft",
        },
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert s1.status_code == 200
    assert s1.json()["version"] == 2
    assert len(s1.json()["prescription"]) == 1

    # Stale version 1 -> 409 CONFLICT
    stale = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 1, "symptoms": "Stale"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "CONFLICT"

    # Finalize with version 2 -> version 3
    fin = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 2, "status": "Finalized"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert fin.status_code == 200
    assert fin.json()["status"] == "Finalized"
    assert fin.json()["version"] == 3

    # Editing finalized visit without reopening -> 409 VISIT_LOCKED
    locked = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 3, "symptoms": "Edit after finalize", "status": "Finalized"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert locked.status_code == 409
    assert locked.json()["code"] == "VISIT_LOCKED"

    # Reopen to Draft -> succeeds, version 4
    reopen = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 3, "status": "Draft"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert reopen.status_code == 200
    assert reopen.json()["status"] == "Draft"
    assert reopen.json()["version"] == 4

    # Old payload with procedures field is still accepted (ignored) without creating charges
    with_procs = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 4, "symptoms": "Legacy payload", "procedures": [{"description": "Legacy", "amount": 500}]},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert with_procs.status_code == 200
    assert with_procs.json()["version"] == 5

    # POST /visits/{visit_id}/charges is deprecated -> 410 GONE
    chg = await client.post(
        f"/api/v1/visits/{visit_id}/charges",
        json={"description": "Knee Aspiration", "amount": 1500},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert chg.status_code == 410
    assert chg.json()["code"] == "GONE"

    vit = await client.patch(
        f"/api/v1/visits/{visit_id}/vitals",
        json={"bloodPressure": "124/80", "pulse": "76", "temperature": "36.7", "height": "170", "weight": "70", "oxygenSaturation": "99%"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert vit.status_code == 200
    assert vit.json()["bloodPressure"] == "124/80"


@pytest.mark.asyncio
async def test_doctor_queue_and_finalize_completes_queue(client, db_session):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from sqlalchemy import select

    from app.models.auth import AuditLog

    rec_token = await _make_user_and_token(client, db_session, role="reception")
    ortho_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"95{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Queue Flow Patient",
            "dateOfBirth": "1990-06-15",
            "gender": "Female",
            "phone": phone,
            "address": "10 Temple St, Trichy",
            "area": "Srirangam",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert p.status_code == 201
    pid = p.json()["id"]

    q = await client.post(
        "/api/v1/queue",
        json={
            "patientId": pid,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "visitType": "New",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert q.status_code == 201
    queue_id = q.json()["id"]
    visit_id = q.json()["visitId"]
    assert q.json()["status"] == "Waiting"

    today_ist = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")
    q_list = await client.get(
        f"/api/v1/queue?date={today_ist}",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert q_list.status_code == 200
    entries = q_list.json()["items"]
    assert any(e["id"] == queue_id and e["department"] == "orthopaedics" for e in entries)

    # Doctor transitions Waiting -> Consulting
    to_consulting = await client.patch(
        f"/api/v1/queue/{queue_id}",
        json={"status": "Consulting"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert to_consulting.status_code == 200
    assert to_consulting.json()["status"] == "Consulting"

    # Finalizing visit completes linked queue entry atomically
    fin = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 1, "symptoms": "Knee pain", "diagnosis": "OA", "status": "Finalized"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert fin.status_code == 200
    assert fin.json()["status"] == "Finalized"

    q_after_fin = await client.get(
        f"/api/v1/queue?date={today_ist}",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert q_after_fin.status_code == 200
    matched = next(e for e in q_after_fin.json()["items"] if e["id"] == queue_id)
    assert matched["status"] == "Completed"

    logs = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "queue",
                AuditLog.entity_id == queue_id,
                AuditLog.action == "COMPLETE_QUEUE_ON_FINALIZE",
            )
        )
    ).scalars().all()
    assert len(logs) == 1

    # Reopen to Draft does not revert queue status
    reopen = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 2, "status": "Draft"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert reopen.status_code == 200
    q_after_reopen = await client.get(
        f"/api/v1/queue?date={today_ist}",
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    matched_reopen = next(e for e in q_after_reopen.json()["items"] if e["id"] == queue_id)
    assert matched_reopen["status"] == "Completed"

    # Re-finalizing when queue is already Completed is idempotent (no duplicate audit log)
    fin2 = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 3, "status": "Finalized"},
        headers={"Authorization": f"Bearer {ortho_token}"},
    )
    assert fin2.status_code == 200
    logs_after = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "queue",
                AuditLog.entity_id == queue_id,
                AuditLog.action == "COMPLETE_QUEUE_ON_FINALIZE",
            )
        )
    ).scalars().all()
    assert len(logs_after) == 1
