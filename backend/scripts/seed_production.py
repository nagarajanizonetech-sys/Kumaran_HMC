# ruff: noqa: E402
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

# Allow running directly as `python scripts/seed_production.py` from backend/ or repo root
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.core.security import hash_password
from app.models.auth import DepartmentModel, RefreshToken, User
from app.models.clinic import (
    ClinicSetting,
    Counter,
    FeeSetting,
    Invoice,
    Patient,
    QueueEntry,
    Visit,
)
from app.models.extras import (
    BodyRegionTemplate,
    ChargeCatalogItem,
    MedicineCatalogItem,
)
from app.seed.ortho_exam_catalog import seed_ortho_exam_catalog
from app.seed.past_history_catalog import seed_past_history_catalog
from app.services.default_medicines import get_default_medicines
from app.services.time_utils import today_ist

WEAK_PASSWORDS = {
    "password1234",
    "password12345",
    "password@123",
    "123456789012",
    "1234567890123",
    "qwerty123456",
    "admin1234567",
    "administrator",
    "orthonova123",
    "orthonova2026",
    "reception123",
    "reception1234",
    "doctor123456",
    "changeme1234",
    "letmein12345",
    "welcome12345",
}

STARTER_CHARGES: list[tuple[str, str, str, Decimal, str, str]] = [
    ("CHG-104", "Local Anaesthetic Lidocaine 2% Injection", "Injection", Decimal("250.00"), "per vial", "all"),
    ("CHG-201", "Sterile Cotton Roll / Cotton Pack", "Consumable", Decimal("50.00"), "pack", "all"),
    ("CHG-202", "Sterile Gauze & Surgical Dressing Pack", "Consumable", Decimal("120.00"), "set", "all"),
    ("CHG-203", "Disposable Syringe & 30G Needle Pack", "Consumable", Decimal("60.00"), "set of 2", "all"),
    ("CHG-204", "Micropore Surgical Tape & Bandage", "Consumable", Decimal("80.00"), "roll", "all"),
    ("CHG-205", "Betadine Antiseptic Cleansing Solution", "Consumable", Decimal("100.00"), "application", "all"),
    ("CHG-207", "Surgical Latex Gloves & Disposable Drapes", "Consumable", Decimal("90.00"), "pair", "all"),
    ("CHG-301", "Intra-articular Knee PRP Injection", "Procedure", Decimal("4500.00"), "per knee", "orthopaedics"),
    ("CHG-302", "POP Slab / Cast Application", "Procedure", Decimal("1200.00"), "per limb", "orthopaedics"),
]

STARTER_BODY_REGIONS: list[tuple[str, list[str]]] = [
    ("Knee", ["Range of motion", "Stability (Lachman / Pivot / Collateral)", "Swelling / effusion", "Gait / weight bearing", "Joint line tenderness"]),
    ("Shoulder", ["Range of motion (Abduction / Flexion / Rotation)", "Rotator cuff strength", "Tenderness / impingement", "Overhead reach"]),
    ("Spine", ["Region / level (Cervical / Lumbar)", "Range of motion", "Neurological exam (SLR / Motor / Sensory)", "Paraspinal tenderness"]),
    ("Hip", ["Range of motion (Flexion / Rotation / Abduction)", "Gait / Trendelenburg test", "Groin tenderness", "Leg length discrepancy"]),
    ("Elbow", ["Range of motion", "Epicondylar tenderness", "Collateral stability", "Grip strength"]),
    ("Wrist & Hand", ["Range of motion", "Grip strength", "Phalen & Tinel test", "Finkelstein test"]),
    ("Ankle & Foot", ["Range of motion", "Anterior drawer & Talar tilt", "Malleolar / Achilles tenderness", "Weight bearing"]),
    ("Other / General", ["Anatomical location", "Range of motion", "Deformity / alignment", "Neurovascular status"]),
]


def _load_dotenv_map() -> dict[str, str]:
    env_path = _BACKEND_ROOT / ".env"
    parsed: dict[str, str] = {}
    if not env_path.is_file():
        return parsed
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, _, v = stripped.partition("=")
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            parsed[k] = v
    return parsed


def _env_var(name: str, dotenv_map: dict[str, str]) -> str:
    val = os.getenv(name)
    if val is None:
        val = dotenv_map.get(name, "")
    return val.strip()


def _require_env(name: str, dotenv_map: dict[str, str]) -> str:
    val = _env_var(name, dotenv_map)
    if not val:
        raise ValueError(f"Missing required environment variable: {name}")
    return val


def _env_bool(name: str, dotenv_map: dict[str, str], *, default: bool) -> bool:
    raw = _env_var(name, dotenv_map).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "y", "on"}


def validate_password(password: str, email: str, var_name: str) -> None:
    if len(password) < 12:
        raise ValueError(f"Invalid {var_name}: password must be at least 12 characters long.")
    if password.strip().lower() == email.strip().lower():
        raise ValueError(f"Invalid {var_name}: password must not equal the user email.")
    if password.strip().lower() in WEAK_PASSWORDS:
        raise ValueError(f"Invalid {var_name}: password is too common or weak.")
    if len(set(password)) < 4:
        raise ValueError(f"Invalid {var_name}: password lacks character variety.")


def _parse_consultation_fee(raw: str) -> Decimal:
    if not raw:
        return Decimal("0.00")
    try:
        amt = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("Invalid SEED_CONSULTATION_FEE: must be a non-negative number.") from exc
    if amt < 0:
        raise ValueError("Invalid SEED_CONSULTATION_FEE: cannot be negative.")
    return amt.quantize(Decimal("0.01"))


async def _ensure_single_role_user(
    db: AsyncSession,
    *,
    role: str,
    department: str | None,
    email: str,
    display_name: str,
    password: str,
    must_change_password: bool,
    reset_passwords: bool,
    yes_replace: bool,
) -> str:
    from datetime import UTC, datetime

    norm_email = email.strip().lower()
    existing_by_email = await db.scalar(select(User).where(func.lower(User.email) == norm_email))
    same_role_others = (
        await db.scalars(
            select(User).where(User.role == role, func.lower(User.email) != norm_email)
        )
    ).all()

    if same_role_others and not yes_replace:
        other_emails = ", ".join(u.email for u in same_role_others)
        raise RuntimeError(
            f"A different {role} user already exists ({other_emails}). "
            "Pass --yes-replace to replace them cleanly."
        )

    if same_role_others and yes_replace:
        now = datetime.now(UTC)
        for other in same_role_others:
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == other.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            if existing_by_email is None:
                # Reassign the single slot user cleanly without creating a second user row
                other.email = norm_email
                other.display_name = display_name.strip()
                other.department = department
                other.password_hash = hash_password(password)
                other.is_active = True
                other.must_change_password = must_change_password
                other.failed_login_attempts = 0
                other.locked_until = None
                existing_by_email = other
                await db.flush()
                return f"replaced ({norm_email})"
            else:
                await db.delete(other)
        await db.flush()

    if existing_by_email is not None:
        if reset_passwords:
            now = datetime.now(UTC)
            existing_by_email.password_hash = hash_password(password)
            existing_by_email.must_change_password = must_change_password
            existing_by_email.failed_login_attempts = 0
            existing_by_email.locked_until = None
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == existing_by_email.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            return f"password-reset ({norm_email})"
        return f"kept ({norm_email})"

    new_user = User(
        id=f"USR-{uuid.uuid4().hex[:12].upper()}",
        email=norm_email,
        display_name=display_name.strip(),
        role=role,
        department=department,
        password_hash=hash_password(password),
        is_active=True,
        must_change_password=must_change_password,
    )
    db.add(new_user)
    await db.flush()
    return f"created ({norm_email})"


async def run_production_seed(
    *,
    starter_medicines: bool = True,
    starter_charges: bool = True,
    reset_passwords: bool = False,
    yes_replace: bool = False,
    allow_existing_data: bool = False,
    db_session: AsyncSession | None = None,
) -> dict[str, object]:
    dotenv_map = _load_dotenv_map()

    rec_email = _require_env("SEED_RECEPTION_EMAIL", dotenv_map)
    rec_name = _require_env("SEED_RECEPTION_NAME", dotenv_map)
    rec_password = _require_env("SEED_RECEPTION_PASSWORD", dotenv_map)

    doc_email = _require_env("SEED_DOCTOR_EMAIL", dotenv_map)
    doc_name = _require_env("SEED_DOCTOR_NAME", dotenv_map)
    doc_password = _require_env("SEED_DOCTOR_PASSWORD", dotenv_map)

    if rec_email.strip().lower() == doc_email.strip().lower():
        raise ValueError("SEED_RECEPTION_EMAIL and SEED_DOCTOR_EMAIL must be different.")

    validate_password(rec_password, rec_email, "SEED_RECEPTION_PASSWORD")
    validate_password(doc_password, doc_email, "SEED_DOCTOR_PASSWORD")

    create_admin = _env_bool("SEED_CREATE_ADMIN", dotenv_map, default=False)
    adm_email = adm_name = adm_password = ""
    if create_admin:
        adm_email = _require_env("SEED_ADMIN_EMAIL", dotenv_map)
        adm_name = _require_env("SEED_ADMIN_NAME", dotenv_map)
        adm_password = _require_env("SEED_ADMIN_PASSWORD", dotenv_map)
        validate_password(adm_password, adm_email, "SEED_ADMIN_PASSWORD")

    must_change_password = _env_bool("SEED_MUST_CHANGE_PASSWORD", dotenv_map, default=True)
    consultation_fee = _parse_consultation_fee(_env_var("SEED_CONSULTATION_FEE", dotenv_map))

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    try:
        # Refuse if transactional patient/clinical data exists unless --allow-existing-data
        if not allow_existing_data:
            patient_cnt = int(await db.scalar(select(func.count(Patient.id))) or 0)
            visit_cnt = int(await db.scalar(select(func.count(Visit.id))) or 0)
            queue_cnt = int(await db.scalar(select(func.count(QueueEntry.id))) or 0)
            invoice_cnt = int(await db.scalar(select(func.count(Invoice.id))) or 0)
            if patient_cnt or visit_cnt or queue_cnt or invoice_cnt:
                raise RuntimeError(
                    "Existing clinic data detected "
                    f"(patients={patient_cnt}, visits={visit_cnt}, queue={queue_cnt}, invoices={invoice_cnt}). "
                    "Refusing to run production seed; pass --allow-existing-data if intentional."
                )

        # 1. Department: orthopaedics only
        dept = await db.scalar(select(DepartmentModel).where(DepartmentModel.id == "orthopaedics"))
        dept_status = "kept"
        if dept is None:
            db.add(DepartmentModel(id="orthopaedics", name="Orthopaedics", is_active=True))
            await db.flush()
            dept_status = "created"

        # 2. Settings: fee_settings (only if missing) and bmi_scheme (only if missing)
        fee_row = await db.scalar(select(FeeSetting).where(FeeSetting.department == "orthopaedics"))
        fee_status = "kept"
        if fee_row is None:
            db.add(FeeSetting(department="orthopaedics", amount=consultation_fee, currency="INR"))
            fee_status = f"created ({consultation_fee} INR)"

        bmi_row = await db.scalar(select(ClinicSetting).where(ClinicSetting.key == "bmi_scheme"))
        bmi_status = "kept"
        if bmi_row is None:
            db.add(ClinicSetting(key="bmi_scheme", value={"scheme": "asia_pacific"}))
            bmi_status = "created (asia_pacific)"

        # 3. Clinical reference lists (draft)
        exam_stats = await seed_ortho_exam_catalog(db)
        ph_stats = await seed_past_history_catalog(db)

        regions_added = 0
        for idx, (region, fields) in enumerate(STARTER_BODY_REGIONS):
            if await db.scalar(select(BodyRegionTemplate).where(BodyRegionTemplate.region == region)) is None:
                db.add(BodyRegionTemplate(region=region, fields=fields, medications=[], sort_order=idx))
                regions_added += 1

        # 4. Starter Medicines & Charges (only when table is empty unless skipped)
        meds_added = 0
        med_table_count = int(await db.scalar(select(func.count(MedicineCatalogItem.id))) or 0)
        default_meds = get_default_medicines()
        if starter_medicines and med_table_count == 0:
            for idx, med in enumerate(default_meds, start=101):
                db.add(MedicineCatalogItem(id=f"MED-{idx}", **med, is_active=True))
                meds_added += 1

        charges_added = 0
        charge_table_count = int(await db.scalar(select(func.count(ChargeCatalogItem.id))) or 0)
        if starter_charges and charge_table_count == 0:
            for cid, name, cat, price, unit, dept_id in STARTER_CHARGES:
                db.add(ChargeCatalogItem(id=cid, name=name, category=cat, price=price, unit=unit, department=dept_id))
                charges_added += 1

        # 5. Counters (fresh starting values only if missing)
        today_str = today_ist().isoformat()
        counter_defaults: dict[str, int] = {
            "patient": 1000,
            "appointment": 7200,
            "visit": 8800,
            "invoice": 3400,
            "payment": 0,
            "refund": 0,
            "charge": 310 if (starter_charges and (charges_added > 0 or charge_table_count > 0)) else 100,
            "followup": 500,
            "document": 100,
            "queue": 100,
            "enquiry": 100,
            "investigation_order": 1000,
            "medicine": 100 + len(default_meds) if (starter_medicines and (meds_added > 0 or med_table_count > 0)) else 100,
            "exam_node": 100,
            "investigation_catalog": 100,
            "investigation_rule": 100,
            "past_history_catalog": 100,
            f"token:orthopaedics:{today_str}": 100,
        }
        counters_created = 0
        for cname, cval in counter_defaults.items():
            res = await db.execute(
                insert(Counter).values(name=cname, value=cval).on_conflict_do_nothing(index_elements=["name"])
            )
            counters_created += int(res.rowcount or 0)

        # 6. Users: 1 reception + 1 orthopaedics doctor (+ optional admin)
        rec_status = await _ensure_single_role_user(
            db,
            role="reception",
            department=None,
            email=rec_email,
            display_name=rec_name,
            password=rec_password,
            must_change_password=must_change_password,
            reset_passwords=reset_passwords,
            yes_replace=yes_replace,
        )
        doc_status = await _ensure_single_role_user(
            db,
            role="orthopaedics",
            department="orthopaedics",
            email=doc_email,
            display_name=doc_name,
            password=doc_password,
            must_change_password=must_change_password,
            reset_passwords=reset_passwords,
            yes_replace=yes_replace,
        )

        admin_status = "skipped (SEED_CREATE_ADMIN!=true)"
        if create_admin:
            admin_status = await _ensure_single_role_user(
                db,
                role="admin",
                department=None,
                email=adm_email,
                display_name=adm_name,
                password=adm_password,
                must_change_password=must_change_password,
                reset_passwords=reset_passwords,
                yes_replace=yes_replace,
            )

        if owns_session:
            await db.commit()
        else:
            await db.flush()

        return {
            "department": dept_status,
            "feeSetting": fee_status,
            "bmiScheme": bmi_status,
            "examCatalog": exam_stats,
            "pastHistoryCatalog": ph_stats,
            "bodyRegionsAdded": regions_added,
            "starterMedicinesAdded": meds_added,
            "starterChargesAdded": charges_added,
            "countersCreated": counters_created,
            "receptionUser": rec_status,
            "doctorUser": doc_status,
            "adminUser": admin_status,
            "mustChangePasswordOnCreate": must_change_password,
        }
    finally:
        if owns_session:
            await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotent production seed for OrthoNova Clinic (no sample patient or billing data)."
    )
    parser.add_argument("--no-starter-medicines", action="store_true", help="Skip seeding starter medicines.")
    parser.add_argument("--no-starter-charges", action="store_true", help="Skip seeding starter charges.")
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="Update passwords and revoke active refresh tokens for configured seed users.",
    )
    parser.add_argument(
        "--yes-replace",
        action="store_true",
        help="Allow replacing an existing doctor/reception user with a different email.",
    )
    parser.add_argument(
        "--allow-existing-data",
        action="store_true",
        help="Allow running even when patient/clinical rows already exist.",
    )
    args = parser.parse_args()

    try:
        summary = asyncio.run(
            run_production_seed(
                starter_medicines=not args.no_starter_medicines,
                starter_charges=not args.no_starter_charges,
                reset_passwords=args.reset_passwords,
                yes_replace=args.yes_replace,
                allow_existing_data=args.allow_existing_data,
            )
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    settings = get_settings()
    print("=== OrthoNova Production Seed Summary ===")
    print(f"Environment: {settings.active_env}")
    print(f"Department (orthopaedics): {summary['department']}")
    print(f"Fee setting: {summary['feeSetting']}")
    print(f"BMI scheme: {summary['bmiScheme']}")
    print(f"Body region templates added: {summary['bodyRegionsAdded']}")
    print(f"Exam & investigation catalog: {summary['examCatalog']}")
    print(f"Past history catalog: {summary['pastHistoryCatalog']}")
    print(f"Starter medicines added: {summary['starterMedicinesAdded']}")
    print(f"Starter charges added: {summary['starterChargesAdded']}")
    print(f"Counters initialized: {summary['countersCreated']}")
    print(f"Reception user: {summary['receptionUser']}")
    print(f"Doctor user: {summary['doctorUser']}")
    print(f"Admin user: {summary['adminUser']}")


if __name__ == "__main__":
    main()
