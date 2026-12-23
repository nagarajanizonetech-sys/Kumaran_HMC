import uuid

import pytest

from app.services.time_utils import today_ist
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_report_summary_ist_aggregations(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    today = today_ist().isoformat()

    # Baseline
    base = await client.get(
        f"/api/v1/reports/summary?from={today}&to={today}",
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert base.status_code == 200
    base_data = base.json()

    # Create patient + queue + visit charge + payment
    phone = f"90{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Report Patient",
            "dateOfBirth": "1980-02-02",
            "gender": "Male",
            "phone": phone,
            "address": "50 Trichy Rd",
            "area": "Cantonment",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    await client.put(
        "/api/v1/settings/fees/orthopaedics",
        json={"amount": 900, "currency": "INR"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    q = await client.post(
        "/api/v1/queue",
        json={"patientId": pid, "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    visit_id = q.json()["visitId"]

    invs = await client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {rec_token}"})
    inv_id = next(i["id"] for i in invs.json()["items"] if i["visitId"] == visit_id)
    await client.post(
        f"/api/v1/invoices/{inv_id}/charges",
        json={"description": "X-Ray", "amount": 500},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    await client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": 1000, "method": "Cash"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )

    after = await client.get(
        f"/api/v1/reports/summary?from={today}&to={today}&department=orthopaedics",
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert after.status_code == 200
    data = after.json()
    assert data["from"] == today
    assert data["to"] == today
    assert data["registrations"] >= base_data["registrations"] + 1
    assert data["daily"][0]["collections"] >= base_data["daily"][0]["collections"] + 1000.0
    assert data["paymentMethods"]["Cash"] >= base_data["paymentMethods"].get("Cash", 0) + 1000.0
    assert data["outstandingBalance"] >= base_data["outstandingBalance"] + 400.0
    assert data["procedureRevenue"] == 0.0
    assert data["totalBillings"] >= base_data["totalBillings"] + 1400.0
    assert len(data["daily"]) == 1
    assert len(data["hourly"]) == 9
