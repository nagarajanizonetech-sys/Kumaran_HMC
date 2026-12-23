import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, FollowUp
from app.services.time_utils import today_ist
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_follow_ups_overdue_derivation_and_reminders(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"91{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "FollowUp Patient",
            "dateOfBirth": "1988-01-15",
            "gender": "Female",
            "phone": phone,
            "address": "9 Park Rd, Trichy",
            "area": "KK Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    yesterday = (today_ist() - timedelta(days=1)).isoformat()
    fu = await client.post(
        "/api/v1/follow-ups",
        json={
            "patientId": pid,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "date": yesterday,
            "note": "Post-op review",
        },
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert fu.status_code == 201
    fu_id = fu.json()["id"]
    # Derived as Overdue at read time
    assert fu.json()["status"] == "Overdue"

    sent = await client.patch(
        f"/api/v1/follow-ups/{fu_id}",
        json={"reminderAction": "send", "reminderStatus": "Sent"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert sent.status_code == 200
    assert sent.json()["reminderStatus"] == "Sent"

    # Past-date rejection on PATCH -> 422
    future_1 = (today_ist() + timedelta(days=3)).isoformat()
    future_2 = (today_ist() + timedelta(days=5)).isoformat()
    fu2 = await client.post(
        "/api/v1/follow-ups",
        json={
            "patientId": pid,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "date": future_1,
            "note": "Initial note",
        },
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert fu2.status_code == 201
    fu2_id = fu2.json()["id"]

    past_patch = await client.patch(
        f"/api/v1/follow-ups/{fu2_id}",
        json={"date": yesterday},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert past_patch.status_code == 422

    # Reception denied note edit & delete -> 403
    rec_note = await client.patch(
        f"/api/v1/follow-ups/{fu2_id}",
        json={"note": "Reception cannot edit"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert rec_note.status_code == 403
    rec_del = await client.delete(
        f"/api/v1/follow-ups/{fu2_id}",
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert rec_del.status_code == 403

    # Doctor edits date & note -> Rescheduled + Not sent + audit log
    doc_patch = await client.patch(
        f"/api/v1/follow-ups/{fu2_id}",
        json={"date": future_2, "note": "Updated note", "status": "Rescheduled", "reminderStatus": "Not sent"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert doc_patch.status_code == 200
    assert doc_patch.json()["date"] == future_2
    assert doc_patch.json()["note"] == "Updated note"
    assert doc_patch.json()["status"] == "Rescheduled"

    # Completed follow-up rejects date change -> 409 INVALID_TRANSITION, allows note edit
    comp = await client.patch(
        f"/api/v1/follow-ups/{fu2_id}",
        json={"status": "Completed"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert comp.status_code == 200
    comp_date_err = await client.patch(
        f"/api/v1/follow-ups/{fu2_id}",
        json={"date": future_1},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert comp_date_err.status_code == 409
    assert comp_date_err.json()["code"] == "INVALID_TRANSITION"
    comp_note_ok = await client.patch(
        f"/api/v1/follow-ups/{fu2_id}",
        json={"note": "Completed note"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert comp_note_ok.status_code == 200
    assert comp_note_ok.json()["note"] == "Completed note"

    # Doctor soft deletes -> 204, hidden from GET /follow-ups, deleted_at set, audit log written
    del_res = await client.delete(
        f"/api/v1/follow-ups/{fu2_id}",
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert del_res.status_code == 204

    lst_after = await client.get("/api/v1/follow-ups", headers={"Authorization": f"Bearer {doc_token}"})
    assert all(item["id"] != fu2_id for item in lst_after.json()["items"])

    db_fu = await db_session.scalar(select(FollowUp).where(FollowUp.id == fu2_id))
    assert db_fu is not None and db_fu.deleted_at is not None and db_fu.deleted_by is not None

    audit_actions = (
        await db_session.scalars(
            select(AuditLog.action).where(AuditLog.entity_type == "follow_up", AuditLog.entity_id == fu2_id)
        )
    ).all()
    assert "UPDATE_FOLLOW_UP" in audit_actions
    assert "DELETE_FOLLOW_UP" in audit_actions


@pytest.mark.asyncio
async def test_catalog_and_body_region_templates(client, db_session):
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    admin_token = await _make_user_and_token(client, db_session, role="admin")

    c1 = await client.post(
        "/api/v1/catalog/charges",
        json={"name": "PRP Knee Injection", "category": "Injection", "price": 4500, "unit": "per knee", "department": "orthopaedics"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert c1.status_code == 201
    cid = c1.json()["id"]

    lst = await client.get("/api/v1/catalog/charges", headers={"Authorization": f"Bearer {doc_token}"})
    assert lst.status_code == 200
    assert any(item["id"] == cid for item in lst.json())

    # PUT /templates/body-regions is admin-only
    t_doc_put = await client.put(
        "/api/v1/templates/body-regions",
        json=[{"region": "Knee", "fields": ["ROM", "Stability"], "medications": []}],
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert t_doc_put.status_code == 403

    t_put = await client.put(
        "/api/v1/templates/body-regions",
        json=[{"region": "Knee", "fields": ["ROM", "Stability"], "medications": []}],
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert t_put.status_code == 200
    t_get = await client.get("/api/v1/templates/body-regions", headers={"Authorization": f"Bearer {doc_token}"})
    assert t_get.status_code == 200
    assert t_get.json()[0]["region"] == "Knee"
