from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator

from app.schemas.common import CamelModel

SectionStatusLiteral = Literal["not_asked", "none", "has_entries"]
YesNoUnknownLiteral = Literal["yes", "no", "unknown"]
CatalogSectionLiteral = Literal[
    "medical",
    "surgical",
    "injury",
    "drug_group",
    "allergy",
    "family",
    "personal",
    "menstrual",
]


def _trim_opt(v: str | None, max_len: int) -> str | None:
    if v is None:
        return None
    s = v.strip()
    return s[:max_len] if s else None


class MedicalHistoryItemSchema(CamelModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=200)
    other_text: str | None = Field(default=None, max_length=200)
    since: str | None = Field(default=None, max_length=80)
    under_treatment: bool | None = None
    controlled: YesNoUnknownLiteral | None = None
    note: str | None = Field(default=None, max_length=300)


class MedicalHistorySectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    items: list[MedicalHistoryItemSchema] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class SurgicalHistoryItemSchema(CamelModel):
    id: str = Field(default="", max_length=64)
    operation_code: str = Field(default="other", max_length=100)
    operation_label: str = Field(..., min_length=1, max_length=200)
    site: str = Field(default="", max_length=120)
    side: Literal["Left", "Right", "Both", "Not applicable"] = "Not applicable"
    year: str | None = Field(default=None, max_length=24)
    implant_present: bool = False
    implant_details: str | None = Field(default=None, max_length=200)
    complications: str | None = Field(default=None, max_length=240)
    note: str | None = Field(default=None, max_length=300)


class SurgicalHistorySectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    items: list[SurgicalHistoryItemSchema] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class PreviousInjuryItemSchema(CamelModel):
    id: str = Field(default="", max_length=64)
    site: str = Field(..., min_length=1, max_length=120)
    side: Literal["Left", "Right", "Both", "Not applicable"] = "Not applicable"
    injury_type: str = Field(default="fracture", max_length=80)
    injury_type_label: str = Field(default="Fracture", max_length=120)
    year: str | None = Field(default=None, max_length=24)
    treatment: Literal["cast", "surgery", "physiotherapy", "none", "other"] = "none"
    healed_well: YesNoUnknownLiteral = "unknown"
    note: str | None = Field(default=None, max_length=300)


class PreviousInjuriesSectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    items: list[PreviousInjuryItemSchema] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class DrugGroupItemSchema(CamelModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=200)
    other_text: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=240)


class CurrentMedicineEntrySchema(CamelModel):
    id: str = Field(default="", max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    dose: str | None = Field(default=None, max_length=100)
    since: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=240)


class DrugHistorySectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    items: list[DrugGroupItemSchema] = Field(default_factory=list)
    medicines: list[CurrentMedicineEntrySchema] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class AllergyEntrySchema(CamelModel):
    id: str = Field(default="", max_length=64)
    allergy_type: Literal["Drug", "Latex", "Adhesive / plaster", "Food", "Other"] = "Drug"
    substance: str = Field(..., min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=100)
    reaction: str | None = Field(default=None, max_length=120)
    severity: Literal["mild", "moderate", "severe"] | None = None
    note: str | None = Field(default=None, max_length=240)


class AllergiesSectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    no_known_allergies: bool = False
    items: list[AllergyEntrySchema] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class FamilyHistoryItemSchema(CamelModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=200)
    other_text: str | None = Field(default=None, max_length=200)
    who: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=240)


class FamilyHistorySectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    items: list[FamilyHistoryItemSchema] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class PersonalSocialSectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    occupation: str | None = Field(default=None, max_length=160)
    dominant_hand: Literal["Right", "Left", "Ambidextrous", ""] | None = ""
    smoking: Literal["Never", "Former", "Current", ""] | None = ""
    smoking_details: str | None = Field(default=None, max_length=120)
    alcohol: Literal["None", "Occasional", "Regular", ""] | None = ""
    physical_activity: Literal["Sedentary", "Light", "Moderate", "Heavy", "Sports person", ""] | None = ""
    sport_name: str | None = Field(default=None, max_length=120)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class MenstrualObstetricSectionSchema(CamelModel):
    status: SectionStatusLiteral = "not_asked"
    menstrual_status: Literal["Regular", "Irregular", "Menopause", "Not applicable", ""] | None = ""
    age_at_menopause: str | None = Field(default=None, max_length=24)
    gravida: str | None = Field(default=None, max_length=16)
    para: str | None = Field(default=None, max_length=16)
    abortions: str | None = Field(default=None, max_length=16)
    currently_pregnant_or_breastfeeding: bool = False
    hormone_therapy: bool = False
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: Any) -> str:
        return str(v or "").strip()[:1000]


class PastHistoryDataSchema(CamelModel):
    schema_version: int = 1
    medical: MedicalHistorySectionSchema = Field(default_factory=MedicalHistorySectionSchema)
    surgical: SurgicalHistorySectionSchema = Field(default_factory=SurgicalHistorySectionSchema)
    injuries: PreviousInjuriesSectionSchema = Field(default_factory=PreviousInjuriesSectionSchema)
    drugs: DrugHistorySectionSchema = Field(default_factory=DrugHistorySectionSchema)
    allergies: AllergiesSectionSchema = Field(default_factory=AllergiesSectionSchema)
    family: FamilyHistorySectionSchema = Field(default_factory=FamilyHistorySectionSchema)
    personal: PersonalSocialSectionSchema = Field(default_factory=PersonalSocialSectionSchema)
    menstrual: MenstrualObstetricSectionSchema = Field(default_factory=MenstrualObstetricSectionSchema)


def default_past_history_data() -> dict[str, Any]:
    return PastHistoryDataSchema().model_dump(by_alias=True)


class PatientPastHistoryResponse(CamelModel):
    patient_id: str
    data: PastHistoryDataSchema
    version: int
    updated_at: datetime | None = None
    updated_by_name: str | None = None


class SavePastHistoryRequest(CamelModel):
    version: int = Field(..., ge=1)
    data: PastHistoryDataSchema


class PastHistoryRevisionOut(CamelModel):
    id: int
    patient_id: str
    version: int
    changed_sections: list[str] = Field(default_factory=list)
    changed_by_name: str | None = None
    changed_at: datetime
    data: PastHistoryDataSchema


class PastHistoryCatalogItemOut(CamelModel):
    id: str
    section: CatalogSectionLiteral
    code: str
    label: str
    sort_order: int = 0
    is_active: bool = True
    config: dict[str, Any] = Field(default_factory=dict)
    content_status: Literal["draft", "reviewed"] = "draft"
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class PastHistoryCatalogResponse(CamelModel):
    content_status_notice: str
    has_draft_content: bool
    sections: dict[str, list[PastHistoryCatalogItemOut]] = Field(default_factory=dict)
    allergy_synonyms: dict[str, list[str]] = Field(default_factory=dict)


class PastHistoryCatalogCreateRequest(CamelModel):
    section: CatalogSectionLiteral
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=200)
    sort_order: int = 0
    is_active: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class PastHistoryCatalogUpdateRequest(CamelModel):
    code: str | None = Field(default=None, min_length=1, max_length=100)
    label: str | None = Field(default=None, min_length=1, max_length=200)
    sort_order: int | None = None
    is_active: bool | None = None
    config: dict[str, Any] | None = None


def generate_legacy_history_texts(raw: dict[str, Any] | None) -> tuple[str, str]:
    """Build readable legacy medicalHistory and allergies text from structured Past History."""
    if not raw:
        return "", ""
    data = PastHistoryDataSchema.model_validate(raw)

    # Allergies text
    allergy_parts: list[str] = []
    if data.allergies.no_known_allergies or data.allergies.status == "none":
        allergy_text = "No known allergies"
    elif data.allergies.items:
        for item in data.allergies.items:
            detail = [item.substance]
            if item.reaction:
                detail.append(item.reaction)
            if item.severity:
                detail.append(item.severity)
            allergy_parts.append(" - ".join(detail))
        allergy_text = "; ".join(allergy_parts)
        if data.allergies.notes:
            allergy_text += f" ({data.allergies.notes})"
    elif data.allergies.notes:
        allergy_text = data.allergies.notes
    else:
        allergy_text = ""

    # Medical / Surgical / Drug / Injury summary text
    med_lines: list[str] = []
    if data.medical.status == "has_entries" and data.medical.items:
        labels = [
            f"{i.other_text if i.code == 'other' and i.other_text else i.label}"
            + (f" (since {i.since})" if i.since else "")
            for i in data.medical.items
        ]
        med_lines.append("Medical: " + ", ".join(labels))
    elif data.medical.status == "none":
        med_lines.append("Medical: None")

    if data.surgical.status == "has_entries" and data.surgical.items:
        surgs = [
            f"{i.operation_label}" + (f" ({i.side} {i.site})".replace("Not applicable ", "") if i.site else "")
            + (f" [{i.year}]" if i.year else "")
            + (" [Implant]" if i.implant_present else "")
            for i in data.surgical.items
        ]
        med_lines.append("Surgical: " + "; ".join(surgs))

    if data.injuries.status == "has_entries" and data.injuries.items:
        injs = [f"{i.injury_type_label} ({i.site})" for i in data.injuries.items]
        med_lines.append("Previous injuries: " + "; ".join(injs))

    if data.drugs.status == "has_entries" and (data.drugs.items or data.drugs.medicines):
        d_labels = [i.other_text if i.code == "other" and i.other_text else i.label for i in data.drugs.items]
        m_labels = [f"{m.name} {m.dose or ''}".strip() for m in data.drugs.medicines]
        med_lines.append("Current drugs: " + ", ".join(d_labels + m_labels))

    if data.family.status == "has_entries" and data.family.items:
        f_labels = [
            (i.other_text if i.code == "other" and i.other_text else i.label) + (f" ({i.who})" if i.who else "")
            for i in data.family.items
        ]
        med_lines.append("Family: " + ", ".join(f_labels))

    return "\n".join(med_lines), allergy_text
