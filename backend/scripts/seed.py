# ruff: noqa: E402
import asyncio
import os
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.core.security import hash_password
from app.models.auth import DepartmentModel, User
from app.models.clinic import (
    Appointment,
    ClinicSetting,
    Counter,
    FeeSetting,
    Invoice,
    Patient,
    Payment,
    PrescriptionItem,
    QueueEntry,
    Visit,
)
from app.models.extras import BodyRegionTemplate, ChargeCatalogItem, FollowUp, MedicineCatalogItem
from app.seed.ortho_exam_catalog import seed_ortho_exam_catalog
from app.seed.past_history_catalog import seed_past_history_catalog
from app.services.default_medicines import get_default_medicines
from app.services.time_utils import today_ist
from scripts.seed_production import _load_dotenv_map, _require_env

settings = get_settings()

DEFAULT_CHARGES = [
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

DEFAULT_REGIONS = [
    ("Knee", ["Range of motion", "Stability (Lachman / Pivot / Collateral)", "Swelling / effusion", "Gait / weight bearing", "Joint line tenderness"]),
    ("Shoulder", ["Range of motion (Abduction / Flexion / Rotation)", "Rotator cuff strength", "Tenderness / impingement", "Overhead reach"]),
    ("Spine", ["Region / level (Cervical / Lumbar)", "Range of motion", "Neurological exam (SLR / Motor / Sensory)", "Paraspinal tenderness"]),
    ("Hip", ["Range of motion (Flexion / Rotation / Abduction)", "Gait / Trendelenburg test", "Groin tenderness", "Leg length discrepancy"]),
    ("Elbow", ["Range of motion", "Epicondylar tenderness", "Collateral stability", "Grip strength"]),
    ("Wrist & Hand", ["Range of motion", "Grip strength", "Phalen & Tinel test", "Finkelstein test"]),
    ("Ankle & Foot", ["Range of motion", "Anterior drawer & Talar tilt", "Malleolar / Achilles tenderness", "Weight bearing"]),
    ("Other / General", ["Anatomical location", "Range of motion", "Deformity / alignment", "Neurovascular status"]),
]


async def seed_all(db_session: AsyncSession | None = None) -> None:
    if settings.is_production:
        raise RuntimeError(
            "Refusing to run demo seed (scripts/seed.py) when ENVIRONMENT/APP_ENV is production. "
            "Use scripts/seed_production.py instead."
        )

    dotenv_map = _load_dotenv_map()
    admin_email = _require_env("SEED_ADMIN_EMAIL", dotenv_map).lower()
    admin_password = _require_env("SEED_ADMIN_PASSWORD", dotenv_map)
    rec_email = os.getenv("SEED_RECEPTION_EMAIL", dotenv_map.get("SEED_RECEPTION_EMAIL", "reception@orthonova.in")).strip().lower()
    rec_password = _require_env("SEED_RECEPTION_PASSWORD", dotenv_map)
    doc_email = os.getenv("SEED_DOCTOR_EMAIL", dotenv_map.get("SEED_DOCTOR_EMAIL", "doctor@orthonova.in")).strip().lower()
    doc_password = _require_env("SEED_DOCTOR_PASSWORD", dotenv_map)

    now = datetime.now(UTC)
    today = today_ist()

    owns_session = db_session is None
    db = db_session or AsyncSessionLocal()
    try:
        # 1. Departments
        for dept_id, name, active in (
            ("orthopaedics", "Orthopaedics", True),
        ):
            existing = await db.scalar(select(DepartmentModel).where(DepartmentModel.id == dept_id))
            if existing is None:
                db.add(DepartmentModel(id=dept_id, name=name, is_active=active))

        await db.flush()

        # 2. Fee settings
        for dept_id, amt in (("orthopaedics", Decimal("900.00")),):
            existing = await db.scalar(select(FeeSetting).where(FeeSetting.department == dept_id))
            if existing is None:
                db.add(FeeSetting(department=dept_id, amount=amt, currency="INR"))

        # 3. Users (admin, reception, orthopaedics doctor)
        users_to_seed = [
            ("USR-ADMIN-1", admin_email, settings.SEED_ADMIN_NAME, "admin", None, admin_password, False),
            ("USR-REC-1", rec_email, "Reception Desk", "reception", None, rec_password, False),
            ("USR-DOC-1", doc_email, "Dr. M. John", "orthopaedics", "orthopaedics", doc_password, False),
        ]
        for uid, email, dname, role, dept, pwd, must_chg in users_to_seed:
            existing = await db.scalar(select(User).where(User.email == email))
            if existing is None:
                db.add(
                    User(
                        id=uid,
                        email=email,
                        display_name=dname,
                        role=role,
                        department=dept,
                        password_hash=hash_password(pwd),
                        is_active=True,
                        must_change_password=must_chg,
                    )
                )

        # 4. Seed Patients
        sample_patients = [
            ("UHID-1001", "Aarav Mehta", date(1993, 6, 14), "Male", "9876541021", "aarav.mehta@example.test", "12 Lakeview Road, Trichy", "9876541022"),
            ("UHID-1002", "Mira Shah", date(1987, 11, 3), "Female", "9822034108", "mira.shah@example.test", "8 Cedar Avenue, Trichy", None),
            ("UHID-1003", "Ishaan Rao", date(2000, 2, 20), "Male", "9765511870", None, "44 Park Street, Trichy", None),
            ("UHID-1004", "Ananya Iyer", date(1979, 9, 8), "Female", "9890177214", "ananya.iyer@example.test", "29 Willow Lane, Trichy", None),
        ]
        for pid, name, dob, gender, phone, email, addr, emerg in sample_patients:
            if await db.scalar(select(Patient).where(Patient.id == pid)) is None:
                db.add(
                    Patient(
                        id=pid,
                        full_name=name,
                        date_of_birth=dob,
                        gender=gender,
                        phone=phone,
                        email=email,
                        address=addr,
                        emergency_contact=emerg,
                        departments=["orthopaedics"],
                        registered_at=now - timedelta(days=14),
                        latest_visit_at=now - timedelta(days=2),
                    )
                )

        await db.flush()

        # 5. Sample Visit + Prescription + Invoice + Payment + Queue + Appointment + FollowUp
        if await db.scalar(select(Visit).where(Visit.id == "VIS-8801")) is None:
            db.add(
                Visit(
                    id="VIS-8801",
                    patient_id="UHID-1001",
                    department="orthopaedics",
                    doctor_id="USR-DOC-1",
                    visited_at=now - timedelta(days=2),
                    vitals={"bloodPressure": "122/78", "pulse": "74", "temperature": "36.8", "height": "168", "weight": "64", "oxygenSaturation": "98%", "bmi": 22.7},
                    symptoms="Right knee pain when climbing stairs for 3 months.",
                    medical_history="No prior surgery.",
                    allergies="No known drug allergies.",
                    examination="Crepitus noted at right knee; ROM limited.",
                    assessment="Medial compartment osteoarthritis.",
                    diagnosis="Right knee OA Grade II",
                    treatment_plan="Physiotherapy, NSAID course. Review in 4 weeks.",
                    investigation="X-Ray Right Knee (AP & Lateral views): Reduced medial joint space.",
                    pain_location="Right knee medial",
                    side="Right",
                    status="Finalized",
                    version=1,
                )
            )
            await db.flush()
            db.add(
                PrescriptionItem(
                    id="RX-1",
                    visit_id="VIS-8801",
                    medicine_name="Diclofenac 50mg",
                    strength="50mg",
                    dosage="1 tablet",
                    route="Oral",
                    frequency="Twice daily",
                    duration="10 days",
                    instructions="Take after food.",
                    sort_order=0,
                )
            )

        if await db.scalar(select(Invoice).where(Invoice.id == "INV-3401")) is None:
            db.add(
                Invoice(
                    id="INV-3401",
                    patient_id="UHID-1001",
                    visit_id="VIS-8801",
                    department="orthopaedics",
                    visit_label="Follow-up · O-101",
                    date=now - timedelta(days=2),
                    consultation_fee=Decimal("900.00"),
                )
            )
            await db.flush()
            db.add(
                Payment(
                    id="PAY-1",
                    invoice_id="INV-3401",
                    amount=Decimal("900.00"),
                    method="UPI",
                    transaction_reference="UPI-DEMO-01",
                    paid_at=now - timedelta(days=2),
                )
            )

        if await db.scalar(select(Appointment).where(Appointment.id == "APT-7201")) is None:
            db.add(
                Appointment(
                    id="APT-7201",
                    patient_id="UHID-1002",
                    department="orthopaedics",
                    doctor_id="USR-DOC-1",
                    doctor_name="Dr. M. John",
                    starts_at=now + timedelta(hours=2),
                    visit_type="Follow-up",
                    note="Hip pain review",
                    status="Scheduled",
                )
            )

        if await db.scalar(select(QueueEntry).where(QueueEntry.id == "QUE-101")) is None:
            if await db.scalar(select(Visit).where(Visit.id == "VIS-8802")) is None:
                db.add(
                    Visit(
                        id="VIS-8802",
                        patient_id="UHID-1003",
                        department="orthopaedics",
                        doctor_id="USR-DOC-1",
                        visited_at=now,
                        vitals={"bloodPressure": "118/76", "pulse": "72", "temperature": "36.7", "height": "172", "weight": "68", "oxygenSaturation": "99%", "bmi": 23.0},
                        status="Draft",
                        version=1,
                    )
                )
                await db.flush()
            if await db.scalar(select(Invoice).where(Invoice.id == "INV-3402")) is None:
                db.add(
                    Invoice(
                        id="INV-3402",
                        patient_id="UHID-1003",
                        visit_id="VIS-8802",
                        department="orthopaedics",
                        visit_label="New · O-101",
                        date=now,
                        consultation_fee=Decimal("900.00"),
                    )
                )
            db.add(
                QueueEntry(
                    id="QUE-101",
                    token="O-101",
                    patient_id="UHID-1003",
                    visit_id="VIS-8802",
                    department="orthopaedics",
                    doctor_id="USR-DOC-1",
                    doctor_name="Dr. M. John",
                    arrival_at=now,
                    status="Waiting",
                    visit_type="New",
                    note="Right shoulder sports injury",
                    vitals={"bloodPressure": "118/76", "pulse": "72", "temperature": "36.7", "height": "172", "weight": "68", "oxygenSaturation": "99%", "bmi": 23.0},
                )
            )

        if await db.scalar(select(FollowUp).where(FollowUp.id == "FU-501")) is None:
            db.add(
                FollowUp(
                    id="FU-501",
                    patient_id="UHID-1001",
                    department="orthopaedics",
                    doctor_id="USR-DOC-1",
                    doctor_name="Dr. M. John",
                    date=(today + timedelta(days=7)).isoformat(),
                    status="Upcoming",
                    reminder_status="Not sent",
                    note="Review knee physiotherapy progress",
                )
            )

        # 6. Catalog charges & Body region templates
        for cid, name, cat, price, unit, dept in DEFAULT_CHARGES:
            if await db.scalar(select(ChargeCatalogItem).where(ChargeCatalogItem.id == cid)) is None:
                db.add(ChargeCatalogItem(id=cid, name=name, category=cat, price=price, unit=unit, department=dept))

        for idx, (region, fields) in enumerate(DEFAULT_REGIONS):
            if await db.scalar(select(BodyRegionTemplate).where(BodyRegionTemplate.region == region)) is None:
                db.add(BodyRegionTemplate(region=region, fields=fields, medications=[], sort_order=idx))

        default_meds = get_default_medicines()
        for idx, med in enumerate(default_meds, start=101):
            med_id = f"MED-{idx}"
            if await db.scalar(select(MedicineCatalogItem).where(MedicineCatalogItem.id == med_id)) is None:
                db.add(MedicineCatalogItem(id=med_id, **med, is_active=True))

        # 7. Initialize counters safely above seeded IDs
        counter_seeds = {
            "patient": 1008,
            "appointment": 7205,
            "visit": 8805,
            "invoice": 3405,
            "payment": 10,
            "charge": 310,
            "followup": 510,
            "queue": 105,
            "medicine": 100 + len(default_meds),
            f"token:orthopaedics:{today.isoformat()}": 101,
        }
        for cname, cval in counter_seeds.items():
            await db.execute(
                insert(Counter).values(name=cname, value=cval).on_conflict_do_nothing(index_elements=["name"])
            )

        await seed_ortho_exam_catalog(db)
        await seed_past_history_catalog(db)

        await db.execute(
            insert(ClinicSetting)
            .values(key="bmi_scheme", value={"scheme": "asia_pacific"})
            .on_conflict_do_nothing(index_elements=["key"])
        )

        if owns_session:
            await db.commit()
        else:
            await db.flush()
    finally:
        if owns_session:
            await db.close()

    print("Demo seed completed successfully.")
    print("Seeded accounts:")
    print(f"  Admin:       {admin_email}")
    print(f"  Reception:   {rec_email}")
    print(f"  Doctor:      {doc_email}")


if __name__ == "__main__":
    try:
        asyncio.run(seed_all())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
