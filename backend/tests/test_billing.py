import uuid

import pytest

from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_billing_payments_idempotency_charge_locked_void_and_refund(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    await client.put(
        "/api/v1/settings/fees/orthopaedics",
        json={"amount": 900, "currency": "INR"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )

    phone = f"93{uuid.uuid4().int % 100000000:08d}"
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Billing Patient",
            "dateOfBirth": "1982-09-12",
            "gender": "Female",
            "phone": phone,
            "address": "33 Anna Nagar, Trichy",
            "area": "Anna Nagar",
            "department": "orthopaedics",
        },
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    pid = p.json()["id"]

    q = await client.post(
        "/api/v1/queue",
        json={"patientId": pid, "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    visit_id = q.json()["visitId"]

    invs = await client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {rec_token}"})
    assert invs.status_code == 200
    inv = next(i for i in invs.json()["items"] if i["visitId"] == visit_id)
    inv_id = inv["id"]

    # Reception adds invoice charge (600) -> total becomes 1500
    add_chg = await client.post(
        f"/api/v1/invoices/{inv_id}/charges",
        json={"description": "Dressing Pack", "amount": 600},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert add_chg.status_code == 201
    charge_id = add_chg.json()["id"]

    invs2 = await client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {rec_token}"})
    inv = next(i for i in invs2.json()["items"] if i["visitId"] == visit_id)
    assert inv["total"] == 1500.0
    assert inv["balance"] == 1500.0
    assert inv["status"] == "Due"

    # Doctor cannot record payment -> 403
    doc_pay = await client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": 500, "method": "Cash"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert doc_pay.status_code == 403

    # Idempotent payment of 1200
    idem_key = f"idem-{uuid.uuid4().hex}"
    pay1 = await client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": 1200, "method": "UPI", "transactionReference": "UTR123"},
        headers={"Authorization": f"Bearer {rec_token}", "Idempotency-Key": idem_key},
    )
    assert pay1.status_code == 201
    pay_id = pay1.json()["id"]

    # Replay same key + same body -> returns original response without double-charging
    pay_replay = await client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": 1200, "method": "UPI", "transactionReference": "UTR123"},
        headers={"Authorization": f"Bearer {rec_token}", "Idempotency-Key": idem_key},
    )
    assert pay_replay.status_code == 201
    assert pay_replay.json()["id"] == pay_id

    # Same key + different body -> 422 IDEMPOTENCY_CONFLICT
    pay_mismatch = await client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": 1000, "method": "Cash"},
        headers={"Authorization": f"Bearer {rec_token}", "Idempotency-Key": idem_key},
    )
    assert pay_mismatch.status_code == 422
    assert pay_mismatch.json()["code"] == "IDEMPOTENCY_CONFLICT"

    # Deleting charge that would drop total (900) below paid (1200) -> 409 CHARGE_LOCKED
    del_locked = await client.delete(
        f"/api/v1/invoices/{inv_id}/charges/{charge_id}",
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert del_locked.status_code == 409
    assert del_locked.json()["code"] == "CHARGE_LOCKED"

    # Refund 200 -> net paid becomes 1000, balance 500
    ref = await client.post(
        f"/api/v1/invoices/{inv_id}/refunds",
        json={"amount": 200, "reason": "Overpayment adjustment", "method": "Cash"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert ref.status_code == 201

    invs2 = await client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {rec_token}"})
    inv2 = next(i for i in invs2.json()["items"] if i["id"] == inv_id)
    assert inv2["paid"] == 1000.0
    assert inv2["balance"] == 500.0
    assert inv2["status"] == "Partial"

    # Void payment -> excluded from payments array
    void_res = await client.delete(
        f"/api/v1/invoices/{inv_id}/payments/{pay_id}",
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert void_res.status_code == 204
    invs3 = await client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {rec_token}"})
    inv3 = next(i for i in invs3.json()["items"] if i["id"] == inv_id)
    assert inv3["payments"] == []
