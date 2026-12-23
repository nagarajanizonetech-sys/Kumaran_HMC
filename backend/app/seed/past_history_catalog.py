"""Seed data (DRAFT, unreviewed) for Patient Past History Catalog & Allergy Synonym Map.

CLINICAL DISCLAIMER: All catalog items and allergy synonym mappings in this file
carry content_status='draft'. They are unreviewed starter content and are NOT
medical advice. They must be reviewed by the clinic's orthopaedic doctor before
clinical reliance.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clinic import Counter
from app.models.extras import PastHistoryCatalogItem

PAST_HISTORY_ITEMS: list[dict[str, Any]] = [
    # 1. Medical history
    {"section": "medical", "code": "diabetes", "label": "Diabetes", "config": {"highlight": True}},
    {"section": "medical", "code": "hypertension", "label": "Hypertension", "config": {"highlight": True}},
    {"section": "medical", "code": "thyroid_disorder", "label": "Thyroid disorder", "config": {}},
    {"section": "medical", "code": "tuberculosis", "label": "Tuberculosis (TB)", "config": {}},
    {"section": "medical", "code": "asthma_copd", "label": "Asthma / COPD", "config": {}},
    {"section": "medical", "code": "heart_disease", "label": "Heart disease", "config": {"highlight": True}},
    {"section": "medical", "code": "kidney_disease", "label": "Kidney disease", "config": {"highlight": True}},
    {"section": "medical", "code": "osteoporosis", "label": "Osteoporosis", "config": {}},
    {"section": "medical", "code": "rheumatoid_arthritis", "label": "Rheumatoid arthritis", "config": {}},
    {"section": "medical", "code": "gout", "label": "Gout", "config": {}},
    {"section": "medical", "code": "other", "label": "Other", "config": {}},

    # 2. Surgical history
    {"section": "surgical", "code": "joint_replacement_knee", "label": "Joint replacement - knee", "config": {"orthopaedicImplant": True}},
    {"section": "surgical", "code": "joint_replacement_hip", "label": "Joint replacement - hip", "config": {"orthopaedicImplant": True}},
    {"section": "surgical", "code": "joint_replacement_shoulder", "label": "Joint replacement - shoulder", "config": {"orthopaedicImplant": True}},
    {"section": "surgical", "code": "fracture_fixation", "label": "Fracture fixation (plate, nail, screws)", "config": {"orthopaedicImplant": True}},
    {"section": "surgical", "code": "arthroscopy", "label": "Arthroscopy", "config": {}},
    {"section": "surgical", "code": "spine_surgery", "label": "Spine surgery", "config": {"orthopaedicImplant": True}},
    {"section": "surgical", "code": "ligament_reconstruction", "label": "Ligament reconstruction", "config": {}},
    {"section": "surgical", "code": "amputation", "label": "Amputation", "config": {}},
    {"section": "surgical", "code": "other", "label": "Other", "config": {}},

    # 3. Previous injuries / fractures (types)
    {"section": "injury", "code": "fracture", "label": "Fracture", "config": {}},
    {"section": "injury", "code": "dislocation", "label": "Dislocation", "config": {}},
    {"section": "injury", "code": "ligament_injury", "label": "Ligament injury", "config": {}},
    {"section": "injury", "code": "soft_tissue_injury", "label": "Soft-tissue injury", "config": {}},
    {"section": "injury", "code": "other", "label": "Other", "config": {}},

    # 4. Drug history groups
    {
        "section": "drug_group",
        "code": "blood_thinners",
        "label": "Blood thinners (warfarin, aspirin, clopidogrel, rivaroxaban, apixaban)",
        "config": {"highlight": True},
    },
    {
        "section": "drug_group",
        "code": "steroids",
        "label": "Steroids (oral, injections)",
        "config": {"highlight": True},
    },
    {"section": "drug_group", "code": "nsaids", "label": "NSAIDs / painkillers", "config": {}},
    {"section": "drug_group", "code": "insulin", "label": "Insulin", "config": {}},
    {"section": "drug_group", "code": "anti_diabetic_tablets", "label": "Anti-diabetic tablets", "config": {}},
    {"section": "drug_group", "code": "anti_hypertensives", "label": "Anti-hypertensives", "config": {}},
    {"section": "drug_group", "code": "thyroid_medicines", "label": "Thyroid medicines", "config": {}},
    {"section": "drug_group", "code": "calcium_vit_d", "label": "Calcium / Vitamin D", "config": {}},
    {"section": "drug_group", "code": "bisphosphonates", "label": "Bisphosphonates / osteoporosis medicines", "config": {}},
    {"section": "drug_group", "code": "anti_tb", "label": "Anti-TB", "config": {}},
    {"section": "drug_group", "code": "other", "label": "Other", "config": {}},

    # 5. Allergies (categories + quick drug allergies with synonym maps)
    {"section": "allergy", "code": "type_drug", "label": "Drug", "config": {"kind": "category"}},
    {"section": "allergy", "code": "type_latex", "label": "Latex", "config": {"kind": "category"}},
    {"section": "allergy", "code": "type_adhesive", "label": "Adhesive / plaster", "config": {"kind": "category"}},
    {"section": "allergy", "code": "type_food", "label": "Food", "config": {"kind": "category"}},
    {"section": "allergy", "code": "type_other", "label": "Other", "config": {"kind": "category"}},
    {
        "section": "allergy",
        "code": "penicillin",
        "label": "Penicillin",
        "config": {
            "kind": "drug_quick",
            "synonyms": ["penicillin", "amoxicillin", "ampicillin", "amoxiclav", "augmentin", "piperacillin", "cloxacillin", "flucloxacillin"],
        },
    },
    {
        "section": "allergy",
        "code": "sulfa_drugs",
        "label": "Sulfa drugs",
        "config": {
            "kind": "drug_quick",
            "synonyms": ["sulfa", "sulfamethoxazole", "cotrimoxazole", "bactrim", "septran", "sulfasalazine", "sulfadiazine"],
        },
    },
    {
        "section": "allergy",
        "code": "nsaids_allergy",
        "label": "NSAIDs",
        "config": {
            "kind": "drug_quick",
            "synonyms": ["nsaid", "ibuprofen", "diclofenac", "naproxen", "aceclofenac", "ketorolac", "piroxicam", "etoricoxib", "indomethacin", "mefenamic"],
        },
    },
    {
        "section": "allergy",
        "code": "aspirin_allergy",
        "label": "Aspirin",
        "config": {
            "kind": "drug_quick",
            "synonyms": ["aspirin", "ecosprin", "acetylsalicylic"],
        },
    },
    {
        "section": "allergy",
        "code": "local_anaesthetic",
        "label": "Local anaesthetic",
        "config": {
            "kind": "drug_quick",
            "synonyms": ["lignocaine", "lidocaine", "bupivacaine", "xylocaine", "prilocaine"],
        },
    },
    {"section": "allergy", "code": "other_drug", "label": "Other", "config": {"kind": "drug_quick"}},

    # 6. Family history
    {"section": "family", "code": "arthritis", "label": "Arthritis", "config": {}},
    {"section": "family", "code": "osteoporosis", "label": "Osteoporosis", "config": {}},
    {"section": "family", "code": "genetic_bone_disorders", "label": "Genetic bone disorders", "config": {}},
    {"section": "family", "code": "gout", "label": "Gout", "config": {}},
    {"section": "family", "code": "diabetes", "label": "Diabetes", "config": {}},
    {"section": "family", "code": "other", "label": "Other", "config": {}},
]


async def seed_past_history_catalog(db: AsyncSession) -> dict[str, int]:
    """Idempotently seed draft past history catalog items."""
    added = 0
    seq = 100

    for idx, item in enumerate(PAST_HISTORY_ITEMS):
        seq += 1
        candidate_id = f"PHC-{seq}"
        existing = await db.scalar(
            select(PastHistoryCatalogItem).where(
                PastHistoryCatalogItem.section == item["section"],
                PastHistoryCatalogItem.code == item["code"],
                PastHistoryCatalogItem.deleted_at.is_(None),
            )
        )
        if existing is not None:
            continue
        db.add(
            PastHistoryCatalogItem(
                id=candidate_id,
                section=item["section"],
                code=item["code"],
                label=item["label"],
                sort_order=idx,
                is_active=True,
                config=item.get("config", {}),
                content_status="draft",
            )
        )
        added += 1

    await db.execute(
        insert(Counter)
        .values(name="past_history_catalog", value=seq)
        .on_conflict_do_nothing(index_elements=["name"])
    )
    c_row = await db.scalar(select(Counter).where(Counter.name == "past_history_catalog"))
    if c_row is not None and c_row.value < seq:
        c_row.value = seq

    await db.flush()
    return {"pastHistoryCatalogAdded": added}
