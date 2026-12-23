"""Pure rule-based investigation suggestion matching engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PRIORITY_RANK = {"first_line": 0, "if_needed": 1, "specialist": 2}
_UNIT_DAYS = {"days": 1, "weeks": 7, "months": 30, "years": 365}


def duration_to_days(details: dict[str, Any] | None) -> int | None:
    if not details:
        return None
    raw_val = details.get("durationValue")
    raw_unit = str(details.get("durationUnit") or "").strip().lower()
    if raw_val is None or raw_val == "":
        return None
    try:
        val = float(raw_val)
    except (TypeError, ValueError):
        return None
    if val < 0:
        return None
    mult = _UNIT_DAYS.get(raw_unit)
    if not mult:
        return None
    return int(val * mult)


def rule_matches_finding(rule_condition: dict[str, Any], finding: dict[str, Any]) -> bool:
    if not rule_condition:
        return False

    region_code = str(finding.get("regionCode") or "").strip().lower()
    if not region_code:
        return False

    cond_region = rule_condition.get("region")
    if cond_region is not None:
        allowed_regions = (
            [str(r).strip().lower() for r in cond_region]
            if isinstance(cond_region, list)
            else [str(cond_region).strip().lower()]
        )
        if region_code not in allowed_regions:
            return False

    cond_locations = rule_condition.get("locations")
    if cond_locations:
        finding_locs = {str(x).strip().lower() for x in (finding.get("locationCodes") or [])}
        wanted_locs = {str(x).strip().lower() for x in cond_locations}
        if not (finding_locs & wanted_locs):
            return False

    cond_problems = rule_condition.get("problemTypes")
    if cond_problems:
        finding_probs = {str(x).strip().lower() for x in (finding.get("problemTypeCodes") or [])}
        wanted_probs = {str(x).strip().lower() for x in cond_problems}
        if not (finding_probs & wanted_probs):
            return False

    if rule_condition.get("redFlag") is True and not bool(finding.get("redFlag")):
        return False

    details = finding.get("details") or {}
    cond_onset = rule_condition.get("onset")
    if cond_onset is not None:
        onset_val = str(details.get("onset") or "").strip().lower()
        allowed_onsets = (
            {str(x).strip().lower() for x in cond_onset}
            if isinstance(cond_onset, list)
            else {str(cond_onset).strip().lower()}
        )
        if onset_val not in allowed_onsets:
            return False

    min_days = rule_condition.get("minDurationDays")
    if min_days is not None:
        actual_days = duration_to_days(details)
        if actual_days is None or actual_days < int(min_days):
            return False

    return True


@dataclass(frozen=True)
class CatalogItemInfo:
    id: str
    name: str
    modality: str
    default_view: str
    body_part_code: str | None


@dataclass(frozen=True)
class RuleInfo:
    id: str
    condition: dict[str, Any]
    investigation_id: str
    priority: str
    reason: str
    sort_order: int = 0


def match_investigation_suggestions(
    findings: list[dict[str, Any]],
    rules: list[RuleInfo],
    catalog_by_id: dict[str, CatalogItemInfo],
    region_labels_by_code: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate active investigation rules against examination findings and de-duplicate."""
    if not findings or not rules:
        return []

    labels_map = region_labels_by_code or {}
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}

    for finding in findings:
        region_code = str(finding.get("regionCode") or "").strip()
        if not region_code:
            continue
        # Unknown region falls back cleanly to no suggestions if not in catalog/rules
        region_label = (
            labels_map.get(region_code.lower())
            or str((finding.get("pathLabels") or {}).get("region") or region_code)
        )
        side_or_level = str(finding.get("side") or finding.get("level") or "").strip()
        if side_or_level.lower() in {"not applicable", "none", ""}:
            side_or_level = ""

        for rule in rules:
            item = catalog_by_id.get(rule.investigation_id)
            if not item:
                continue
            if not rule_matches_finding(rule.condition, finding):
                continue

            # Blood tests / systemic tests don't need a laterality side
            is_systemic = item.modality in {"Blood test", "DEXA"} or region_code in {
                "multiple_joints",
                "other",
            }
            eff_body_part = "" if is_systemic else region_label
            eff_side = "" if is_systemic else side_or_level
            dedup_key = (item.id, eff_body_part.lower(), eff_side.lower())

            if dedup_key not in grouped:
                display_name = item.name
                if item.default_view and item.default_view.lower() not in item.name.lower():
                    display_name = f"{item.name} ({item.default_view})"
                grouped[dedup_key] = {
                    "investigationId": item.id,
                    "name": item.name,
                    "displayName": display_name,
                    "modality": item.modality,
                    "defaultView": item.default_view,
                    "bodyPart": eff_body_part or None,
                    "side": eff_side or None,
                    "priority": rule.priority,
                    "reasons": [rule.reason],
                    "reason": rule.reason,
                    "sortOrder": rule.sort_order,
                }
            else:
                existing = grouped[dedup_key]
                if rule.reason not in existing["reasons"]:
                    existing["reasons"].append(rule.reason)
                    existing["reason"] = " · ".join(existing["reasons"])
                if PRIORITY_RANK.get(rule.priority, 99) < PRIORITY_RANK.get(existing["priority"], 99):
                    existing["priority"] = rule.priority
                if rule.sort_order < existing["sortOrder"]:
                    existing["sortOrder"] = rule.sort_order

    results = list(grouped.values())
    results.sort(
        key=lambda row: (
            PRIORITY_RANK.get(row["priority"], 99),
            row["sortOrder"],
            row["name"],
            row.get("bodyPart") or "",
            row.get("side") or "",
        )
    )
    for row in results:
        row.pop("sortOrder", None)
    return results
