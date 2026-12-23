import uuid
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_appointment_double_booking_and_state_machine(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    phone = f"95{uuid.uuid4().int % 100000000:08d}"
    p1 = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Appt Patient 1",
            "dateOfBirth": "1992-05-10",
            "gender": "Male",
            "phone": phone,
            "address": "15 West Road, Trichy",
            "area": "Thillai Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    p1_id = p1.json()["id"]

    slot = (datetime.now(UTC) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    a1 = await client.post(
        "/api/v1/appointments",
        json={
            "patientId": p1_id,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "startsAt": slot.isoformat(),
            "visitType": "New",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert a1.status_code == 201
    a1_id = a1.json()["id"]

    # Overlapping slot (within 15 min) -> 409 DOUBLE_BOOKING
    overlap = await client.post(
        "/api/v1/appointments",
        json={
            "patientId": p1_id,
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "startsAt": (slot + timedelta(minutes=10)).isoformat(),
            "visitType": "Follow-up",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert overlap.status_code == 409
    assert overlap.json()["code"] == "DOUBLE_BOOKING"

    # Invalid transition: Scheduled -> Completed directly -> 409 INVALID_TRANSITION
    bad_tr = await client.patch(
        f"/api/v1/appointments/{a1_id}",
        json={"status": "Completed"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert bad_tr.status_code == 409
    assert bad_tr.json()["code"] == "INVALID_TRANSITION"

    # Scheduled -> Checked-in (reception) -> In progress (doctor) -> Completed (doctor)
    r1 = await client.patch(
        f"/api/v1/appointments/{a1_id}",
        json={"status": "Checked-in"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "Checked-in"

    r2 = await client.patch(
        f"/api/v1/appointments/{a1_id}",
        json={"status": "In progress"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "In progress"

    r3 = await client.patch(
        f"/api/v1/appointments/{a1_id}",
        json={"status": "Completed"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "Completed"
