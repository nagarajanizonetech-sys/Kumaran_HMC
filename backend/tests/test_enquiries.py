import pytest

from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_public_enquiry_honeypot_and_reception_management(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")

    # Honeypot filled -> does not persist
    spam = await client.post(
        "/api/v1/public/enquiries",
        json={"name": "Bot", "phone": "9876543210", "website": "http://spam.example"},
    )
    assert spam.status_code == 201
    assert spam.json()["id"] == "ENQ-0000"

    # Real enquiry
    real = await client.post(
        "/api/v1/public/enquiries",
        json={
            "name": "Karthik R",
            "phone": "9876543210",
            "concern": "Joint Replacement",
            "message": "Need knee consultation next week",
        },
    )
    assert real.status_code == 201
    enq_id = real.json()["id"]
    assert enq_id.startswith("ENQ-")

    # Reception lists and updates status
    lst = await client.get("/api/v1/enquiries", headers={"Authorization": f"Bearer {rec_token}"})
    assert lst.status_code == 200
    assert any(e["id"] == enq_id for e in lst.json()["items"])

    upd = await client.patch(
        f"/api/v1/enquiries/{enq_id}",
        json={"status": "Contacted"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "Contacted"
