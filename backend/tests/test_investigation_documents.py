import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog
from app.models.clinic import Visit
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_investigation_document_linking_skip_pending_and_permissions(
    client: AsyncClient,
    db_session: AsyncSession,
):
    doc_token = await _make_user_and_token(client, db_session, role="orthopaedics", department="orthopaedics")
    rec_token = await _make_user_and_token(client, db_session, role="reception")
    doctor_headers = {"Authorization": f"Bearer {doc_token}"}
    reception_headers = {"Authorization": f"Bearer {rec_token}"}

    # 1. Create two patients & queue entries
    p1 = (
        await client.post(
            "/api/v1/patients",
            json={
                "fullName": "Inv Link Patient 1",
                "phone": "9876500001",
                "dateOfBirth": "1991-01-10",
                "gender": "Male",
                "address": "1 Test St",
                "area": "Woraiyur",
                "department": "orthopaedics",
            },
            headers=reception_headers,
        )
    ).json()
    p2 = (
        await client.post(
            "/api/v1/patients",
            json={
                "fullName": "Inv Link Patient 2",
                "phone": "9876500002",
                "dateOfBirth": "1992-02-20",
                "gender": "Female",
                "address": "2 Test St",
                "area": "Tennur",
                "department": "orthopaedics",
            },
            headers=reception_headers,
        )
    ).json()

    q1 = (
        await client.post(
            "/api/v1/queue",
            json={"patientId": p1["id"], "department": "orthopaedics", "doctor": "Dr. M. John", "visitType": "New"},
            headers=reception_headers,
        )
    ).json()
    visit_id = q1["visitId"]

    # 2. Advise 3 investigations with empty/TMP ids -> backend generates stable IVO-xxxx ids
    put_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={
            "version": 1,
            "investigationOrders": [
                {
                    "id": "",
                    "investigationId": "IVX-103",
                    "name": "X-ray Elbow (AP + Lateral)",
                    "modality": "X-ray",
                    "bodyPart": "Arm / Elbow",
                    "side": "Right",
                    "reason": "Suspected fracture",
                },
                {
                    "id": "TMP-2",
                    "investigationId": "IVX-118",
                    "name": "MRI Elbow",
                    "modality": "MRI",
                    "bodyPart": "Arm / Elbow",
                    "side": "Right",
                    "reason": "Ligament check",
                },
                {
                    "id": "TMP-3",
                    "investigationId": "IVX-128",
                    "name": "CBC & ESR",
                    "modality": "Blood test",
                    "reason": "Inflammation screen",
                },
            ],
            "status": "Draft",
        },
        headers=doctor_headers,
    )
    assert put_res.status_code == 200
    saved = put_res.json()
    orders = saved["investigationOrders"]
    assert len(orders) == 3
    assert all(o["id"].startswith("IVO-") for o in orders)
    assert all(o["status"] == "Pending" and o["documentCount"] == 0 for o in orders)

    ord_xray, ord_mri, ord_blood = orders[0]["id"], orders[1]["id"], orders[2]["id"]

    # 3. Upload with invalid/wrong-patient investigationOrderId -> 422
    bad_upload = await client.post(
        "/api/v1/documents",
        data={"patientId": p2["id"], "investigationOrderId": ord_xray},
        files={"file": ("report.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")},
        headers=doctor_headers,
    )
    assert bad_upload.status_code == 422

    # Nonexistent investigationOrderId -> 422
    nonexistent_upload = await client.post(
        "/api/v1/documents",
        data={"patientId": p1["id"], "investigationOrderId": "IVO-999999"},
        files={"file": ("report.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")},
        headers=doctor_headers,
    )
    assert nonexistent_upload.status_code == 422

    # 4. Upload to X-ray order without category -> defaults to "Imaging"
    up_xray = await client.post(
        "/api/v1/documents",
        data={"patientId": p1["id"], "investigationOrderId": ord_xray},
        files={"file": ("xray.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")},
        headers=doctor_headers,
    )
    assert up_xray.status_code == 201
    xray_doc = up_xray.json()
    assert xray_doc["category"] == "Imaging"
    assert xray_doc["investigationOrderId"] == ord_xray
    assert "X-ray Elbow" in (xray_doc["requestedLabel"] or "")

    # 5. Normal upload without investigationOrderId still works
    up_normal = await client.post(
        "/api/v1/documents",
        data={"patientId": p1["id"], "category": "Referral", "visitId": visit_id},
        files={"file": ("ref.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF", "application/pdf")},
        headers=reception_headers,
    )
    assert up_normal.status_code == 201
    assert up_normal.json()["investigationOrderId"] is None

    # 6. Reception cannot skip -> 403
    rec_skip = await client.patch(
        f"/api/v1/visits/{visit_id}/investigation-orders/{ord_mri}",
        json={"skipped": True, "reason": "Not needed"},
        headers=reception_headers,
    )
    assert rec_skip.status_code == 403

    # 7. Doctor skips MRI order -> status Skipped, then undoes skip -> Pending, then skips again
    skip_res = await client.patch(
        f"/api/v1/visits/{visit_id}/investigation-orders/{ord_mri}",
        json={"skipped": True, "reason": "Patient has outside MRI"},
        headers=doctor_headers,
    )
    assert skip_res.status_code == 200
    mri_state = next(o for o in skip_res.json()["investigationOrders"] if o["id"] == ord_mri)
    assert mri_state["status"] == "Skipped"
    assert mri_state["skippedReason"] == "Patient has outside MRI"

    unskip_res = await client.patch(
        f"/api/v1/visits/{visit_id}/investigation-orders/{ord_mri}",
        json={"skipped": False},
        headers=doctor_headers,
    )
    assert unskip_res.status_code == 200
    assert next(o for o in unskip_res.json()["investigationOrders"] if o["id"] == ord_mri)["status"] == "Pending"

    # Skip MRI again, then upload to it -> auto-unskips!
    await client.patch(
        f"/api/v1/visits/{visit_id}/investigation-orders/{ord_mri}",
        json={"skipped": True, "reason": "Deferred"},
        headers=doctor_headers,
    )
    up_mri = await client.post(
        "/api/v1/documents",
        data={"patientId": p1["id"], "investigationOrderId": ord_mri},
        files={"file": ("mri.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")},
        headers=reception_headers,
    )
    assert up_mri.status_code == 201
    assert up_mri.json()["unskippedOrder"] is True
    mri_doc_id = up_mri.json()["id"]

    # Delete that linked document -> MRI slot returns to Pending
    del_mri = await client.delete(f"/api/v1/documents/{mri_doc_id}", headers=doctor_headers)
    assert del_mri.status_code == 204
    visit_after_del = (await client.get(f"/api/v1/visits/{visit_id}/consultation", headers=doctor_headers)).json()
    mri_after_del = next(o for o in visit_after_del["investigationOrders"] if o["id"] == ord_mri)
    assert mri_after_del["status"] == "Pending"
    assert mri_after_del["documentCount"] == 0

    # 8. Pending investigations endpoint returns MRI and Blood test (X-ray is Received)
    pend_res = await client.get(f"/api/v1/patients/{p1['id']}/pending-investigations", headers=reception_headers)
    assert pend_res.status_code == 200
    pend_ids = {item["orderId"] for item in pend_res.json()["items"]}
    assert pend_ids == {ord_mri, ord_blood}

    # 9. Finalize visit -> skip is blocked with 409 VISIT_LOCKED, but upload to Blood test order by reception succeeds!
    fin_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": visit_after_del["version"], "status": "Finalized"},
        headers=doctor_headers,
    )
    assert fin_res.status_code == 200

    locked_skip = await client.patch(
        f"/api/v1/visits/{visit_id}/investigation-orders/{ord_blood}",
        json={"skipped": True, "reason": "Late skip"},
        headers=doctor_headers,
    )
    assert locked_skip.status_code == 409
    assert locked_skip.json()["code"] == "VISIT_LOCKED"

    up_blood_finalized = await client.post(
        "/api/v1/documents",
        data={"patientId": p1["id"], "investigationOrderId": ord_blood},
        files={"file": ("cbc.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF", "application/pdf")},
        headers=reception_headers,
    )
    assert up_blood_finalized.status_code == 201
    assert up_blood_finalized.json()["category"] == "Lab report"

    # 10. Reopen visit, remove X-ray order from investigationOrders -> linked X-ray document stays intact!
    reopen_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": fin_res.json()["version"], "status": "Draft"},
        headers=doctor_headers,
    )
    assert reopen_res.status_code == 200
    remaining_orders = [o for o in reopen_res.json()["investigationOrders"] if o["id"] != ord_xray]
    rm_res = await client.put(
        f"/api/v1/visits/{visit_id}/consultation",
        json={"version": reopen_res.json()["version"], "investigationOrders": remaining_orders, "status": "Draft"},
        headers=doctor_headers,
    )
    assert rm_res.status_code == 200
    assert any(d["id"] == xray_doc["id"] and d["investigationOrderId"] == ord_xray for d in rm_res.json()["documents"])

    # 11. Verify audit log entries include investigationOrderId & summary
    audit_rows = (
        await db_session.scalars(
            select(AuditLog).where(
                AuditLog.patient_id == p1["id"],
                AuditLog.action.in_(["UPLOAD_DOCUMENT", "SKIP_INVESTIGATION_ORDER", "UNSKIP_INVESTIGATION_ORDER"]),
            )
        )
    ).all()
    assert len(audit_rows) >= 4
    assert any(a.action == "UPLOAD_DOCUMENT" and (a.summary or "").startswith("Uploaded report for") for a in audit_rows)
    assert any(a.action == "SKIP_INVESTIGATION_ORDER" and (a.after_data or {}).get("investigationOrderId") == ord_mri for a in audit_rows)
