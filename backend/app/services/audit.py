from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog

_SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "passwordhash",
    "oldpassword",
    "newpassword",
    "token",
    "accesstoken",
    "refreshtoken",
    "secret",
    "hash",
}

_CLINICAL_TEXT_KEYS = {
    "symptoms",
    "examination",
    "assessment",
    "diagnosis",
    "investigation",
    "treatmentplan",
    "medicalhistory",
    "findings",
    "treatmentadvice",
    "followupinstructions",
    "prescription",
}


def sanitize_audit_payload(data: dict[str, Any] | None, *, truncate_clinical: bool = True) -> dict[str, Any] | None:
    if data is None:
        return None
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        kl = k.lower().replace("_", "")
        if any(s in kl for s in _SENSITIVE_KEYS):
            cleaned[k] = "***"
        elif isinstance(v, dict):
            cleaned[k] = sanitize_audit_payload(v, truncate_clinical=truncate_clinical)
        elif truncate_clinical and kl in _CLINICAL_TEXT_KEYS and isinstance(v, str) and len(v) > 160:
            cleaned[k] = f"{v[:157]}..."
        else:
            cleaned[k] = v
    return cleaned


def _fmt_amount(val: Any) -> str | None:
    if val is None:
        return None
    try:
        num = float(val)
        return f"₹{int(num)}" if num.is_integer() else f"₹{num:.2f}"
    except (TypeError, ValueError):
        return None


def build_audit_summary(
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    patient_id: str | None = None,
) -> str:
    after = after_data or {}
    before = before_data or {}
    eid = entity_id or ""
    act = (action or "").upper()

    if act == "LOGIN_SUCCESS":
        return "Logged in"
    if act == "LOGIN_FAILED":
        return "Failed login attempt"
    if act == "LOGOUT":
        return "Logged out"
    if act in ("CHANGE_PASSWORD", "RESET_PASSWORD"):
        return "Changed password" if act == "CHANGE_PASSWORD" else f"Reset password for {eid}"
    if act == "CREATE_PATIENT":
        return f"Registered patient {eid}".strip()
    if act == "UPDATE_PATIENT":
        return f"Edited patient {eid}".strip()
    if act == "CREATE_QUEUE_ENTRY":
        token = after.get("token")
        pid = patient_id or after.get("patientId") or ""
        return f"Added {pid} to queue ({token})".strip() if token else f"Created queue entry {eid}".strip()
    if act == "UPDATE_QUEUE_ENTRY":
        st = after.get("status")
        return f"Updated queue {eid} to {st}" if st else f"Updated queue {eid}"
    if act == "COMPLETE_QUEUE_ON_FINALIZE":
        return f"Completed queue {eid} on consultation finalize".strip()
    if act in ("SAVE_CONSULTATION", "FINALIZE_CONSULTATION", "REOPEN_CONSULTATION"):
        st = after.get("status")
        if act == "FINALIZE_CONSULTATION" or st == "Finalized":
            return f"Finalized consultation {eid}".strip()
        if act == "REOPEN_CONSULTATION" or (before.get("status") == "Finalized" and st == "Draft"):
            return f"Reopened consultation {eid}".strip()
        rx_count = after.get("prescriptionCount")
        if isinstance(rx_count, int) and rx_count > 0:
            return f"Saved consultation {eid} ({rx_count} Rx)".strip()
        return f"Saved consultation {eid}".strip()
    if act == "UPDATE_VITALS":
        return f"Updated vitals for {eid}".strip()
    if act == "UPLOAD_DOCUMENT":
        cat = after.get("category")
        return f"Uploaded {cat} document {eid}".strip() if cat else f"Uploaded document {eid}".strip()
    if act == "VIEW_DOCUMENT":
        return f"Viewed document {eid}".strip()
    if act == "RENAME_DOCUMENT":
        return f"Renamed document {eid}".strip()
    if act == "DELETE_DOCUMENT":
        return f"Deleted document {eid}".strip()
    if act == "RECORD_PAYMENT":
        amt = _fmt_amount(after.get("amount"))
        return f"Recorded payment {amt} on {eid}".strip() if amt else f"Recorded payment on {eid}".strip()
    if act == "VOID_PAYMENT":
        pid = after.get("paymentId") or ""
        return f"Voided payment {pid} on {eid}".strip() if pid else f"Voided payment on {eid}".strip()
    if act == "RECORD_REFUND":
        amt = _fmt_amount(after.get("amount"))
        return f"Issued refund {amt} on {eid}".strip() if amt else f"Issued refund on {eid}".strip()
    if act in ("ADD_CHARGE", "ADD_INVOICE_CHARGE"):
        amt = _fmt_amount(after.get("amount"))
        return f"Added charge {amt} on {eid}".strip() if amt else f"Added charge on {eid}".strip()
    if act in ("UPDATE_CHARGE", "UPDATE_INVOICE_CHARGE"):
        amt = _fmt_amount(after.get("amount"))
        return f"Updated charge {amt} on {eid}".strip() if amt else f"Updated charge on {eid}".strip()
    if act in ("DELETE_CHARGE", "DELETE_INVOICE_CHARGE"):
        return f"Deleted charge on {eid}".strip()
    if act == "UPDATE_INVOICE_FEE":
        amt = _fmt_amount(after.get("consultationFee"))
        return f"Updated fee to {amt} on {eid}".strip() if amt else f"Updated fee on {eid}".strip()
    if act == "CREATE_FOLLOW_UP":
        return f"Created follow-up {eid}".strip()
    if act == "UPDATE_FOLLOW_UP":
        if after.get("reminderStatus") == "Sent" and before.get("reminderStatus") != "Sent":
            return f"Sent reminder for follow-up {eid}".strip()
        return f"Updated follow-up {eid}".strip()
    if act == "DELETE_FOLLOW_UP":
        return f"Deleted follow-up {eid}".strip()
    if act == "CREATE_MEDICINE":
        return f"Created medicine {eid}".strip()
    if act == "UPDATE_MEDICINE":
        return f"Updated medicine {eid}".strip()
    if act == "DELETE_MEDICINE":
        return f"Deleted medicine {eid}".strip()
    if act == "UPDATE_FEE_SETTING":
        amt = _fmt_amount(after.get("amount"))
        return f"Updated {eid} fee to {amt}".strip() if amt else f"Updated {eid} fee".strip()

    label = act.replace("_", " ").capitalize()
    return f"{label} ({entity_type} {eid})".strip() if eid else label


async def log_audit(
    db: AsyncSession,
    *,
    user_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    patient_id: str | None = None,
    summary: str | None = None,
    request: Request | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
) -> None:
    ip_address = None
    user_agent = None
    if request is not None:
        ip_address = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        user_agent = ua[:256] if ua else None

    resolved_patient_id = patient_id
    if not resolved_patient_id:
        if entity_type == "patient" and entity_id:
            resolved_patient_id = entity_id
        elif after_data and isinstance(after_data.get("patientId"), str):
            resolved_patient_id = after_data.get("patientId")
        elif before_data and isinstance(before_data.get("patientId"), str):
            resolved_patient_id = before_data.get("patientId")

    resolved_summary = summary or build_audit_summary(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_data=before_data,
        after_data=after_data,
        patient_id=resolved_patient_id,
    )

    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        patient_id=resolved_patient_id,
        summary=resolved_summary[:255],
        ip_address=ip_address,
        user_agent=user_agent,
        before_data=before_data,
        after_data=after_data,
    )
    db.add(entry)
