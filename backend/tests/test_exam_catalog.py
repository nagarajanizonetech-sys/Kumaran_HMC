import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.extras import ExamCatalogNode, InvestigationCatalogItem, InvestigationRule
from app.seed.ortho_exam_catalog import seed_ortho_exam_catalog
from app.services.investigation_suggestions import (
    CatalogItemInfo,
    RuleInfo,
    match_investigation_suggestions,
)
from tests.test_patients_and_queue import _make_user_and_token


def test_pure_suggestion_matching_and_dedup():
    catalog = {
        "IVX-103": CatalogItemInfo(
            id="IVX-103",
            name="X-ray Elbow",
            modality="X-ray",
            default_view="AP + Lateral",
            body_part_code="elbow",
        ),
        "IVX-125": CatalogItemInfo(
            id="IVX-125",
            name="Ultrasound (USG) Musculoskeletal",
            modality="Ultrasound",
            default_view="High-resolution soft tissue / tendon",
            body_part_code=None,
        ),
    }
    rules = [
        RuleInfo(
            id="IVR-1",
            condition={"region": "elbow", "problemTypes": ["fracture_suspected"]},
            investigation_id="IVX-103",
            priority="first_line",
            reason="Suspected elbow fracture or dislocation",
            sort_order=1,
        ),
        RuleInfo(
            id="IVR-2",
            condition={"region": "elbow", "problemTypes": ["pain", "swelling"]},
            investigation_id="IVX-103",
            priority="if_needed",
            reason="Evaluate elbow joint space",
            sort_order=2,
        ),
        RuleInfo(
            id="IVR-3",
            condition={"region": "elbow", "problemTypes": ["pain"], "minDurationDays": 21},
            investigation_id="IVX-125",
            priority="if_needed",
            reason="Assess persistent tendon inflammation",
            sort_order=3,
        ),
    ]

    findings = [
        {
            "id": "EXF-1",
            "regionCode": "elbow",
            "side": "Right",
            "locationCodes": ["outer"],
            "problemTypeCodes": ["fracture_suspected", "pain"],
            "details": {"onset": "gradual", "durationValue": "3", "durationUnit": "weeks"},
            "redFlag": True,
            "pathLabels": {"region": "Arm / Elbow"},
        },
        {
            "id": "EXF-2",
            "regionCode": "elbow",
            "side": "Right",
            "locationCodes": ["back"],
            "problemTypeCodes": ["swelling"],
            "details": {"onset": "gradual", "durationValue": "1", "durationUnit": "weeks"},
            "redFlag": False,
            "pathLabels": {"region": "Arm / Elbow"},
        },
    ]

    suggestions = match_investigation_suggestions(findings, rules, catalog, {"elbow": "Arm / Elbow"})
    assert len(suggestions) == 2

    xray = suggestions[0]
    assert xray["investigationId"] == "IVX-103"
    assert xray["priority"] == "first_line"
    assert xray["side"] == "Right"
    assert len(xray["reasons"]) == 2
    assert "Suspected elbow fracture or dislocation" in xray["reasons"]
    assert "Evaluate elbow joint space" in xray["reasons"]

    usg = suggestions[1]
    assert usg["investigationId"] == "IVX-125"
    assert usg["priority"] == "if_needed"


def test_unknown_region_falls_back_to_empty():
    catalog = {
        "IVX-103": CatalogItemInfo(
            id="IVX-103", name="X-ray Elbow", modality="X-ray", default_view="AP + Lateral", body_part_code="elbow"
        )
    }
    rules = [
        RuleInfo(
            id="IVR-1",
            condition={"region": "elbow", "problemTypes": ["pain"]},
            investigation_id="IVX-103",
            priority="first_line",
            reason="Test",
        )
    ]
    res = match_investigation_suggestions(
        [{"id": "EXF-99", "regionCode": "nonexistent_region", "problemTypeCodes": ["pain"]}],
        rules,
        catalog,
    )
    assert res == []


@pytest.mark.asyncio
async def test_exam_catalog_endpoints_and_role_denial(
    client: AsyncClient,
    db_session: AsyncSession,
):
    await seed_ortho_exam_catalog(db_session)
    await db_session.commit()

    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    adm_token = await _make_user_and_token(client, db_session, role="admin")
    doctor_headers = {"Authorization": f"Bearer {doc_token}"}
    reception_headers = {"Authorization": f"Bearer {rec_token}"}
    admin_headers = {"Authorization": f"Bearer {adm_token}"}

    # Reception gets 403 on all catalog endpoints
    r_rec = await client.get("/api/v1/catalog/examination-tree", headers=reception_headers)
    assert r_rec.status_code == 403
    r_rec_inv = await client.get("/api/v1/catalog/investigations", headers=reception_headers)
    assert r_rec_inv.status_code == 403
    r_rec_sug = await client.post(
        "/api/v1/catalog/investigation-suggestions",
        json={"findings": []},
        headers=reception_headers,
    )
    assert r_rec_sug.status_code == 403

    # Doctor gets 200 + ETag
    r_doc = await client.get("/api/v1/catalog/examination-tree", headers=doctor_headers)
    assert r_doc.status_code == 200
    body = r_doc.json()
    assert body["hasDraftContent"] is True
    assert len(body["complaintChips"]) >= 9
    assert len(body["regions"]) >= 18
    assert len(body["problemTypes"]) >= 12
    etag = r_doc.headers.get("etag")
    assert etag

    r_304 = await client.get(
        "/api/v1/catalog/examination-tree",
        headers={**doctor_headers, "If-None-Match": etag},
    )
    assert r_304.status_code == 304

    # Investigations search
    r_inv = await client.get("/api/v1/catalog/investigations?query=Elbow", headers=doctor_headers)
    assert r_inv.status_code == 200
    assert r_inv.json()["total"] >= 1

    # Suggestions endpoint
    r_sug = await client.post(
        "/api/v1/catalog/investigation-suggestions",
        json={
            "findings": [
                {
                    "id": "EXF-1",
                    "regionCode": "elbow",
                    "side": "Right",
                    "locationCodes": ["outer"],
                    "problemTypeCodes": ["fracture_suspected"],
                    "details": {"onset": "sudden_injury"},
                    "redFlag": True,
                    "pathLabels": {"region": "Arm / Elbow"},
                }
            ]
        },
        headers=doctor_headers,
    )
    assert r_sug.status_code == 200
    sugs = r_sug.json()["suggestions"]
    assert any(s["investigationId"] == "IVX-103" and s["priority"] == "first_line" for s in sugs)

    # Doctor cannot call admin review/create endpoints
    r_doc_admin = await client.post(
        "/api/v1/catalog/investigations",
        json={"name": "Test Inv", "modality": "Other"},
        headers=doctor_headers,
    )
    assert r_doc_admin.status_code == 403

    # Admin can create + soft-delete + mark reviewed
    r_adm_inv = await client.post(
        "/api/v1/catalog/investigations",
        json={"name": "Admin Custom Test", "modality": "Other", "defaultView": "Standard"},
        headers=admin_headers,
    )
    assert r_adm_inv.status_code == 201
    created_inv_id = r_adm_inv.json()["id"]

    r_del = await client.delete(f"/api/v1/catalog/investigations/{created_inv_id}", headers=admin_headers)
    assert r_del.status_code == 204


@pytest.mark.asyncio
async def test_seed_ortho_exam_catalog_idempotent(db_session: AsyncSession):
    await seed_ortho_exam_catalog(db_session)
    await db_session.commit()
    count_nodes_1 = await db_session.scalar(select(func.count()).select_from(ExamCatalogNode))
    count_inv_1 = await db_session.scalar(select(func.count()).select_from(InvestigationCatalogItem))
    count_rules_1 = await db_session.scalar(select(func.count()).select_from(InvestigationRule))

    stats_2 = await seed_ortho_exam_catalog(db_session)
    await db_session.commit()
    assert stats_2 == {"nodesAdded": 0, "investigationsAdded": 0, "rulesAdded": 0}
    assert await db_session.scalar(select(func.count()).select_from(ExamCatalogNode)) == count_nodes_1
    assert await db_session.scalar(select(func.count()).select_from(InvestigationCatalogItem)) == count_inv_1
    assert await db_session.scalar(select(func.count()).select_from(InvestigationRule)) == count_rules_1


@pytest.mark.asyncio
async def test_consultation_structured_findings_orders_and_snapshot(
    client: AsyncClient,
    db_session: AsyncSession,
):
    await seed_ortho_exam_catalog(db_session)
    await db_session.commit()

    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    adm_token = await _make_user_and_token(client, db_session, role="admin")
    doctor_headers = {"Authorization": f"Bearer {doc_token}"}
    reception_headers = {"Authorization": f"Bearer {rec_token}"}
    admin_headers = {"Authorization": f"Bearer {adm_token}"}

    # Create patient & queue -> Draft visit
    p_res = await client.post(
        "/api/v1/patients",
        json={
            "fullName": "Exam Test Patient",
            "phone": "9876543219",
            "dateOfBirth": "1990-05-15",
            "gender": "Male",
            "address": "10 Main St",
            "area": "Thillai Nagar",
            "department": "orthopaedics",
        },
        headers=reception_headers,
    )
    assert p_res.status_code == 201
    patient_id = p_res.json()["id"]

    q_res = await client.post(
        "/api/v1/queue",
        json={"patientId": patient_id, "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
        headers=reception_headers,
    )
    assert q_res.status_code == 201
    visit_id = q_res.json()["visitId"]

    # Save consultation with structured findings and advised investigation
    put_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={
            "version": 1,
            "symptoms": "Pain, Swelling",
            "examinationFindings": [
                {
                    "id": "EXF-100",
                    "regionCode": "elbow",
                    "side": "Right",
                    "locationCodes": ["outer"],
                    "problemTypeCodes": ["pain", "swelling"],
                    "details": {"onset": "gradual", "durationValue": "3", "durationUnit": "weeks"},
                    "notes": "Tenderness at lateral epicondyle",
                    "redFlag": False,
                    "pathLabels": {
                        "region": "Arm / Elbow",
                        "sideOrLevel": "Right",
                        "locations": ["Outer side of elbow (tennis elbow area)"],
                        "problemTypes": ["Pain", "Swelling"],
                        "summary": "Right Arm / Elbow, outer side: pain, swelling, for 3 weeks, gradual onset",
                    },
                }
            ],
            "investigationOrders": [
                {
                    "id": "ORD-100",
                    "investigationId": "IVX-103",
                    "name": "X-ray Elbow (AP + Lateral)",
                    "modality": "X-ray",
                    "defaultView": "AP + Lateral",
                    "bodyPart": "Arm / Elbow",
                    "side": "Right",
                    "note": "Check lateral epicondyle",
                    "reason": "Evaluate elbow joint space",
                    "priority": "first_line",
                }
            ],
            "status": "Draft",
        },
        headers=doctor_headers,
    )
    assert put_res.status_code == 200
    saved = put_res.json()
    assert saved["version"] == 2
    assert len(saved["examinationFindings"]) == 1
    assert len(saved["investigationOrders"]) == 1
    assert "Right Arm / Elbow" in saved["examination"]
    assert "X-ray Elbow" in saved["investigation"]

    # Edit catalog investigation item -> saved visit snapshot must NOT change
    await client.put(
        "/api/v1/catalog/investigations/IVX-103",
        json={"name": "RENAMED X-RAY ELBOW"},
        headers=admin_headers,
    )
    get_res = await client.get(f"/api/v1/visits/{visit_id}/consultation", headers=doctor_headers)
    assert get_res.status_code == 200
    fetched = get_res.json()
    assert fetched["investigationOrders"][0]["name"] == "X-ray Elbow (AP + Lateral)"

    # Optimistic locking conflict still triggers
    conflict_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 1, "status": "Draft"},
        headers=doctor_headers,
    )
    assert conflict_res.status_code == 409
    assert conflict_res.json()["code"] == "CONFLICT"

    # Finalize and verify VISIT_LOCKED
    fin_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 2, "status": "Finalized"},
        headers=doctor_headers,
    )
    assert fin_res.status_code == 200
    locked_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": 3, "symptoms": "Changed", "status": "Finalized"},
        headers=doctor_headers,
    )
    assert locked_res.status_code == 409
    assert locked_res.json()["code"] == "VISIT_LOCKED"
