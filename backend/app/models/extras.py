from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class FollowUp(Base):
    __tablename__ = "follow_ups"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Upcoming', 'Completed', 'Overdue', 'Rescheduled', 'Cancelled')",
            name="ck_follow_ups_status",
        ),
        CheckConstraint(
            "reminder_status IN ('Not sent', 'Queued', 'Sent')",
            name="ck_follow_ups_reminder_status",
        ),
        Index("ix_follow_ups_dept_date", "department", "date"),
        Index("ix_follow_ups_patient", "patient_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(32), ForeignKey("patients.id"), nullable=False)
    department: Mapped[str] = mapped_column(String(32), ForeignKey("departments.id"), nullable=False)
    doctor_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("users.id"), nullable=True)
    doctor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    date: Mapped[str] = mapped_column(String(16), nullable=False)  # YYYY-MM-DD
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Upcoming")
    reminder_status: Mapped[str] = mapped_column(String(24), nullable=False, default="Not sent")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_patient", "patient_id"),
        Index("ix_documents_visit", "visit_id"),
        Index("ix_documents_investigation_order", "investigation_order_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(32), ForeignKey("patients.id"), nullable=False)
    visit_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("visits.id", ondelete="SET NULL"), nullable=True)
    investigation_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requested_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    department: Mapped[str | None] = mapped_column(String(32), ForeignKey("departments.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(32), nullable=False, default="local")
    storage_meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChargeCatalogItem(Base):
    __tablename__ = "charge_catalog"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Injection', 'Consumable', 'Procedure', 'Service', 'Other')",
            name="ck_charge_catalog_category",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    department: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MedicineCatalogItem(Base):
    __tablename__ = "medicine_catalog"
    __table_args__ = (
        CheckConstraint(
            "form IN ('Tablet', 'Capsule', 'Syrup', 'Injection', 'Ointment/Gel', 'Drops', 'Other')",
            name="ck_medicine_catalog_form",
        ),
        Index(
            "uq_medicine_catalog_name_strength_active",
            text("lower(name)"),
            text("lower(strength)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    strength: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    form: Mapped[str] = mapped_column(String(32), nullable=False, default="Tablet")
    default_dosage: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    default_route: Mapped[str] = mapped_column(String(64), nullable=False, default="Oral")
    default_frequency: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    default_duration: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    default_instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BodyRegionTemplate(Base):
    __tablename__ = "body_region_templates"

    region: Mapped[str] = mapped_column(String(80), primary_key=True)
    fields: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    medications: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Enquiry(Base):
    __tablename__ = "enquiries"
    __table_args__ = (
        CheckConstraint("status IN ('New', 'Contacted', 'Scheduled', 'Closed')", name="ck_enquiries_status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(24), nullable=False)
    concern: Mapped[str | None] = mapped_column(String(160), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="New")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ExamCatalogNode(Base):
    __tablename__ = "exam_catalog_nodes"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('region', 'side', 'location', 'problem_type', 'detail', 'complaint_chip')",
            name="ck_exam_catalog_nodes_kind",
        ),
        CheckConstraint(
            "content_status IN ('draft', 'reviewed')",
            name="ck_exam_catalog_nodes_content_status",
        ),
        Index("ix_exam_catalog_nodes_parent", "parent_id"),
        Index("ix_exam_catalog_nodes_kind_active", "kind", "is_active"),
        Index(
            "uq_exam_catalog_nodes_active_slug",
            "kind",
            text("COALESCE(parent_id, '')"),
            text("lower(code)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("exam_catalog_nodes.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    applies_to: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    red_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InvestigationCatalogItem(Base):
    __tablename__ = "investigation_catalog"
    __table_args__ = (
        CheckConstraint(
            "modality IN ('X-ray', 'MRI', 'CT', 'Ultrasound', 'DEXA', 'NCV/EMG', 'Blood test', 'Other')",
            name="ck_investigation_catalog_modality",
        ),
        Index("ix_investigation_catalog_modality_active", "modality", "is_active"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    modality: Mapped[str] = mapped_column(String(32), nullable=False)
    default_view: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    body_part_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InvestigationRule(Base):
    __tablename__ = "investigation_rules"
    __table_args__ = (
        CheckConstraint(
            "priority IN ('first_line', 'if_needed', 'specialist')",
            name="ck_investigation_rules_priority",
        ),
        CheckConstraint(
            "content_status IN ('draft', 'reviewed')",
            name="ck_investigation_rules_content_status",
        ),
        Index("ix_investigation_rules_active_sort", "is_active", "sort_order"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    condition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigation_catalog.id", ondelete="CASCADE"), nullable=False
    )
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="first_line")
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    content_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PatientPastHistory(Base):
    __tablename__ = "patient_past_history"

    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_by_name: Mapped[str | None] = mapped_column(String(120), nullable=True)


class PatientPastHistoryRevision(Base):
    __tablename__ = "patient_past_history_revisions"
    __table_args__ = (Index("ix_patient_past_history_revisions_patient", "patient_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    changed_sections: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    changed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changed_by_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PastHistoryCatalogItem(Base):
    __tablename__ = "past_history_catalog"
    __table_args__ = (
        CheckConstraint(
            "section IN ('medical', 'surgical', 'injury', 'drug_group', 'allergy', 'family', 'personal', 'menstrual')",
            name="ck_past_history_catalog_section",
        ),
        CheckConstraint(
            "content_status IN ('draft', 'reviewed')",
            name="ck_past_history_catalog_content_status",
        ),
        Index("ix_past_history_catalog_section_active", "section", "is_active"),
        Index(
            "uq_past_history_catalog_active_code",
            "section",
            text("lower(code)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    section: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    content_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
