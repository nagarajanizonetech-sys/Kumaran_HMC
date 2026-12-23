from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field

from app.schemas.clinic import DepartmentLiteral, VitalsSchema
from app.schemas.common import CamelModel

SideLiteral = Literal["Left", "Right", "Bilateral", "Not applicable"]
ConsultationStatusLiteral = Literal["Draft", "Finalized"]


class PrescriptionItemSchema(CamelModel):
    id: str
    medicine_name: str
    strength: str = ""
    dosage: str = ""
    route: str = ""
    frequency: str = ""
    duration: str = ""
    instructions: str = ""
    applied_areas: list[str] | None = None


class PrescriptionImageSchema(CamelModel):
    id: str
    name: str
    mime_type: str
    size: int
    uploaded_at: datetime
    url: str | None = None


class ChargeItemSchema(CamelModel):
    id: str
    description: str
    amount: float
    added_by: str
    created_at: datetime
    qty: int | None = None
    unit_price: float | None = None


class PatientDocumentSchema(CamelModel):
    id: str
    patient_id: str
    visit_id: str | None = None
    investigation_order_id: str | None = None
    requested_label: str | None = None
    unskipped_order: bool = False
    name: str
    mime_type: str
    size: int
    category: str
    uploaded_at: datetime
    url: str | None = None


class BodyRegionTemplateDataSchema(CamelModel):
    region: str
    side: SideLiteral
    examination_fields: dict[str, str] = Field(default_factory=dict)
    findings: str = ""
    treatment_advice: str = ""
    prescription: str = ""
    follow_up_instructions: str = ""


class ExamFindingSchema(CamelModel):
    id: str = Field(..., min_length=1, max_length=64)
    region_code: str = Field(..., min_length=1, max_length=100)
    side: str | None = Field(default=None, max_length=40)
    level: str | None = Field(default=None, max_length=60)
    location_codes: list[str] = Field(default_factory=list)
    problem_type_codes: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=2000)
    free_text_other: str | None = Field(default=None, max_length=500)
    red_flag: bool = False
    path_labels: dict[str, Any] = Field(default_factory=dict)


class InvestigationOrderSchema(CamelModel):
    id: str = Field(default="", max_length=64)
    investigation_id: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    modality: str = Field(default="Other", max_length=40)
    default_view: str = Field(default="", max_length=200)
    body_part: str | None = Field(default=None, max_length=120)
    side: str | None = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=500)
    reason: str = Field(default="", max_length=500)
    priority: str | None = Field(default=None, max_length=32)
    advised_at: str | None = Field(default=None, max_length=64)
    advised_by: str | None = Field(default=None, max_length=120)
    is_custom: bool = False
    skipped: bool = False
    skipped_reason: str | None = Field(default=None, max_length=200)
    skipped_by: str | None = Field(default=None, max_length=120)
    skipped_at: str | None = Field(default=None, max_length=64)
    status: Literal["Pending", "Received", "Skipped"] = "Pending"
    document_count: int = 0


class SkipInvestigationOrderRequest(CamelModel):
    skipped: bool
    reason: str | None = Field(default=None, max_length=200)


class PendingInvestigationOut(CamelModel):
    visit_id: str
    visited_at: datetime
    visit_status: ConsultationStatusLiteral
    order_id: str
    name: str
    modality: str
    default_view: str = ""
    body_part: str | None = None
    side: str | None = None
    reason: str = ""
    priority: str | None = None
    advised_at: str | None = None


class ConsultationSchema(CamelModel):
    id: str
    patient_id: str
    department: DepartmentLiteral
    visited_at: datetime
    vitals: VitalsSchema
    symptoms: str = ""
    medical_history: str = ""
    allergies: str = ""
    examination: str = ""
    assessment: str = ""
    diagnosis: str = ""
    treatment_plan: str = ""
    investigation: str | None = None
    prescription: list[PrescriptionItemSchema] = Field(default_factory=list)
    prescription_images: list[PrescriptionImageSchema] = Field(default_factory=list)
    documents: list[PatientDocumentSchema] = Field(default_factory=list)
    procedures: list[ChargeItemSchema] = Field(default_factory=list)
    follow_up_date: str | None = None
    pain_location: str | None = None
    side: SideLiteral | None = "Not applicable"
    body_region_template: dict[str, Any] | None = None
    examination_findings: list[ExamFindingSchema] = Field(default_factory=list)
    investigation_orders: list[InvestigationOrderSchema] = Field(default_factory=list)
    past_history_snapshot: dict[str, Any] | None = None
    past_history_reviewed_at: datetime | None = None
    past_history_reviewed_by_name: str | None = None
    status: ConsultationStatusLiteral
    version: int


class SaveConsultationRequest(CamelModel):
    visit_id: str | None = None
    patient_id: str | None = None
    department: DepartmentLiteral | None = None
    version: int | None = None
    vitals: VitalsSchema | None = None
    symptoms: str | None = None
    medical_history: str | None = None
    allergies: str | None = None
    examination: str | None = None
    assessment: str | None = None
    diagnosis: str | None = None
    treatment_plan: str | None = None
    investigation: str | None = None
    prescription: list[PrescriptionItemSchema] | None = None
    procedures: list[Any] | None = None
    follow_up_date: str | None = None
    pain_location: str | None = None
    side: SideLiteral | None = None
    body_region_template: dict[str, Any] | None = None
    examination_findings: list[ExamFindingSchema] | None = None
    investigation_orders: list[InvestigationOrderSchema] | None = None
    status: ConsultationStatusLiteral | None = None


class CreateVisitChargeRequest(CamelModel):
    description: str = Field(..., min_length=2, max_length=255)
    amount: Decimal = Field(..., gt=0)
    qty: int | None = Field(default=None, ge=1)
    unit_price: Decimal | None = Field(default=None, gt=0)
