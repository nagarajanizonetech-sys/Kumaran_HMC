"""Seed data (DRAFT, unreviewed) for the Orthopaedic Guided Examination Tree & Investigation Rules.

CLINICAL DISCLAIMER: All nodes and rules in this file are unreviewed starter content
marked with content_status='draft'. They must be reviewed and approved by the clinic's
orthopaedic doctor before clinical reliance. They are not medical advice.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clinic import Counter
from app.models.extras import ExamCatalogNode, InvestigationCatalogItem, InvestigationRule

COMPLAINT_CHIPS: list[dict[str, Any]] = [
    {"code": "pain", "label": "Pain"},
    {"code": "swelling", "label": "Swelling"},
    {"code": "injury_fall", "label": "Injury / fall"},
    {"code": "road_accident", "label": "Road accident"},
    {"code": "sports_injury", "label": "Sports injury"},
    {"code": "stiffness", "label": "Stiffness"},
    {"code": "numbness", "label": "Numbness"},
    {"code": "follow_up_review", "label": "Follow-up / review"},
    {"code": "post_op_check", "label": "Post-operative check"},
]

# Problem types shared across regions
PROBLEM_TYPES: list[dict[str, Any]] = [
    {"code": "pain", "label": "Pain", "red_flag": False},
    {"code": "swelling", "label": "Swelling", "red_flag": False},
    {"code": "deformity", "label": "Deformity", "red_flag": False},
    {"code": "stiffness", "label": "Stiffness / restricted movement", "red_flag": False},
    {"code": "instability", "label": "Instability / giving way", "red_flag": False},
    {"code": "locking", "label": "Locking / clicking", "red_flag": False},
    {"code": "numbness", "label": "Numbness / tingling", "red_flag": False},
    {"code": "weakness", "label": "Weakness", "red_flag": False},
    {"code": "open_wound", "label": "Wound / open injury", "red_flag": True},
    {"code": "fracture_suspected", "label": "Suspected fracture / bone broken", "red_flag": True},
    {"code": "dislocation", "label": "Dislocation", "red_flag": True},
    {"code": "post_operative", "label": "Post-operative", "red_flag": False},
    {"code": "other", "label": "Other", "red_flag": False},
]

# Regions + region-specific locations + sideMode + aliases
REGIONS: list[dict[str, Any]] = [
    {
        "code": "neck",
        "label": "Neck (Cervical spine)",
        "sideMode": "level",
        "levels": [
            {"code": "cervical", "label": "Cervical (Upper / Mid / Lower neck)"},
        ],
        "isLowerLimb": False,
        "aliases": ["cervical", "neck pain", "spondylosis", "stiff neck", "radiculopathy"],
        "locations": [
            {"code": "back_of_neck", "label": "Back of neck (midline / paraspinal)"},
            {"code": "side_of_neck", "label": "Side of neck / trapezius"},
            {"code": "radiating_arm", "label": "Radiating to shoulder or arm"},
            {"code": "front_of_neck", "label": "Front of neck"},
            {"code": "whole_area", "label": "Whole neck area"},
        ],
    },
    {
        "code": "shoulder",
        "label": "Shoulder",
        "sideMode": "left_right",
        "isLowerLimb": False,
        "aliases": ["rotator cuff", "frozen shoulder", "clavicle", "ac joint", "impingement"],
        "locations": [
            {"code": "front", "label": "Front of shoulder (biceps / anterior)"},
            {"code": "outer_top", "label": "Outer / top of shoulder (rotator cuff / AC joint)"},
            {"code": "back", "label": "Back of shoulder / shoulder blade"},
            {"code": "collarbone", "label": "Collarbone (clavicle)"},
            {"code": "whole_area", "label": "Whole shoulder joint"},
        ],
    },
    {
        "code": "elbow",
        "label": "Arm / Elbow",
        "sideMode": "left_right",
        "isLowerLimb": False,
        "aliases": ["tennis elbow", "golfer elbow", "olecranon", "humerus", "biceps", "triceps"],
        "locations": [
            {"code": "outer", "label": "Outer side of elbow (tennis elbow area)"},
            {"code": "inner", "label": "Inner side of elbow (golfer's elbow area)"},
            {"code": "back", "label": "Back of elbow (olecranon tip)"},
            {"code": "front", "label": "Front of elbow (cubital fossa)"},
            {"code": "upper_arm", "label": "Upper arm (humerus / mid-shaft)"},
            {"code": "whole_area", "label": "All around elbow"},
        ],
    },
    {
        "code": "wrist",
        "label": "Forearm / Wrist",
        "sideMode": "left_right",
        "isLowerLimb": False,
        "aliases": ["carpal tunnel", "de quervain", "colles", "radius", "ulna", "tfcc", "ganglion"],
        "locations": [
            {"code": "thumb_side", "label": "Thumb side of wrist (radial / De Quervain area)"},
            {"code": "little_finger_side", "label": "Little-finger side of wrist (ulnar / TFCC)"},
            {"code": "palm_side", "label": "Palm side of wrist (carpal tunnel area)"},
            {"code": "back_of_wrist", "label": "Back of wrist (dorsal / ganglion area)"},
            {"code": "forearm", "label": "Forearm shaft (radius / ulna)"},
            {"code": "whole_area", "label": "Whole wrist / forearm"},
        ],
    },
    {
        "code": "hand",
        "label": "Hand / Fingers",
        "sideMode": "left_right",
        "isLowerLimb": False,
        "aliases": ["trigger finger", "metacarpal", "thumb", "knuckle", "mallet finger"],
        "locations": [
            {"code": "thumb", "label": "Thumb"},
            {"code": "index_middle", "label": "Index or middle finger"},
            {"code": "ring_little", "label": "Ring or little finger"},
            {"code": "palm", "label": "Palm / flexor tendon (trigger area)"},
            {"code": "back_of_hand", "label": "Back of hand / knuckles"},
            {"code": "whole_area", "label": "Whole hand"},
        ],
    },
    {
        "code": "upper_back",
        "label": "Upper back (Thoracic spine)",
        "sideMode": "level",
        "levels": [
            {"code": "thoracic", "label": "Thoracic (Upper / Mid back)"},
        ],
        "isLowerLimb": False,
        "aliases": ["thoracic", "scapula", "mid back", "kyphosis", "rib"],
        "locations": [
            {"code": "midline", "label": "Midline spine"},
            {"code": "between_shoulder_blades", "label": "Between shoulder blades (interscapular)"},
            {"code": "rib_flank", "label": "Side / rib cage area"},
            {"code": "whole_area", "label": "Whole upper back"},
        ],
    },
    {
        "code": "lower_back",
        "label": "Lower back (Lumbar / Sacral)",
        "sideMode": "level",
        "levels": [
            {"code": "lumbar", "label": "Lumbar (Lower back)"},
            {"code": "sacral_si", "label": "Sacral / SI joint"},
        ],
        "isLowerLimb": False,
        "aliases": ["lumbar", "sciatica", "slip disc", "lba", "si joint", "sacroiliac", "tailbone"],
        "locations": [
            {"code": "midline", "label": "Midline lower back"},
            {"code": "paraspinal", "label": "Side of lower back (paraspinal)"},
            {"code": "si_buttock", "label": "Sacroiliac (SI) joint / buttock"},
            {"code": "radiating_leg", "label": "Radiating down leg (sciatica pattern)"},
            {"code": "whole_area", "label": "Whole lower back"},
        ],
    },
    {
        "code": "hip",
        "label": "Hip / Pelvis",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["groin", "avn", "femur neck", "trochanter", "bursitis", "pelvis"],
        "locations": [
            {"code": "groin", "label": "Groin / front of hip (joint pain area)"},
            {"code": "outer_hip", "label": "Outer side of hip (trochanteric area)"},
            {"code": "buttock", "label": "Back of hip / buttock"},
            {"code": "pelvic_rim", "label": "Pelvic bone / iliac crest"},
            {"code": "whole_area", "label": "Whole hip area"},
        ],
    },
    {
        "code": "thigh",
        "label": "Thigh",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["femur", "quadriceps", "hamstring", "it band"],
        "locations": [
            {"code": "front", "label": "Front of thigh (quadriceps)"},
            {"code": "back", "label": "Back of thigh (hamstring)"},
            {"code": "inner", "label": "Inner thigh (adductor)"},
            {"code": "outer", "label": "Outer thigh (IT band)"},
            {"code": "whole_area", "label": "Whole thigh"},
        ],
    },
    {
        "code": "knee",
        "label": "Knee",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["acl", "mcl", "lcl", "meniscus", "patella", "kneecap", "oa knee", "arthritis"],
        "locations": [
            {"code": "front", "label": "Front of knee"},
            {"code": "behind_kneecap", "label": "Behind kneecap (patellofemoral area)"},
            {"code": "inner", "label": "Inner side of knee (medial joint line / MCL)"},
            {"code": "outer", "label": "Outer side of knee (lateral joint line / LCL)"},
            {"code": "back", "label": "Back of knee (popliteal / Baker's cyst area)"},
            {"code": "whole_area", "label": "All around knee"},
        ],
    },
    {
        "code": "lower_leg",
        "label": "Leg / Shin",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["shin", "tibia", "fibula", "calf", "shin splints"],
        "locations": [
            {"code": "front_shin", "label": "Front of shin (tibia)"},
            {"code": "calf", "label": "Back of leg / calf"},
            {"code": "outer_leg", "label": "Outer side of leg (fibula)"},
            {"code": "whole_area", "label": "Whole lower leg"},
        ],
    },
    {
        "code": "ankle",
        "label": "Ankle",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["sprain", "malleolus", "achilles", "deltoid ligament"],
        "locations": [
            {"code": "outer", "label": "Outer ankle (lateral malleolus / ATFL)"},
            {"code": "inner", "label": "Inner ankle (medial malleolus / deltoid)"},
            {"code": "back_achilles", "label": "Back of ankle (Achilles tendon)"},
            {"code": "front", "label": "Front of ankle"},
            {"code": "whole_area", "label": "All around ankle"},
        ],
    },
    {
        "code": "foot",
        "label": "Foot / Toes",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["plantar fasciitis", "heel spur", "metatarsal", "bunion", "great toe", "gout"],
        "locations": [
            {"code": "heel", "label": "Heel / bottom of heel (plantar fascia area)"},
            {"code": "arch", "label": "Midfoot / arch"},
            {"code": "forefoot", "label": "Ball of foot / metatarsals"},
            {"code": "great_toe", "label": "Big toe (first MTP / gout or bunion area)"},
            {"code": "other_toes", "label": "Lesser toes"},
            {"code": "whole_area", "label": "Whole foot"},
        ],
    },
    {
        "code": "whole_spine",
        "label": "Whole spine",
        "sideMode": "level",
        "levels": [
            {"code": "cervical", "label": "Cervical"},
            {"code": "thoracic", "label": "Thoracic"},
            {"code": "lumbar", "label": "Lumbar"},
            {"code": "sacral_si", "label": "Sacral / SI joint"},
        ],
        "isLowerLimb": False,
        "aliases": ["scoliosis", "ankylosing", "kyphosis", "spine"],
        "locations": [
            {"code": "midline", "label": "Midline spinal column"},
            {"code": "paraspinal", "label": "Paraspinal muscles"},
            {"code": "whole_area", "label": "Multiple spine levels"},
        ],
    },
    {
        "code": "multiple_joints",
        "label": "Multiple joints / Generalised",
        "sideMode": "midline",
        "isLowerLimb": False,
        "aliases": ["arthritis", "rheumatoid", "polyarthritis", "osteoporosis", "gout", "vitamin d", "fibromyalgia"],
        "locations": [
            {"code": "small_joints", "label": "Small joints (hands / feet)"},
            {"code": "large_joints", "label": "Large joints (knees / hips / shoulders)"},
            {"code": "axial_and_peripheral", "label": "Both spine and limb joints"},
            {"code": "whole_area", "label": "Generalised body / bone pain"},
        ],
    },
    {
        "code": "trauma_fracture",
        "label": "Fracture / Injury (Trauma)",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["rta", "accident", "fall", "polytrauma", "open fracture", "splint", "cast"],
        "locations": [
            {"code": "upper_limb", "label": "Upper limb"},
            {"code": "lower_limb", "label": "Lower limb"},
            {"code": "spine_pelvis", "label": "Spine / pelvis"},
            {"code": "whole_area", "label": "Multiple injury sites"},
        ],
    },
    {
        "code": "post_operative",
        "label": "Post-operative review",
        "sideMode": "left_right",
        "isLowerLimb": True,
        "aliases": ["suture", "implant", "tkr", "thr", "orif", "plaster", "follow up"],
        "locations": [
            {"code": "surgical_site", "label": "Surgical incision / implant site"},
            {"code": "adjacent_joint", "label": "Adjacent joint mobility"},
            {"code": "whole_area", "label": "General post-op check"},
        ],
    },
    {
        "code": "other",
        "label": "Other",
        "sideMode": "midline",
        "isLowerLimb": False,
        "aliases": ["soft tissue", "lump", "swelling", "general"],
        "locations": [
            {"code": "whole_area", "label": "Localised area (specify in notes)"},
        ],
    },
]

# Investigation catalog items (deterministic IDs IVX-101 .. IVX-130)
INVESTIGATIONS: list[dict[str, Any]] = [
    {"id": "IVX-101", "name": "X-ray Cervical Spine", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "neck"},
    {"id": "IVX-102", "name": "X-ray Shoulder", "modality": "X-ray", "default_view": "AP + Axial", "body_part_code": "shoulder"},
    {"id": "IVX-103", "name": "X-ray Elbow", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "elbow"},
    {"id": "IVX-104", "name": "X-ray Wrist / Forearm", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "wrist"},
    {"id": "IVX-105", "name": "X-ray Hand / Fingers", "modality": "X-ray", "default_view": "AP + Oblique", "body_part_code": "hand"},
    {"id": "IVX-106", "name": "X-ray Thoracic Spine", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "upper_back"},
    {"id": "IVX-107", "name": "X-ray Lumbosacral Spine", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "lower_back"},
    {"id": "IVX-108", "name": "X-ray Pelvis with Both Hips", "modality": "X-ray", "default_view": "AP view", "body_part_code": "hip"},
    {"id": "IVX-109", "name": "X-ray Thigh / Femur", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "thigh"},
    {"id": "IVX-110", "name": "X-ray Knee", "modality": "X-ray", "default_view": "Standing AP + Lateral", "body_part_code": "knee"},
    {"id": "IVX-111", "name": "X-ray Leg (Tibia & Fibula)", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": "lower_leg"},
    {"id": "IVX-112", "name": "X-ray Ankle", "modality": "X-ray", "default_view": "AP + Mortise + Lateral", "body_part_code": "ankle"},
    {"id": "IVX-113", "name": "X-ray Foot", "modality": "X-ray", "default_view": "AP + Oblique + Lateral", "body_part_code": "foot"},
    {"id": "IVX-114", "name": "X-ray Whole Spine", "modality": "X-ray", "default_view": "Standing AP + Lateral", "body_part_code": "whole_spine"},
    {"id": "IVX-115", "name": "X-ray Affected Part / Joint", "modality": "X-ray", "default_view": "AP + Lateral", "body_part_code": None},
    {"id": "IVX-116", "name": "MRI Cervical Spine", "modality": "MRI", "default_view": "Plain", "body_part_code": "neck"},
    {"id": "IVX-117", "name": "MRI Shoulder", "modality": "MRI", "default_view": "Plain", "body_part_code": "shoulder"},
    {"id": "IVX-118", "name": "MRI Elbow", "modality": "MRI", "default_view": "Plain", "body_part_code": "elbow"},
    {"id": "IVX-119", "name": "MRI Wrist", "modality": "MRI", "default_view": "Plain", "body_part_code": "wrist"},
    {"id": "IVX-120", "name": "MRI Lumbosacral Spine", "modality": "MRI", "default_view": "Plain", "body_part_code": "lower_back"},
    {"id": "IVX-121", "name": "MRI Hip / Pelvis", "modality": "MRI", "default_view": "Plain", "body_part_code": "hip"},
    {"id": "IVX-122", "name": "MRI Knee", "modality": "MRI", "default_view": "Plain", "body_part_code": "knee"},
    {"id": "IVX-123", "name": "MRI Ankle / Foot", "modality": "MRI", "default_view": "Plain", "body_part_code": "ankle"},
    {"id": "IVX-124", "name": "CT Scan (Fracture / Complex Joint)", "modality": "CT", "default_view": "With 3D reconstruction", "body_part_code": None},
    {"id": "IVX-125", "name": "Ultrasound (USG) Musculoskeletal", "modality": "Ultrasound", "default_view": "High-resolution soft tissue / tendon", "body_part_code": None},
    {"id": "IVX-126", "name": "DEXA Bone Density Scan (BMD)", "modality": "DEXA", "default_view": "Lumbar spine + Hip", "body_part_code": "multiple_joints"},
    {"id": "IVX-127", "name": "NCV / EMG (Nerve Conduction & Electromyography)", "modality": "NCV/EMG", "default_view": "Affected limb(s)", "body_part_code": None},
    {"id": "IVX-128", "name": "CBC & ESR", "modality": "Blood test", "default_view": "Complete blood count + ESR", "body_part_code": None},
    {"id": "IVX-129", "name": "CRP (C-Reactive Protein)", "modality": "Blood test", "default_view": "Quantitative", "body_part_code": None},
    {"id": "IVX-130", "name": "Serum Uric Acid", "modality": "Blood test", "default_view": "Fasting preferred", "body_part_code": None},
    {"id": "IVX-131", "name": "RA Factor & Anti-CCP", "modality": "Blood test", "default_view": "Autoimmune arthritis panel", "body_part_code": None},
    {"id": "IVX-132", "name": "Vitamin D (25-OH) & Serum Calcium", "modality": "Blood test", "default_view": "Bone health panel", "body_part_code": None},
]

# Rule definitions (IVR-101 ..)
RULES: list[dict[str, Any]] = [
    # Trauma / Fracture / Dislocation -> first-line X-ray per region
    {"region": "neck", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-101", "priority": "first_line", "reason": "Suspected cervical spine trauma / fracture"},
    {"region": "neck", "problemTypes": ["pain", "stiffness"], "inv": "IVX-101", "priority": "first_line", "reason": "Initial neck alignment & disc-space check"},
    {"region": "neck", "problemTypes": ["numbness", "weakness"], "inv": "IVX-101", "priority": "first_line", "reason": "Baseline cervical spine X-ray for neurological symptoms"},
    {"region": "neck", "problemTypes": ["numbness", "weakness"], "inv": "IVX-116", "priority": "if_needed", "reason": "Evaluate cervical nerve root / cord compression"},
    {"region": "neck", "problemTypes": ["numbness", "weakness"], "inv": "IVX-127", "priority": "specialist", "reason": "Assess peripheral nerve / radiculopathy if persistent"},

    {"region": "shoulder", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-102", "priority": "first_line", "reason": "Suspected shoulder fracture / dislocation"},
    {"region": "shoulder", "problemTypes": ["pain", "stiffness", "weakness", "instability"], "inv": "IVX-102", "priority": "first_line", "reason": "Baseline shoulder bone & joint space assessment"},
    {"region": "shoulder", "problemTypes": ["pain", "weakness", "instability"], "inv": "IVX-125", "priority": "if_needed", "reason": "Dynamic rotator cuff / biceps tendon evaluation"},
    {"region": "shoulder", "problemTypes": ["pain", "weakness", "instability"], "inv": "IVX-117", "priority": "if_needed", "reason": "Detailed rotator cuff / labral assessment if X-ray is normal"},

    {"region": "elbow", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-103", "priority": "first_line", "reason": "Suspected elbow fracture or dislocation"},
    {"region": "elbow", "problemTypes": ["pain", "swelling", "stiffness", "locking"], "inv": "IVX-103", "priority": "first_line", "reason": "Evaluate elbow joint space, alignment, or loose bodies"},
    {"region": "elbow", "problemTypes": ["pain", "swelling"], "minDurationDays": 21, "inv": "IVX-125", "priority": "if_needed", "reason": "Assess persistent tendon / soft-tissue inflammation"},
    {"region": "elbow", "problemTypes": ["locking", "instability", "pain"], "minDurationDays": 28, "inv": "IVX-118", "priority": "if_needed", "reason": "Evaluate persistent elbow soft-tissue or ligament injury"},
    {"region": "elbow", "problemTypes": ["numbness", "weakness"], "inv": "IVX-127", "priority": "specialist", "reason": "Assess ulnar / radial nerve entrapment around elbow"},

    {"region": "wrist", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-104", "priority": "first_line", "reason": "Suspected wrist / forearm fracture or dislocation"},
    {"region": "wrist", "problemTypes": ["pain", "swelling", "stiffness"], "inv": "IVX-104", "priority": "first_line", "reason": "Baseline wrist & carpal bone alignment"},
    {"region": "wrist", "problemTypes": ["pain", "swelling", "instability"], "inv": "IVX-119", "priority": "if_needed", "reason": "Evaluate occult scaphoid / TFCC / ligament injury"},
    {"region": "wrist", "problemTypes": ["numbness", "weakness"], "inv": "IVX-127", "priority": "specialist", "reason": "Evaluate carpal tunnel / median or ulnar nerve compression"},

    {"region": "hand", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-105", "priority": "first_line", "reason": "Suspected hand / phalangeal fracture or dislocation"},
    {"region": "hand", "problemTypes": ["pain", "swelling", "stiffness", "locking"], "inv": "IVX-105", "priority": "first_line", "reason": "Baseline hand & finger joint X-ray"},
    {"region": "hand", "problemTypes": ["locking", "swelling"], "inv": "IVX-125", "priority": "if_needed", "reason": "Evaluate flexor tendon / trigger finger / ganglion"},

    {"region": "upper_back", "problemTypes": ["fracture_suspected", "deformity", "pain", "stiffness"], "inv": "IVX-106", "priority": "first_line", "reason": "Evaluate thoracic vertebral alignment & bone integrity"},
    {"region": "upper_back", "problemTypes": ["numbness", "weakness"], "inv": "IVX-106", "priority": "first_line", "reason": "Baseline thoracic spine X-ray"},

    {"region": "lower_back", "problemTypes": ["fracture_suspected", "deformity", "pain", "stiffness"], "inv": "IVX-107", "priority": "first_line", "reason": "Evaluate lumbar alignment, disc spaces, or SI joint"},
    {"region": "lower_back", "problemTypes": ["numbness", "weakness"], "inv": "IVX-107", "priority": "first_line", "reason": "Baseline lumbosacral spine X-ray for radiating symptoms"},
    {"region": "lower_back", "problemTypes": ["numbness", "weakness", "pain"], "inv": "IVX-120", "priority": "if_needed", "reason": "Evaluate disc bulge / nerve root compression if symptoms persist"},
    {"region": "lower_back", "problemTypes": ["numbness", "weakness"], "inv": "IVX-127", "priority": "specialist", "reason": "Assess lumbar radiculopathy / nerve conduction"},

    {"region": "hip", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-108", "priority": "first_line", "reason": "Suspected hip / pelvic fracture or dislocation"},
    {"region": "hip", "problemTypes": ["pain", "stiffness", "swelling"], "inv": "IVX-108", "priority": "first_line", "reason": "Evaluate hip joint space, femoral head & pelvis"},
    {"region": "hip", "problemTypes": ["pain", "stiffness"], "minDurationDays": 14, "inv": "IVX-121", "priority": "if_needed", "reason": "Rule out early AVN, labral tear, or occult fracture"},

    {"region": "thigh", "problemTypes": ["fracture_suspected", "deformity", "open_wound"], "inv": "IVX-109", "priority": "first_line", "reason": "Suspected femur fracture"},
    {"region": "thigh", "problemTypes": ["pain", "swelling"], "inv": "IVX-125", "priority": "if_needed", "reason": "Evaluate muscle / soft-tissue tear or hematoma"},

    {"region": "knee", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-110", "priority": "first_line", "reason": "Suspected knee fracture or patellar dislocation"},
    {"region": "knee", "problemTypes": ["pain", "swelling", "stiffness", "locking", "instability"], "inv": "IVX-110", "priority": "first_line", "reason": "Evaluate knee joint space, alignment & bone changes"},
    {"region": "knee", "problemTypes": ["locking", "instability", "swelling", "pain"], "inv": "IVX-122", "priority": "if_needed", "reason": "Assess meniscus, ACL/PCL ligaments & cartilage"},

    {"region": "lower_leg", "problemTypes": ["fracture_suspected", "deformity", "open_wound", "pain"], "inv": "IVX-111", "priority": "first_line", "reason": "Evaluate tibia & fibula for fracture or stress reaction"},

    {"region": "ankle", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-112", "priority": "first_line", "reason": "Suspected ankle fracture or dislocation"},
    {"region": "ankle", "problemTypes": ["pain", "swelling", "instability", "stiffness"], "inv": "IVX-112", "priority": "first_line", "reason": "Rule out malleolar fracture & assess ankle mortise"},
    {"region": "ankle", "problemTypes": ["instability", "pain", "swelling"], "minDurationDays": 14, "inv": "IVX-123", "priority": "if_needed", "reason": "Assess ligament / Achilles tendon / osteochondral injury"},

    {"region": "foot", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound"], "inv": "IVX-113", "priority": "first_line", "reason": "Suspected foot / metatarsal / toe fracture"},
    {"region": "foot", "problemTypes": ["pain", "swelling", "stiffness"], "inv": "IVX-113", "priority": "first_line", "reason": "Evaluate foot bones, heel spur, or joint arthritis"},
    {"region": "foot", "locations": ["great_toe"], "problemTypes": ["pain", "swelling"], "inv": "IVX-130", "priority": "if_needed", "reason": "Evaluate gout / hyperuricemia in great toe pain"},

    {"region": "whole_spine", "problemTypes": ["pain", "deformity", "stiffness", "fracture_suspected"], "inv": "IVX-114", "priority": "first_line", "reason": "Evaluate overall spinal alignment & curvature"},

    # Generalised / multiple joints -> blood tests + DEXA + X-ray
    {"region": "multiple_joints", "problemTypes": ["pain", "swelling", "stiffness"], "inv": "IVX-128", "priority": "first_line", "reason": "Screen for inflammatory / infective joint disease"},
    {"region": "multiple_joints", "problemTypes": ["pain", "swelling", "stiffness"], "inv": "IVX-129", "priority": "first_line", "reason": "Assess active systemic inflammation"},
    {"region": "multiple_joints", "problemTypes": ["pain", "swelling", "stiffness"], "inv": "IVX-131", "priority": "first_line", "reason": "Screen for rheumatoid / autoimmune arthritis"},
    {"region": "multiple_joints", "problemTypes": ["pain", "swelling"], "inv": "IVX-130", "priority": "first_line", "reason": "Screen for crystal arthropathy (gout)"},
    {"region": "multiple_joints", "problemTypes": ["pain", "weakness", "stiffness"], "inv": "IVX-132", "priority": "first_line", "reason": "Evaluate Vitamin D & calcium metabolic bone status"},
    {"region": "multiple_joints", "problemTypes": ["pain", "weakness"], "inv": "IVX-126", "priority": "if_needed", "reason": "Assess bone mineral density for osteoporosis"},
    {"region": "multiple_joints", "problemTypes": ["pain", "swelling", "stiffness"], "inv": "IVX-115", "priority": "if_needed", "reason": "X-ray of the most symptomatic joint(s)"},

    # Trauma / Post-op general
    {"region": "trauma_fracture", "problemTypes": ["fracture_suspected", "dislocation", "deformity", "open_wound", "pain"], "inv": "IVX-115", "priority": "first_line", "reason": "Initial trauma X-ray of injured site(s)"},
    {"region": "trauma_fracture", "problemTypes": ["fracture_suspected", "dislocation"], "inv": "IVX-124", "priority": "if_needed", "reason": "Detailed 3D CT for complex / intra-articular fractures"},
    {"region": "post_operative", "problemTypes": ["post_operative", "pain", "swelling", "stiffness"], "inv": "IVX-115", "priority": "first_line", "reason": "Post-operative check X-ray for implant / union status"},
]


async def seed_ortho_exam_catalog(db: AsyncSession) -> dict[str, int]:
    """Idempotently seed draft complaint chips, exam tree nodes, investigation catalog, and rules."""
    added_nodes = 0
    added_investigations = 0
    added_rules = 0

    node_seq = 100

    async def ensure_node(
        *,
        kind: str,
        code: str,
        label: str,
        sort_order: int,
        parent_id: str | None = None,
        applies_to: dict[str, Any] | None = None,
        red_flag: bool = False,
    ) -> str:
        nonlocal node_seq, added_nodes
        node_seq += 1
        candidate_id = f"EXN-{node_seq}"

        existing = await db.scalar(
            select(ExamCatalogNode).where(
                ExamCatalogNode.kind == kind,
                ExamCatalogNode.code == code,
                ExamCatalogNode.parent_id == parent_id if parent_id else ExamCatalogNode.parent_id.is_(None),
                ExamCatalogNode.deleted_at.is_(None),
            )
        )
        if existing is not None:
            return existing.id

        db.add(
            ExamCatalogNode(
                id=candidate_id,
                parent_id=parent_id,
                kind=kind,
                code=code,
                label=label,
                sort_order=sort_order,
                is_active=True,
                applies_to=applies_to or {},
                red_flag=red_flag,
                content_status="draft",
            )
        )
        added_nodes += 1
        return candidate_id

    # 1. Complaint chips
    for idx, chip in enumerate(COMPLAINT_CHIPS):
        await ensure_node(kind="complaint_chip", code=chip["code"], label=chip["label"], sort_order=idx)

    # 2. Problem types
    for idx, pt in enumerate(PROBLEM_TYPES):
        await ensure_node(
            kind="problem_type",
            code=pt["code"],
            label=pt["label"],
            sort_order=idx,
            red_flag=bool(pt.get("red_flag", False)),
        )

    # 3. Regions + child locations
    for r_idx, reg in enumerate(REGIONS):
        applies_to = {
            "sideMode": reg["sideMode"],
            "levels": reg.get("levels", []),
            "isLowerLimb": bool(reg.get("isLowerLimb", False)),
            "aliases": reg.get("aliases", []),
        }
        region_id = await ensure_node(
            kind="region",
            code=reg["code"],
            label=reg["label"],
            sort_order=r_idx,
            applies_to=applies_to,
        )
        await db.flush()
        for l_idx, loc in enumerate(reg.get("locations", [])):
            await ensure_node(
                kind="location",
                code=loc["code"],
                label=loc["label"],
                sort_order=l_idx,
                parent_id=region_id,
            )

    # 4. Investigation catalog items
    max_ivx = 100
    for inv in INVESTIGATIONS:
        num = int(inv["id"].split("-")[1])
        max_ivx = max(max_ivx, num)
        existing_inv = await db.scalar(
            select(InvestigationCatalogItem).where(InvestigationCatalogItem.id == inv["id"])
        )
        if existing_inv is None:
            db.add(
                InvestigationCatalogItem(
                    id=inv["id"],
                    name=inv["name"],
                    modality=inv["modality"],
                    default_view=inv["default_view"],
                    body_part_code=inv["body_part_code"],
                    is_active=True,
                )
            )
            added_investigations += 1
    await db.flush()

    # 5. Investigation rules
    max_ivr = 100
    for idx, rule in enumerate(RULES):
        rule_num = 101 + idx
        max_ivr = max(max_ivr, rule_num)
        rule_id = f"IVR-{rule_num}"
        existing_rule = await db.scalar(select(InvestigationRule).where(InvestigationRule.id == rule_id))
        if existing_rule is None:
            condition: dict[str, Any] = {"region": rule["region"]}
            if "locations" in rule:
                condition["locations"] = rule["locations"]
            if "problemTypes" in rule:
                condition["problemTypes"] = rule["problemTypes"]
            if "minDurationDays" in rule:
                condition["minDurationDays"] = rule["minDurationDays"]
            db.add(
                InvestigationRule(
                    id=rule_id,
                    condition=condition,
                    investigation_id=rule["inv"],
                    priority=rule["priority"],
                    reason=rule["reason"],
                    sort_order=idx,
                    is_active=True,
                    content_status="draft",
                )
            )
            added_rules += 1

    # Sync counters so admin-created records never collide with seed IDs
    for cname, min_val in (
        ("exam_node", node_seq),
        ("investigation_catalog", max_ivx),
        ("investigation_rule", max_ivr),
    ):
        await db.execute(
            insert(Counter)
            .values(name=cname, value=min_val)
            .on_conflict_do_nothing(index_elements=["name"])
        )
        c_row = await db.scalar(select(Counter).where(Counter.name == cname))
        if c_row is not None and c_row.value < min_val:
            c_row.value = min_val

    await db.flush()
    return {
        "nodesAdded": added_nodes,
        "investigationsAdded": added_investigations,
        "rulesAdded": added_rules,
    }
