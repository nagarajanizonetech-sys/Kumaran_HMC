from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog
from app.services.bmi import calculate_bmi, compute_age_years, get_bmi_category
from tests.test_patients_and_queue import _make_user_and_token


def test_bmi_pure_calculation_fixtures():
    assert calculate_bmi("170", "70") == 24.2
    assert calculate_bmi("160", "50") == 19.5
    assert calculate_bmi("150", "100") == 44.4
    # Decimals, unit suffixes, and trimming
    assert calculate_bmi(" 170 cm ", " 70 kg ") == 24.2
    assert calculate_bmi("1.70 m", "70") == 24.2
    assert calculate_bmi("168.5", "64.5") == 22.7
    # Half-up rounding on exact x.x5 boundary: 48.256 / 1.6^2 = 18.85 -> 18.9
    assert calculate_bmi("160", "48.256") == 18.9
    # Invalid, blank, zero, negative, text, out-of-range
    assert calculate_bmi("", "70") is None
    assert calculate_bmi("170", "") is None
    assert calculate_bmi(None, "70") is None
    assert calculate_bmi("0", "70") is None
    assert calculate_bmi("170", "0") is None
    assert calculate_bmi("-170", "70") is None
    assert calculate_bmi("170", "-70") is None
    assert calculate_bmi("abc", "70") is None
    assert calculate_bmi("NaN", "70") is None
    assert calculate_bmi("Infinity", "70") is None
    assert calculate_bmi("29.9", "70") is None
    assert calculate_bmi("250.1", "70") is None
    assert calculate_bmi("170", "0.9") is None
    assert calculate_bmi("170", "400.1") is None


def test_bmi_categories_and_age_rules():
    # Asia-Pacific
    assert get_bmi_category(18.4, 30, "asia_pacific") == "Underweight"
    assert get_bmi_category(18.5, 30, "asia_pacific") == "Normal"
    assert get_bmi_category(22.9, 30, "asia_pacific") == "Normal"
    assert get_bmi_category(23.0, 30, "asia_pacific") == "Overweight"
    assert get_bmi_category(24.9, 30, "asia_pacific") == "Overweight"
    assert get_bmi_category(25.0, 30, "asia_pacific") == "Obese"
    # WHO
    assert get_bmi_category(24.2, 30, "who") == "Normal"
    assert get_bmi_category(25.0, 30, "who") == "Overweight"
    assert get_bmi_category(29.9, 30, "who") == "Overweight"
    assert get_bmi_category(30.0, 30, "who") == "Obese"
    # Child or unknown age -> None
    assert get_bmi_category(24.2, 17, "asia_pacific") is None
    assert get_bmi_category(24.2, None, "who") is None
    assert get_bmi_category(None, 30, "asia_pacific") is None
    # Age at visit date
    assert compute_age_years(date(2008, 12, 23), datetime(2026, 12, 22, 10, 0, tzinfo=UTC)) == 17
    assert compute_age_years(date(2008, 12, 22), datetime(2026, 12, 22, 10, 0, tzinfo=UTC)) == 18


@pytest.mark.asyncio
async def test_bmi_endpoints_sync_audit_and_scheme_permissions(
    client: AsyncClient,
    db_session: AsyncSession,
):
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    adm_token = await _make_user_and_token(client, db_session, role="admin")
    doc_h = {"Authorization": f"Bearer {doc_token}"}
    rec_h = {"Authorization": f"Bearer {rec_token}"}
    adm_h = {"Authorization": f"Bearer {adm_token}"}

    # 1. Scheme permissions & default asia_pacific
    r_get = await client.get("/api/v1/settings/bmi-scheme", headers=rec_h)
    assert r_get.status_code == 200
    assert r_get.json()["scheme"] == "asia_pacific"
    assert (await client.get("/api/v1/settings/bmi-scheme", headers=doc_h)).status_code == 200
    assert (await client.put("/api/v1/settings/bmi-scheme", json={"scheme": "who"}, headers=rec_h)).status_code == 403
    assert (await client.put("/api/v1/settings/bmi-scheme", json={"scheme": "who"}, headers=doc_h)).status_code == 403

    # 2. Adult patient -> POST /queue ignores client bmi and computes 24.2 (Overweight under asia_pacific)
    adult = (
        await client.post(
            "/api/v1/patients",
            json={
                "fullName": "BMI Adult",
                "phone": "9811122233",
                "dateOfBirth": "1990-01-01",
                "gender": "Male",
                "address": "10 Main Rd",
                "area": "Woraiyur",
                "department": "orthopaedics",
            },
            headers=rec_h,
        )
    ).json()

    q_res = await client.post(
        "/api/v1/queue",
        json={
            "patientId": adult["id"],
            "department": "orthopaedics",
            "doctor": "Dr. M. John",
            "visitType": "New",
            "vitals": {
                "bloodPressure": "120/80",
                "pulse": "72",
                "temperature": "36.8",
                "height": "170",
                "weight": "70",
                "oxygenSaturation": "98%",
                "bmi": 99.9,
            },
        },
        headers=rec_h,
    )
    assert q_res.status_code == 201
    q_data = q_res.json()
    assert q_data["vitals"]["bmi"] == 24.2
    assert q_data["vitals"]["bmiCategory"] == "Overweight"
    visit_id = q_data["visitId"]

    # Visit GET matches
    v_get = (await client.get(f"/api/v1/visits/{visit_id}/consultation", headers=doc_h)).json()
    assert v_get["vitals"]["bmi"] == 24.2
    assert v_get["vitals"]["bmiCategory"] == "Overweight"

    # Admin switches scheme to WHO -> 24.2 becomes Normal without mutating stored vitals
    r_put_scheme = await client.put("/api/v1/settings/bmi-scheme", json={"scheme": "who"}, headers=adm_h)
    assert r_put_scheme.status_code == 200
    assert r_put_scheme.json()["scheme"] == "who"
    v_get_who = (await client.get(f"/api/v1/visits/{visit_id}/consultation", headers=doc_h)).json()
    assert v_get_who["vitals"]["bmiCategory"] == "Normal"

    # Switch back to asia_pacific
    await client.put("/api/v1/settings/bmi-scheme", json={"scheme": "asia_pacific"}, headers=adm_h)

    # 3. PATCH /queue/{id} clears weight -> bmi becomes null, synced to visit
    q_patch = await client.patch(
        f"/api/v1/queue/{q_data['id']}",
        json={"vitals": {"bloodPressure": "120/80", "pulse": "72", "temperature": "36.8", "height": "170", "weight": "", "oxygenSaturation": "98%"}},
        headers=rec_h,
    )
    assert q_patch.status_code == 200
    assert q_patch.json()["vitals"]["bmi"] is None
    assert q_patch.json()["vitals"]["bmiCategory"] is None

    # 4. PATCH /visits/{id}/vitals updates visit + queue + audit log diff
    v_patch = await client.patch(
        f"/api/v1/visits/{visit_id}/vitals",
        json={"bloodPressure": "120/80", "pulse": "72", "temperature": "36.8", "height": "160", "weight": "50", "oxygenSaturation": "99%", "bmi": 12.3},
        headers=doc_h,
    )
    assert v_patch.status_code == 200
    assert v_patch.json()["bmi"] == 19.5
    assert v_patch.json()["bmiCategory"] == "Normal"

    q_list = (await client.get("/api/v1/queue", headers=rec_h)).json()["items"]
    matched_q = next(item for item in q_list if item["id"] == q_data["id"])
    assert matched_q["vitals"]["bmi"] == 19.5

    # 5. PUT consultation updates vitals -> ignores client bmi, syncs queue
    cons = (await client.get(f"/api/v1/visits/{visit_id}/consultation", headers=doc_h)).json()
    c_put = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={
            "version": cons["version"],
            "vitals": {"bloodPressure": "120/80", "pulse": "72", "temperature": "36.8", "height": "150", "weight": "100", "oxygenSaturation": "98%", "bmi": 10.0},
            "symptoms": "Knee pain",
        },
        headers=doc_h,
    )
    assert c_put.status_code == 200
    assert c_put.json()["vitals"]["bmi"] == 44.4
    assert c_put.json()["vitals"]["bmiCategory"] == "Obese"

    q_list2 = (await client.get("/api/v1/queue", headers=rec_h)).json()["items"]
    matched_q2 = next(item for item in q_list2 if item["id"] == q_data["id"])
    assert matched_q2["vitals"]["bmi"] == 44.4

    # Audit log includes bmi in diff
    audit_rows = (
        await db_session.scalars(
            select(AuditLog).where(AuditLog.entity_id == visit_id, AuditLog.action == "UPDATE_VITALS")
        )
    ).all()
    assert len(audit_rows) >= 1
    assert audit_rows[-1].after_data["bmi"] == 19.5
    assert audit_rows[-1].before_data["bmi"] is None

    # 6. Child patient (< 18) -> bmi calculated, bmiCategory is null
    child = (
        await client.post(
            "/api/v1/patients",
            json={
                "fullName": "BMI Child",
                "phone": "9811122244",
                "dateOfBirth": "2016-05-01",
                "gender": "Female",
                "address": "11 Main Rd",
                "area": "Woraiyur",
                "department": "orthopaedics",
            },
            headers=rec_h,
        )
    ).json()
    cq = (
        await client.post(
            "/api/v1/queue",
            json={
                "patientId": child["id"],
                "department": "orthopaedics",
                "doctor": "Dr. M. John",
                "visitType": "New",
                "vitals": {"bloodPressure": "", "pulse": "", "temperature": "", "height": "140", "weight": "35", "oxygenSaturation": ""},
            },
            headers=rec_h,
        )
    ).json()
    assert cq["vitals"]["bmi"] == 17.9
    assert cq["vitals"]["bmiCategory"] is None

    # 7. Reports still return 200
    rep = await client.get("/api/v1/reports/summary?from=2026-01-01&to=2026-12-31", headers=rec_h)
    assert rep.status_code == 200
