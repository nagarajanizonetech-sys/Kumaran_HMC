from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

from app.services.time_utils import IST, today_ist

BmiSchemeLiteral = Literal["asia_pacific", "who"]

DEFAULT_BMI_SCHEME: BmiSchemeLiteral = "asia_pacific"

MIN_HEIGHT_CM = Decimal("30")
MAX_HEIGHT_CM = Decimal("250")
MIN_WEIGHT_KG = Decimal("1")
MAX_WEIGHT_KG = Decimal("400")

_HEIGHT_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*(cm|cms|m)?$", re.IGNORECASE)
_WEIGHT_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*(kg|kgs)?$", re.IGNORECASE)

BMI_SCHEME_DEFINITIONS: list[dict[str, Any]] = [
    {
        "id": "asia_pacific",
        "label": "Asia-Pacific (WHO Western Pacific)",
        "cutoffs": {
            "underweight": "< 18.5",
            "normal": "18.5 – 22.9",
            "overweight": "23.0 – 24.9",
            "obese": ">= 25.0",
        },
    },
    {
        "id": "who",
        "label": "WHO Global",
        "cutoffs": {
            "underweight": "< 18.5",
            "normal": "18.5 – 24.9",
            "overweight": "25.0 – 29.9",
            "obese": ">= 30.0",
        },
    },
]


def parse_height_cm(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float, Decimal)):
        try:
            val = Decimal(str(raw))
        except InvalidOperation:
            return None
        if not val.is_finite() or val < MIN_HEIGHT_CM or val > MAX_HEIGHT_CM:
            return None
        return val
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    m = _HEIGHT_RE.match(text)
    if not m:
        return None
    try:
        val = Decimal(m.group(1))
    except InvalidOperation:
        return None
    if not val.is_finite():
        return None
    unit = (m.group(2) or "cm").lower()
    if unit == "m":
        val = val * Decimal("100")
    if val < MIN_HEIGHT_CM or val > MAX_HEIGHT_CM:
        return None
    return val


def parse_weight_kg(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float, Decimal)):
        try:
            val = Decimal(str(raw))
        except InvalidOperation:
            return None
        if not val.is_finite() or val < MIN_WEIGHT_KG or val > MAX_WEIGHT_KG:
            return None
        return val
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    m = _WEIGHT_RE.match(text)
    if not m:
        return None
    try:
        val = Decimal(m.group(1))
    except InvalidOperation:
        return None
    if not val.is_finite() or val < MIN_WEIGHT_KG or val > MAX_WEIGHT_KG:
        return None
    return val


def calculate_bmi(height_raw: Any, weight_raw: Any) -> float | None:
    """Compute BMI (kg/m^2) rounded to 1 decimal place using half-up rounding."""
    h_cm = parse_height_cm(height_raw)
    w_kg = parse_weight_kg(weight_raw)
    if h_cm is None or w_kg is None:
        return None
    h_m = h_cm / Decimal("100")
    denom = h_m * h_m
    if denom <= 0:
        return None
    raw_bmi = w_kg / denom
    rounded = raw_bmi.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return float(rounded)


def compute_age_years(dob: date | str | None, at_dt: datetime | date | None = None) -> int | None:
    if dob is None:
        return None
    if isinstance(dob, str):
        s = dob.strip()
        if not s:
            return None
        try:
            dob_date = date.fromisoformat(s[:10])
        except ValueError:
            return None
    else:
        dob_date = dob

    if at_dt is None:
        ref_date = today_ist()
    elif isinstance(at_dt, datetime):
        dt = at_dt if at_dt.tzinfo else at_dt.replace(tzinfo=IST)
        ref_date = dt.astimezone(IST).date()
    else:
        ref_date = at_dt

    years = ref_date.year - dob_date.year - ((ref_date.month, ref_date.day) < (dob_date.month, dob_date.day))
    return years if years >= 0 else None


def get_bmi_category(
    bmi: float | None,
    age_years: int | None,
    scheme: BmiSchemeLiteral = DEFAULT_BMI_SCHEME,
) -> str | None:
    if bmi is None or age_years is None or age_years < 18:
        return None
    try:
        val = Decimal(str(bmi))
    except InvalidOperation:
        return None
    if not val.is_finite() or val <= 0:
        return None

    if val < Decimal("18.5"):
        return "Underweight"
    if scheme == "who":
        if val < Decimal("25.0"):
            return "Normal"
        if val < Decimal("30.0"):
            return "Overweight"
        return "Obese"
    # Default: asia_pacific
    if val < Decimal("23.0"):
        return "Normal"
    if val < Decimal("25.0"):
        return "Overweight"
    return "Obese"


def enrich_vitals_for_write(vitals_data: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize vitals JSONB for persistence, computing bmi server-side and ignoring client bmi."""
    src = dict(vitals_data or {})
    cleaned: dict[str, Any] = {
        "bloodPressure": str(src.get("bloodPressure") or ""),
        "pulse": str(src.get("pulse") or ""),
        "temperature": str(src.get("temperature") or ""),
        "height": str(src.get("height") or ""),
        "weight": str(src.get("weight") or ""),
        "oxygenSaturation": str(src.get("oxygenSaturation") or ""),
    }
    cleaned["bmi"] = calculate_bmi(cleaned["height"], cleaned["weight"])
    return cleaned


def resolve_vitals_for_response(
    vitals_data: dict[str, Any] | None,
    *,
    dob: date | str | None = None,
    at_dt: datetime | date | None = None,
    scheme: BmiSchemeLiteral = DEFAULT_BMI_SCHEME,
) -> dict[str, Any]:
    """Build camelCase vitals dict with bmi and derived bmiCategory for API responses."""
    src = vitals_data or {}
    height = str(src.get("height") or "")
    weight = str(src.get("weight") or "")
    stored_bmi = src.get("bmi")
    bmi_val: float | None = None
    if isinstance(stored_bmi, (int, float, Decimal)) and not isinstance(stored_bmi, bool):
        bmi_val = float(Decimal(str(stored_bmi)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    if bmi_val is None and (height.strip() or weight.strip()):
        bmi_val = calculate_bmi(height, weight)

    age_years = compute_age_years(dob, at_dt)
    category = get_bmi_category(bmi_val, age_years, scheme)

    return {
        "bloodPressure": str(src.get("bloodPressure") or ""),
        "pulse": str(src.get("pulse") or ""),
        "temperature": str(src.get("temperature") or ""),
        "height": height,
        "weight": weight,
        "oxygenSaturation": str(src.get("oxygenSaturation") or ""),
        "bmi": bmi_val,
        "bmiCategory": category,
    }
