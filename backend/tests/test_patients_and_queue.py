import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.auth import DepartmentModel, User
from app.models.clinic import Invoice, Visit


async def _make_user_and_token(client, db_session, *, role: str, department: str | None = None) -> str:
    if department:
        dept = await db_session.scalar(select(DepartmentModel).where(DepartmentModel.id == department))
        if dept is None:
            db_session.add(DepartmentModel(id=department, name=department.title(), is_active=(department == "orthopaedics")))
            await db_session.flush()

    email = f"{role}-{uuid.uuid4().hex[:8]}@orthonova.in"
    user = User(
        id=f"USR-{uuid.uuid4().hex[:10].upper()}",
        email=email,
        display_name="Dr. M. John" if role == "orthopaedics" else "Reception Desk",
        role=role,
        department=department,
        password_hash=hash_password("Password@123"),
        is_active=True,
        must_change_password=False,
    )
    db_session.add(user)
    await db_session.commit()

    res = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password@123"})
    assert res.status_code == 200
    return res.json()["accessToken"]


@pytest.mark.asyncio
async def test_patient_duplicate_and_force(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"98{uuid.uuid4().int % 100000000:08d}"
    payload = {
        "fullName": "Aarav Mehta",
        "dateOfBirth": "1993-06-14",
        "gender": "Male",
        "phone": phone,
        "address": "12 Lakeview Road, Trichy",
        "area": "Thillai Nagar",
        "department": "orthopaedics",
    }

    # Doctor cannot create patient
    denied = await client.post("/api/v1/patients", json=payload, headers={"Authorization": f"Bearer {doc_token}"})
    assert denied.status_code == 403

    r1 = await client.post("/api/v1/patients", json=payload, headers={"Authorization": f"Bearer {rec_token}"})
    assert r1.status_code == 201
    p1_id = r1.json()["id"]
    assert p1_id.startswith("UHID-")

    # Duplicate phone + name -> 409 POSSIBLE_DUPLICATE
    dup = await client.post("/api/v1/patients", json=payload, headers={"Authorization": f"Bearer {rec_token}"})
    assert dup.status_code == 409
    assert dup.json()["code"] == "POSSIBLE_DUPLICATE"
    assert dup.json()["details"]["existingPatient"]["id"] == p1_id

    # ?force=true bypasses duplicate check
    forced = await client.post("/api/v1/patients?force=true", json=payload, headers={"Authorization": f"Bearer {rec_token}"})
    assert forced.status_code == 201
    assert forced.json()["id"] != p1_id


@pytest.mark.asyncio
async def test_queue_creates_visit_and_invoice_atomically_and_fee_snapshot(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")

    # Set orthopaedics fee to 950
    fee_res = await client.put(
        "/api/v1/settings/fees/orthopaedics",
        json={"amount": 950, "currency": "INR"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert fee_res.status_code == 200
    assert fee_res.json()["orthopaedics"] == 950.0

    phone = f"97{uuid.uuid4().int % 100000000:08d}"
    p_res = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Mira Shah",
            "dateOfBirth": "1987-11-03",
            "gender": "Female",
            "phone": phone,
            "address": "8 Cedar Avenue, Trichy",
            "area": "Anna Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    patient_id = p_res.json()["id"]

    q_res = await client.post(
        "/api/v1/queue",
        json={
            "patientId": patient_id,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "visitType": "New",
            "vitals": {"bloodPressure": "120/80", "pulse": "72"},
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert q_res.status_code == 201
    q_data = q_res.json()
    assert q_data["token"].startswith("O-")
    assert q_data["visitId"].startswith("VIS-")
    assert q_data["status"] == "Waiting"
    assert q_data["paymentStatus"] == "Due"

    # Verify visit & invoice exist in DB with fee snapshot 950
    visit = await db_session.scalar(select(Visit).where(Visit.id == q_data["visitId"]))
    invoice = await db_session.scalar(select(Invoice).where(Invoice.visit_id == q_data["visitId"]))
    assert visit is not None
    assert visit.status == "Draft"
    assert invoice is not None
    assert float(invoice.consultation_fee) == 950.0

    # Changing fee later does NOT alter old invoice
    await client.put(
        "/api/v1/settings/fees/orthopaedics",
        json={"amount": 1200, "currency": "INR"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    await db_session.refresh(invoice)
    assert float(invoice.consultation_fee) == 950.0

    # Duplicate active queue entry same patient+dept+day -> 409
    dup_q = await client.post(
        "/api/v1/queue",
        json={
            "patientId": patient_id,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "visitType": "New",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert dup_q.status_code == 409

    # State machine: Waiting -> Completed directly fails (409 INVALID_TRANSITION)
    bad_trans = await client.patch(
        f"/api/v1/queue/{q_data['id']}",
        json={"status": "Completed"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert bad_trans.status_code == 409
    assert bad_trans.json()["code"] == "INVALID_TRANSITION"

    # Waiting -> Consulting -> Completed succeeds
    c1 = await client.patch(
        f"/api/v1/queue/{q_data['id']}",
        json={"status": "Consulting"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert c1.status_code == 200
    assert c1.json()["status"] == "Consulting"

    c2 = await client.patch(
        f"/api/v1/queue/{q_data['id']}",
        json={"status": "Completed"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert c2.status_code == 200
    assert c2.json()["status"] == "Completed"


@pytest.mark.asyncio
async def test_concurrent_token_and_invoice_generation(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")

    # Create 5 patients
    patient_ids = []
    for i in range(5):
        phone = f"96{uuid.uuid4().int % 100000000:08d}"
        res = await client.post(
            "/api/v1/patients",
            json={
                "fullName": f"Concurrent Patient {i}",
                "dateOfBirth": "1990-01-01",
                "gender": "Other",
                "phone": phone,
                "address": "10 Main Street, Trichy",
                "area": "Woraiyur",
                "department": "orthopaedics",
            },
            headers={"Authorization": f"Bearer {rec_token}"},
        )
        assert res.status_code == 201
        patient_ids.append(res.json()["id"])

    # Concurrently enqueue all 5
    responses = await asyncio.gather(
        *[
            client.post(
                "/api/v1/queue",
                json={
                    "patientId": pid,
                    "department": "orthopaedics",
                    "doctor": "Dr. M. John",
                    "visitType": "Walk-in",
                },
                headers={"Authorization": f"Bearer {rec_token}"},
            )
            for pid in patient_ids
        ]
    )
    tokens = [r.json()["token"] for r in responses]
    visit_ids = [r.json()["visitId"] for r in responses]
    assert all(r.status_code == 201 for r in responses)
    assert len(set(tokens)) == 5
    assert len(set(visit_ids)) == 5

    # Verify gapless invoice numbers
    invs = (await db_session.scalars(select(Invoice).where(Invoice.visit_id.in_(visit_ids)))).all()
    inv_nums = sorted(int(inv.id.split("-")[1]) for inv in invs)
    assert len(inv_nums) == 5
    assert inv_nums == list(range(inv_nums[0], inv_nums[0] + 5))
