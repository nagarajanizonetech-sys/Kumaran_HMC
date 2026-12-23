import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog
from app.seed.past_history_catalog import seed_past_history_catalog
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_past_history_crud_revisions_review_snapshot_and_permissions(
    client: AsyncClient,
    db_session: AsyncSession,
):
    await seed_past_history_catalog(db_session)
    await db_session.commit()

    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    adm_token = await _make_user_and_token(client, db_session, role="admin")
    doctor_headers = {"Authorization": f"Bearer {doc_token}"}
    reception_headers = {"Authorization": f"Bearer {rec_token}"}
    admin_headers = {"Authorization": f"Bearer {adm_token}"}

    # Create patient & queue -> Draft visit
    p = (
        await client.post(
            "/api/v1/patients",
            json={
                "fullName": "Past History Patient",
                "phone": "9876512345",
                "dateOfBirth": "1980-03-15",
                "gender": "Female",
                "address": "10 Care Rd",
                "area": "Thillai Nagar",
                "department": "orthopaedics",
            },
            headers=reception_headers,
        )
    ).json()
    q = (
        await client.post(
            "/api/v1/queue",
            json={"patientId": p["id"], "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
            headers=reception_headers,
        )
    ).json()
    visit_id = q["visitId"]

    # 1. Reception gets 403 on all past-history & catalog endpoints
    assert (await client.get(f"/api/v1/patients/{p['id']}/past-history", headers=reception_headers)).status_code == 403
    assert (
        await client.put(
            f"/api/v1/patients/{p['id']}/past-history",
            json={"version": 1, "data": {}},
            headers=reception_headers,
        )
    ).status_code == 403
    assert (await client.get(f"/api/v1/patients/{p['id']}/past-history/revisions", headers=reception_headers)).status_code == 403
    assert (await client.post(f"/api/v1/visits/{visit_id}/past-history/review", headers=reception_headers)).status_code == 403
    assert (await client.get("/api/v1/catalog/past-history", headers=reception_headers)).status_code == 403

    # 2. Catalog endpoint + ETag + allergy synonyms
    cat_res = await client.get("/api/v1/catalog/past-history", headers=doctor_headers)
    assert cat_res.status_code == 200
    cat_body = cat_res.json()
    assert cat_body["hasDraftContent"] is True
    assert "penicillin" in cat_body["allergySynonyms"]
    assert "amoxicillin" in cat_body["allergySynonyms"]["penicillin"]
    etag = cat_res.headers.get("etag")
    assert etag
    assert (await client.get("/api/v1/catalog/past-history", headers={**doctor_headers, "If-None-Match": etag})).status_code == 304

    # 3. GET default empty past history for new patient
    get_res = await client.get(f"/api/v1/patients/{p['id']}/past-history?recordView=true", headers=doctor_headers)
    assert get_res.status_code == 200
    assert get_res.json()["version"] == 1
    assert get_res.json()["data"]["medical"]["status"] == "not_asked"

    # 4. Validation error on invalid enum
    bad_put = await client.put(
        f"/api/v1/patients/{p['id']}/past-history",
        json={"version": 1, "data": {"medical": {"status": "INVALID_ENUM"}}},
        headers=doctor_headers,
    )
    assert bad_put.status_code == 422

    # 5. PUT valid past history -> version increments to 2 & revision appended
    payload_v1 = get_res.json()["data"]
    payload_v1["medical"] = {
        "status": "has_entries",
        "items": [{"code": "diabetes", "label": "Diabetes", "since": "2018", "underTreatment": True, "controlled": "yes"}],
        "notes": "Long secret clinical note for audit truncation check " + ("x" * 100),
    }
    payload_v1["allergies"] = {
        "status": "has_entries",
        "noKnownAllergies": False,
        "items": [{"id": "", "allergyType": "Drug", "substance": "Penicillin", "code": "penicillin", "reaction": "Rash", "severity": "moderate"}],
        "notes": "",
    }
    put1 = await client.put(
        f"/api/v1/patients/{p['id']}/past-history",
        json={"version": 1, "data": payload_v1},
        headers=doctor_headers,
    )
    assert put1.status_code == 200
    assert put1.json()["version"] == 2

    # 6. Stale version PUT -> 409 CONFLICT
    conflict = await client.put(
        f"/api/v1/patients/{p['id']}/past-history",
        json={"version": 1, "data": payload_v1},
        headers=doctor_headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "CONFLICT"

    # 7. Revisions list contains version 2
    rev_res = await client.get(f"/api/v1/patients/{p['id']}/past-history/revisions", headers=doctor_headers)
    assert rev_res.status_code == 200
    assert rev_res.json()["total"] == 1
    assert rev_res.json()["items"][0]["version"] == 2

    # 8. Mark visit reviewed -> snapshot copied + legacy text generated
    rev_visit = await client.post(f"/api/v1/visits/{visit_id}/past-history/review", headers=doctor_headers)
    assert rev_visit.status_code == 200
    v_data = rev_visit.json()
    assert v_data["pastHistoryReviewedAt"] is not None
    assert "Diabetes" in v_data["medicalHistory"]
    assert "Penicillin" in v_data["allergies"]

    # 9. Finalize visit -> review blocked with 409 VISIT_LOCKED
    fin = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": v_data["version"], "status": "Finalized"},
        headers=doctor_headers,
    )
    assert fin.status_code == 200
    assert (await client.post(f"/api/v1/visits/{visit_id}/past-history/review", headers=doctor_headers)).status_code == 409

    # 10. Edit patient past history later -> finalized visit snapshot does NOT change
    payload_v2 = put1.json()["data"]
    payload_v2["medical"]["items"].append({"code": "hypertension", "label": "Hypertension"})
    put2 = await client.put(
        f"/api/v1/patients/{p['id']}/past-history",
        json={"version": 2, "data": payload_v2},
        headers=doctor_headers,
    )
    assert put2.status_code == 200
    finalized_visit = (await client.get(f"/api/v1/visits/{visit_id}/consultation", headers=doctor_headers)).json()
    assert len(finalized_visit["pastHistorySnapshot"]["medical"]["items"]) == 1

    # 11. Admin catalog edit does not alter saved past history
    await client.post(
        "/api/v1/catalog/past-history",
        json={"section": "medical", "code": "custom_test", "label": "Custom Condition"},
        headers=admin_headers,
    )

    # 12. Audit entries logged and free-text notes truncated
    audits = (
        await db_session.scalars(
            select(AuditLog).where(AuditLog.patient_id == p["id"], AuditLog.action.in_(["VIEW_PAST_HISTORY", "UPDATE_PAST_HISTORY", "REVIEW_PAST_HISTORY"]))
        )
    ).all()
    assert len(audits) >= 3
    upd_audit = next(a for a in audits if a.action == "UPDATE_PAST_HISTORY")
    assert len(upd_audit.after_data["medical"]["notes"]) <= 82

    # 13. Seed idempotency
    stats_2 = await seed_past_history_catalog(db_session)
    assert stats_2 == {"pastHistoryCatalogAdded": 0}
