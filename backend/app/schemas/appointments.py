from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.clinic import DepartmentLiteral, VisitTypeLiteral
from app.schemas.common import CamelModel

AppointmentStatusLiteral = Literal[
    "Scheduled",
    "Checked-in",
    "In progress",
    "Completed",
    "Cancelled",
    "No-show",
]


class AppointmentCreateRequest(CamelModel):
    patient_id: str = Field(..., min_length=1)
    department: DepartmentLiteral
    doctor: str = Field(..., min_length=1, max_length=120)
    starts_at: datetime
    visit_type: VisitTypeLiteral
    note: str | None = Field(default=None, max_length=240)


class AppointmentUpdateRequest(CamelModel):
    department: DepartmentLiteral | None = None
    doctor: str | None = Field(default=None, max_length=120)
    starts_at: datetime | None = None
    visit_type: VisitTypeLiteral | None = None
    note: str | None = Field(default=None, max_length=240)
    status: AppointmentStatusLiteral | None = None


class AppointmentSchema(CamelModel):
    id: str
    patient_id: str
    department: DepartmentLiteral
    doctor: str
    starts_at: datetime
    visit_type: VisitTypeLiteral
    note: str | None = None
    status: AppointmentStatusLiteral
