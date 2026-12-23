from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Counter(Base):
    __tablename__ = "counters"

    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class FeeSetting(Base):
    __tablename__ = "fee_settings"

    department: Mapped[str] = mapped_column(String(32), ForeignKey("departments.id"), primary_key=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ClinicSetting(Base):
    __tablename__ = "clinic_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(64), ForeignKey("users.id"), nullable=True)


class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (
        CheckConstraint("gender IN ('Female', 'Male', 'Other', 'Prefer not to say')", name="ck_patients_gender"),
        Index("ix_patients_phone", "phone"),
        Index("ix_patients_full_name_lower", func.lower("full_name")),
        Index("ix_patients_area_lower", func.lower("area")),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    gender: Mapped[str] = mapped_column(String(32), nullable=False)
    phone: Mapped[str] = mapped_column(String(24), nullable=False)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    area: Mapped[str | None] = mapped_column(String(80), nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(24), nullable=True)
    departments: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    latest_visit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("visit_type IN ('New', 'Follow-up', 'Walk-in')", name="ck_appointments_visit_type"),
        CheckConstraint(
            "status IN ('Scheduled', 'Checked-in', 'In progress', 'Completed', 'Cancelled', 'No-show')",
            name="ck_appointments_status",
        ),
        Index("ix_appointments_dept_starts_at", "department", "starts_at"),
        Index("ix_appointments_doctor_starts_at", "doctor_id", "starts_at"),
        Index("ix_appointments_patient", "patient_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(32), ForeignKey("patients.id"), nullable=False)
    department: Mapped[str] = mapped_column(String(32), ForeignKey("departments.id"), nullable=False)
    doctor_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("users.id"), nullable=True)
    doctor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    visit_type: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Scheduled")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Visit(Base):
    __tablename__ = "visits"
    __table_args__ = (
        CheckConstraint("status IN ('Draft', 'Finalized')", name="ck_visits_status"),
        CheckConstraint("side IN ('Left', 'Right', 'Bilateral', 'Not applicable')", name="ck_visits_side"),
        Index("ix_visits_patient_dept", "patient_id", "department"),
        Index("ix_visits_dept_visited_at", "department", "visited_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(32), ForeignKey("patients.id"), nullable=False)
    department: Mapped[str] = mapped_column(String(32), ForeignKey("departments.id"), nullable=False)
    doctor_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("users.id"), nullable=True)
    visited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    vitals: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    symptoms: Mapped[str] = mapped_column(Text, nullable=False, default="")
    medical_history: Mapped[str] = mapped_column(Text, nullable=False, default="")
    allergies: Mapped[str] = mapped_column(Text, nullable=False, default="")
    examination: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assessment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    diagnosis: Mapped[str] = mapped_column(Text, nullable=False, default="")
    treatment_plan: Mapped[str] = mapped_column(Text, nullable=False, default="")
    investigation: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pain_location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    side: Mapped[str] = mapped_column(String(24), nullable=False, default="Not applicable")
    body_region_template: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    examination_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    investigation_orders: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    past_history_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    past_history_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    past_history_reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"
    __table_args__ = (Index("ix_prescription_items_visit", "visit_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    visit_id: Mapped[str] = mapped_column(String(32), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    medicine_name: Mapped[str] = mapped_column(String(200), nullable=False)
    strength: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    dosage: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    route: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    frequency: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    duration: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    applied_areas: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PrescriptionImage(Base):
    __tablename__ = "prescription_images"
    __table_args__ = (Index("ix_prescription_images_visit", "visit_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    visit_id: Mapped[str] = mapped_column(String(32), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)


class VisitProcedure(Base):
    __tablename__ = "visit_procedures"
    __table_args__ = (Index("ix_visit_procedures_visit", "visit_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    visit_id: Mapped[str] = mapped_column(String(32), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    added_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)


class QueueEntry(Base):
    __tablename__ = "queue_entries"
    __table_args__ = (
        CheckConstraint("status IN ('Waiting', 'Consulting', 'Completed')", name="ck_queue_status"),
        CheckConstraint("visit_type IN ('New', 'Follow-up', 'Walk-in')", name="ck_queue_visit_type"),
        Index("ix_queue_dept_arrival", "department", "arrival_at"),
        Index("ix_queue_patient_dept", "patient_id", "department"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    token: Mapped[str] = mapped_column(String(24), nullable=False)
    patient_id: Mapped[str] = mapped_column(String(32), ForeignKey("patients.id"), nullable=False)
    visit_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("visits.id"), nullable=True)
    department: Mapped[str] = mapped_column(String(32), ForeignKey("departments.id"), nullable=False)
    doctor_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("users.id"), nullable=True)
    doctor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Waiting")
    visit_type: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    vitals: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_patient", "patient_id"),
        Index("ix_invoices_dept_date", "department", "date"),
        Index("ix_invoices_visit", "visit_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(32), ForeignKey("patients.id"), nullable=False)
    visit_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("visits.id"), nullable=True)
    department: Mapped[str] = mapped_column(String(32), ForeignKey("departments.id"), nullable=False)
    visit_label: Mapped[str] = mapped_column(String(120), nullable=False)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    consultation_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)


class InvoiceCharge(Base):
    __tablename__ = "invoice_charges"
    __table_args__ = (Index("ix_invoice_charges_invoice", "invoice_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(String(32), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    visit_procedure_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    added_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("method IN ('Cash', 'UPI', 'GPay', 'PhonePe', 'Card', 'Other')", name="ck_payments_method"),
        Index("ix_payments_invoice", "invoice_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(String(32), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(24), nullable=False)
    transaction_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (Index("ix_refunds_invoice", "invoice_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(String(32), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(24), nullable=False, default="Cash")
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    refunded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    refunded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("key", "user_id", "endpoint", name="uq_idempotency_key_user_endpoint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(160), nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(160), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
