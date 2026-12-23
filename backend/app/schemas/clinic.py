import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field, field_validator

from app.schemas.common import CamelModel
from app.services.time_utils import today_ist

DepartmentLiteral = Literal["orthopaedics"]
GenderLiteral = Literal["Female", "Male", "Other", "Prefer not to say"]
VisitTypeLiteral = Literal["New", "Follow-up", "Walk-in"]
QueueStatusLiteral = Literal["Waiting", "Consulting", "Completed"]
PaymentStatusLiteral = Literal["Paid", "Partial", "Due"]
BmiSchemeLiteral = Literal["asia_pacific", "who"]


class VitalsSchema(CamelModel):
    blood_pressure: str = ""
    pulse: str = ""
    temperature: str = ""
    height: str = ""
    weight: str = ""
    oxygen_saturation: str = ""
    bmi: float | None = None
    bmi_category: str | None = None


class BmiSchemeOptionSchema(CamelModel):
    id: BmiSchemeLiteral
    label: str
    cutoffs: dict[str, str]


class BmiSchemeResponseSchema(CamelModel):
    scheme: BmiSchemeLiteral
    schemes: list[BmiSchemeOptionSchema]
    notice: str


class UpdateBmiSchemeRequest(CamelModel):
    scheme: BmiSchemeLiteral


class DoctorRecordSchema(CamelModel):
    id: str
    display_name: str
    department: DepartmentLiteral
    email: str | None = None


class FeeConfigurationSchema(CamelModel):
    orthopaedics: float
    currency: Literal["INR"] = "INR"


class UpdateFeeRequest(CamelModel):
    amount: Decimal = Field(..., ge=0)
    currency: Literal["INR"] = "INR"


def _normalize_area(v: str) -> str:
    cleaned = " ".join(v.split())
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Area must be between 2 and 80 characters.")
    return cleaned


class PatientCreateRequest(CamelModel):
    full_name: str = Field(..., min_length=2, max_length=60)
    date_of_birth: date
    gender: GenderLiteral
    phone: str
    email: str | None = Field(default=None, max_length=80)
    address: str = Field(..., min_length=4, max_length=150)
    area: str = Field(..., min_length=2, max_length=80)
    emergency_contact: str | None = None
    department: DepartmentLiteral

    @field_validator("email", "emergency_contact", "area", mode="before")
    @classmethod
    def empty_optional_to_none(cls, v: Any) -> Any:
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @field_validator("area")
    @classmethod
    def validate_area(cls, v: str) -> str:
        return _normalize_area(v)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        cleaned = v.strip()
        if not re.fullmatch(r"\d{10}", cleaned):
            raise ValueError("Mobile number must be exactly 10 digits.")
        return cleaned

    @field_validator("emergency_contact")
    @classmethod
    def validate_emergency(cls, v: str | None) -> str | None:
        if v is None or v.strip() == "":
            return None
        cleaned = v.strip()
        if not re.fullmatch(r"\d{10}", cleaned):
            raise ValueError("Emergency contact must be a 10-digit mobile number.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str | None) -> str | None:
        if v is None or v.strip() == "":
            return None
        return v.strip()

    @field_validator("email", "emergency_contact", mode="before")
    @classmethod
    def empty_optional_to_none_create(cls, v: Any) -> Any:
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @field_validator("date_of_birth")
    @classmethod
    def validate_dob(cls, v: date) -> date:
        if v < date(1900, 1, 1) or v > today_ist():
            raise ValueError("Date of birth must be between 1900-01-01 and today.")
        return v


class PatientUpdateRequest(CamelModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=60)
    date_of_birth: date | None = None
    gender: GenderLiteral | None = None
    phone: str | None = None
    email: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, min_length=4, max_length=150)
    area: str | None = Field(default=None, max_length=80)
    emergency_contact: str | None = None
    departments: list[DepartmentLiteral] | None = None

    @field_validator("email", "emergency_contact", "area", mode="before")
    @classmethod
    def empty_optional_to_none(cls, v: Any) -> Any:
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @field_validator("area")
    @classmethod
    def validate_area(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _normalize_area(v)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not re.fullmatch(r"\d{10}", cleaned):
            raise ValueError("Mobile number must be exactly 10 digits.")
        return cleaned

    @field_validator("emergency_contact")
    @classmethod
    def validate_emergency(cls, v: str | None) -> str | None:
        if v is None or v.strip() == "":
            return None
        cleaned = v.strip()
        if not re.fullmatch(r"\d{10}", cleaned):
            raise ValueError("Emergency contact must be a 10-digit mobile number.")
        return cleaned

    @field_validator("date_of_birth")
    @classmethod
    def validate_dob(cls, v: date | None) -> date | None:
        if v is not None and (v < date(1900, 1, 1) or v > today_ist()):
            raise ValueError("Date of birth must be between 1900-01-01 and today.")
        return v


class PatientSchema(CamelModel):
    id: str
    full_name: str
    date_of_birth: str
    gender: GenderLiteral
    phone: str
    email: str | None = None
    address: str
    area: str | None = None
    emergency_contact: str | None = None
    departments: list[DepartmentLiteral]
    registered_at: datetime
    latest_visit_at: datetime | None = None


class PatientAreaCountSchema(CamelModel):
    area: str
    count: int


class QueueCreateRequest(CamelModel):
    patient_id: str = Field(..., min_length=1)
    department: DepartmentLiteral
    doctor: str = Field(..., min_length=1, max_length=120)
    visit_type: VisitTypeLiteral
    note: str | None = Field(default=None, max_length=500)
    vitals: VitalsSchema | None = None


class QueueUpdateRequest(CamelModel):
    status: QueueStatusLiteral | None = None
    department: DepartmentLiteral | None = None
    doctor: str | None = Field(default=None, max_length=120)
    visit_type: VisitTypeLiteral | None = None
    note: str | None = Field(default=None, max_length=500)
    vitals: VitalsSchema | None = None
    patient_phone: str | None = None
    patient_full_name: str | None = None
    patient_address: str | None = None


class QueueEntrySchema(CamelModel):
    id: str
    token: str
    patient_id: str
    visit_id: str | None = None
    department: DepartmentLiteral
    doctor: str
    arrival_at: datetime
    status: QueueStatusLiteral
    payment_status: PaymentStatusLiteral
    visit_type: VisitTypeLiteral
    note: str | None = None
    vitals: dict[str, Any] | None = None
