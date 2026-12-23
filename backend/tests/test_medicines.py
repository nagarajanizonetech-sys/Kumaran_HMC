import uuid

import pytest
from sqlalchemy import select

from app.models import AuditLog, MedicineCatalogItem
from app.services.default_medicines import get_default_medicines
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_medicine_catalog_crud_search_permissions_and_snapshot(client, db_session):
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")

    # Reception denied on GET and POST -> 403
    rec_get = await client.get("/api/v1/catalog/medicines", headers={"Authorization": f"Bearer {rec_token}"})
    assert rec_get.status_code == 403

    # Doctor allowed on GET -> 200
    doc_get = await client.get("/api/v1/catalog/medicines", headers={"Authorization": f"Bearer {doc_token}"})
    assert doc_get.status_code == 200
    assert "items" in doc_get.json()
    rec_post = await client.post(
        "/api/v1/catalog/medicines",
        json={"name": "Tab. Test", "strength": "10mg", "form": "Tablet"},
        headers={"Authorization": f"Bearer {rec_token}"},
    )
    assert rec_post.status_code == 403

    # Create medicine as doctor -> 201
    med_name = f"Tab. OrthoTest-{uuid.uuid4().hex[:6]}"
    c1 = await client.post(
        "/api/v1/catalog/medicines",
        json={
            "name": med_name,
            "strength": "500mg",
            "form": "Tablet",
            "defaultDosage": "1 Tab",
            "defaultRoute": "Oral",
            "defaultFrequency": "Twice daily (BD)",
            "defaultDuration": "5 Days",
            "defaultInstructions": "After meals",
        },
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert c1.status_code == 201
    med_id = c1.json()["id"]
    assert med_id.startswith("MED-")

    # Duplicate name+strength (case-insensitive) -> 409 DUPLICATE_MEDICINE
    dup = await client.post(
        "/api/v1/catalog/medicines",
        json={"name": med_name.lower(), "strength": "500MG", "form": "Tablet"},
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_MEDICINE"

    # Search
    search = await client.get(
        f"/api/v1/catalog/medicines?query={med_name}&activeOnly=true",
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert search.status_code == 200
    assert any(item["id"] == med_id for item in search.json()["items"])

    # Update
    upd = await client.put(
        f"/api/v1/catalog/medicines/{med_id}",
        json={
            "name": med_name,
            "strength": "500mg",
            "form": "Tablet",
            "defaultDosage": "1 Tab",
            "defaultRoute": "Oral",
            "defaultFrequency": "Once daily (OD)",
            "defaultDuration": "7 Days",
            "defaultInstructions": "After breakfast",
            "isActive": True,
        },
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert upd.status_code == 200
    assert upd.json()["defaultFrequency"] == "Once daily (OD)"

    # Save prescription snapshot using this medicine, then soft delete medicine -> prescription unchanged
    p = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Med Snapshot Patient",
            "dateOfBirth": "1990-05-10",
            "gender": "Male",
            "phone": f"95{uuid.uuid4().int % 100000000:08d}",
            "address": "12 Trichy Rd",
            "area": "Thillai Nagar",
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

    save_rx = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={
            "version": 1,
            "prescription": [
                {
                    "id": "RX-TEST-1",
                    "medicineName": med_name,
                    "strength": "500mg",
                    "dosage": "1 Tab",
                    "route": "Oral",
                    "frequency": "Once daily (OD)",
                    "duration": "7 Days",
                    "instructions": "After breakfast",
                }
            ],
        },
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert save_rx.status_code == 200

    # Soft delete medicine -> 204
    dele = await client.delete(
        f"/api/v1/catalog/medicines/{med_id}",
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert dele.status_code == 204

    # Excluded from GET /catalog/medicines, but soft-deleted row kept in DB
    after_list = await client.get(
        f"/api/v1/catalog/medicines?query={med_name}",
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert all(item["id"] != med_id for item in after_list.json()["items"])
    db_med = await db_session.scalar(select(MedicineCatalogItem).where(MedicineCatalogItem.id == med_id))
    assert db_med is not None and db_med.deleted_at is not None

    # Saved prescription is completely unchanged
    visit_after = await client.get(
        f"/api/v1/visits/{visit_id}/consultation",
        headers={"Authorization": f"Bearer {doc_token}"},
    )
    assert visit_after.status_code == 200
    assert visit_after.json()["prescription"][0]["medicineName"] == med_name

    # Audit entries written
    actions = (
        await db_session.scalars(
            select(AuditLog.action).where(AuditLog.entity_type == "medicine_catalog", AuditLog.entity_id == med_id)
        )
    ).all()
    assert set(actions) >= {"CREATE_MEDICINE", "UPDATE_MEDICINE", "DELETE_MEDICINE"}

    # Default medicines deduplication sanity check
    defaults = get_default_medicines()
    assert len(defaults) >= 40
    keys = [(m["name"].lower(), m["strength"].lower()) for m in defaults]
    assert len(keys) == len(set(keys))
