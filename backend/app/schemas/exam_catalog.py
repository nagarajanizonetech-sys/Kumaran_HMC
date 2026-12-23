from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import CamelModel
from app.schemas.visits import ExamFindingSchema

ExamNodeKindLiteral = Literal["region", "side", "location", "problem_type", "detail", "complaint_chip"]
ContentStatusLiteral = Literal["draft", "reviewed"]
ModalityLiteral = Literal["X-ray", "MRI", "CT", "Ultrasound", "DEXA", "NCV/EMG", "Blood test", "Other"]
PriorityLiteral = Literal["first_line", "if_needed", "specialist"]


class ExamNodeOut(CamelModel):
    id: str
    parent_id: str | None = None
    kind: ExamNodeKindLiteral
    code: str
    label: str
    sort_order: int = 0
    is_active: bool = True
    applies_to: dict[str, Any] = Field(default_factory=dict)
    red_flag: bool = False
    content_status: ContentStatusLiteral = "draft"
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class RegionTreeNodeOut(ExamNodeOut):
    locations: list[ExamNodeOut] = Field(default_factory=list)


class ExaminationTreeResponse(CamelModel):
    content_status_notice: str
    has_draft_content: bool
    complaint_chips: list[ExamNodeOut] = Field(default_factory=list)
    regions: list[RegionTreeNodeOut] = Field(default_factory=list)
    problem_types: list[ExamNodeOut] = Field(default_factory=list)
    detail_nodes: list[ExamNodeOut] = Field(default_factory=list)


class ExamNodeCreateRequest(CamelModel):
    parent_id: str | None = Field(default=None, max_length=64)
    kind: ExamNodeKindLiteral
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=200)
    sort_order: int = 0
    is_active: bool = True
    applies_to: dict[str, Any] = Field(default_factory=dict)
    red_flag: bool = False


class ExamNodeUpdateRequest(CamelModel):
    parent_id: str | None = Field(default=None, max_length=64)
    code: str | None = Field(default=None, min_length=1, max_length=100)
    label: str | None = Field(default=None, min_length=1, max_length=200)
    sort_order: int | None = None
    is_active: bool | None = None
    applies_to: dict[str, Any] | None = None
    red_flag: bool | None = None


class InvestigationCatalogItemOut(CamelModel):
    id: str
    name: str
    modality: ModalityLiteral
    default_view: str = ""
    body_part_code: str | None = None
    is_active: bool = True


class InvestigationCatalogCreateRequest(CamelModel):
    name: str = Field(..., min_length=2, max_length=200)
    modality: ModalityLiteral
    default_view: str = Field(default="", max_length=200)
    body_part_code: str | None = Field(default=None, max_length=100)
    is_active: bool = True


class InvestigationCatalogUpdateRequest(CamelModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    modality: ModalityLiteral | None = None
    default_view: str | None = Field(default=None, max_length=200)
    body_part_code: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


class InvestigationRuleOut(CamelModel):
    id: str
    condition: dict[str, Any]
    investigation_id: str
    priority: PriorityLiteral
    reason: str
    sort_order: int = 0
    is_active: bool = True
    content_status: ContentStatusLiteral = "draft"
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class InvestigationRuleCreateRequest(CamelModel):
    condition: dict[str, Any]
    investigation_id: str = Field(..., min_length=1, max_length=64)
    priority: PriorityLiteral = "first_line"
    reason: str = Field(..., min_length=2, max_length=255)
    sort_order: int = 0
    is_active: bool = True


class InvestigationRuleUpdateRequest(CamelModel):
    condition: dict[str, Any] | None = None
    investigation_id: str | None = Field(default=None, min_length=1, max_length=64)
    priority: PriorityLiteral | None = None
    reason: str | None = Field(default=None, min_length=2, max_length=255)
    sort_order: int | None = None
    is_active: bool | None = None


class InvestigationSuggestionsRequest(CamelModel):
    findings: list[ExamFindingSchema] = Field(default_factory=list)


class InvestigationSuggestionOut(CamelModel):
    investigation_id: str
    name: str
    display_name: str
    modality: ModalityLiteral
    default_view: str = ""
    body_part: str | None = None
    side: str | None = None
    priority: PriorityLiteral
    reasons: list[str] = Field(default_factory=list)
    reason: str


class InvestigationSuggestionsResponse(CamelModel):
    suggestions: list[InvestigationSuggestionOut] = Field(default_factory=list)
    disclaimer: str = "Suggestions are a guide. The doctor decides what to advise."
