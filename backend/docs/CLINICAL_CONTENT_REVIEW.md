# Orthopaedic Clinical Content Review (DRAFT — Unreviewed)

> **IMPORTANT CLINICAL DISCLAIMER:** All examination tree nodes, complaint chips, and investigation suggestion rules listed below carry `contentStatus: draft`. They are starter defaults and have **not** been clinically reviewed. They must be reviewed, corrected, and approved by the clinic's orthopaedic doctor before clinical reliance. They are not medical advice.

## 1. Complaint Quick-Pick Chips (`draft`)
Pain, Swelling, Injury / fall, Road accident, Sports injury, Stiffness, Numbness, Follow-up / review, Post-operative check

## 2. Problem Types (`draft`)
| Code | Label | Red Flag |
|---|---|---|
| `pain` | Pain | No |
| `swelling` | Swelling | No |
| `deformity` | Deformity | No |
| `stiffness` | Stiffness / restricted movement | No |
| `instability` | Instability / giving way | No |
| `locking` | Locking / clicking | No |
| `numbness` | Numbness / tingling | No |
| `weakness` | Weakness | No |
| `open_wound` | Wound / open injury | Yes (Urgent attention) |
| `fracture_suspected` | Suspected fracture / bone broken | Yes (Urgent attention) |
| `dislocation` | Dislocation | Yes (Urgent attention) |
| `post_operative` | Post-operative | No |
| `other` | Other | No |

## 3. Body Regions & Locations (`draft`)
| Region Code | Label | Side / Level Mode | Lower Limb | Locations |
|---|---|---|---|---|
| `neck` | Neck (Cervical spine) | `level` | No | Back of neck (midline / paraspinal); Side of neck / trapezius; Radiating to shoulder or arm; Front of neck; Whole neck area |
| `shoulder` | Shoulder | `left_right` | No | Front of shoulder (biceps / anterior); Outer / top of shoulder (rotator cuff / AC joint); Back of shoulder / shoulder blade; Collarbone (clavicle); Whole shoulder joint |
| `elbow` | Arm / Elbow | `left_right` | No | Outer side of elbow (tennis elbow area); Inner side of elbow (golfer's elbow area); Back of elbow (olecranon tip); Front of elbow (cubital fossa); Upper arm (humerus / mid-shaft); All around elbow |
| `wrist` | Forearm / Wrist | `left_right` | No | Thumb side of wrist (radial / De Quervain area); Little-finger side of wrist (ulnar / TFCC); Palm side of wrist (carpal tunnel area); Back of wrist (dorsal / ganglion area); Forearm shaft (radius / ulna); Whole wrist / forearm |
| `hand` | Hand / Fingers | `left_right` | No | Thumb; Index or middle finger; Ring or little finger; Palm / flexor tendon (trigger area); Back of hand / knuckles; Whole hand |
| `upper_back` | Upper back (Thoracic spine) | `level` | No | Midline spine; Between shoulder blades (interscapular); Side / rib cage area; Whole upper back |
| `lower_back` | Lower back (Lumbar / Sacral) | `level` | No | Midline lower back; Side of lower back (paraspinal); Sacroiliac (SI) joint / buttock; Radiating down leg (sciatica pattern); Whole lower back |
| `hip` | Hip / Pelvis | `left_right` | Yes | Groin / front of hip (joint pain area); Outer side of hip (trochanteric area); Back of hip / buttock; Pelvic bone / iliac crest; Whole hip area |
| `thigh` | Thigh | `left_right` | Yes | Front of thigh (quadriceps); Back of thigh (hamstring); Inner thigh (adductor); Outer thigh (IT band); Whole thigh |
| `knee` | Knee | `left_right` | Yes | Front of knee; Behind kneecap (patellofemoral area); Inner side of knee (medial joint line / MCL); Outer side of knee (lateral joint line / LCL); Back of knee (popliteal / Baker's cyst area); All around knee |
| `lower_leg` | Leg / Shin | `left_right` | Yes | Front of shin (tibia); Back of leg / calf; Outer side of leg (fibula); Whole lower leg |
| `ankle` | Ankle | `left_right` | Yes | Outer ankle (lateral malleolus / ATFL); Inner ankle (medial malleolus / deltoid); Back of ankle (Achilles tendon); Front of ankle; All around ankle |
| `foot` | Foot / Toes | `left_right` | Yes | Heel / bottom of heel (plantar fascia area); Midfoot / arch; Ball of foot / metatarsals; Big toe (first MTP / gout or bunion area); Lesser toes; Whole foot |
| `whole_spine` | Whole spine | `level` | No | Midline spinal column; Paraspinal muscles; Multiple spine levels |
| `multiple_joints` | Multiple joints / Generalised | `midline` | No | Small joints (hands / feet); Large joints (knees / hips / shoulders); Both spine and limb joints; Generalised body / bone pain |
| `trauma_fracture` | Fracture / Injury (Trauma) | `left_right` | Yes | Upper limb; Lower limb; Spine / pelvis; Multiple injury sites |
| `post_operative` | Post-operative review | `left_right` | Yes | Surgical incision / implant site; Adjacent joint mobility; General post-op check |
| `other` | Other | `midline` | No | Localised area (specify in notes) |

## 4. Investigation Suggestion Rules (`draft`)
| Rule ID | Region | Problem Types | Extra Condition | Priority | Suggested Investigation | Reason |
|---|---|---|---|---|---|---|
| IVR-101 | Neck (Cervical spine) | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Cervical Spine (AP + Lateral) | Suspected cervical spine trauma / fracture |
| IVR-102 | Neck (Cervical spine) | pain, stiffness | - | first_line | X-ray Cervical Spine (AP + Lateral) | Initial neck alignment & disc-space check |
| IVR-103 | Neck (Cervical spine) | numbness, weakness | - | first_line | X-ray Cervical Spine (AP + Lateral) | Baseline cervical spine X-ray for neurological symptoms |
| IVR-104 | Neck (Cervical spine) | numbness, weakness | - | if_needed | MRI Cervical Spine (Plain) | Evaluate cervical nerve root / cord compression |
| IVR-105 | Neck (Cervical spine) | numbness, weakness | - | specialist | NCV / EMG (Nerve Conduction & Electromyography) (Affected limb(s)) | Assess peripheral nerve / radiculopathy if persistent |
| IVR-106 | Shoulder | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Shoulder (AP + Axial) | Suspected shoulder fracture / dislocation |
| IVR-107 | Shoulder | pain, stiffness, weakness, instability | - | first_line | X-ray Shoulder (AP + Axial) | Baseline shoulder bone & joint space assessment |
| IVR-108 | Shoulder | pain, weakness, instability | - | if_needed | Ultrasound (USG) Musculoskeletal (High-resolution soft tissue / tendon) | Dynamic rotator cuff / biceps tendon evaluation |
| IVR-109 | Shoulder | pain, weakness, instability | - | if_needed | MRI Shoulder (Plain) | Detailed rotator cuff / labral assessment if X-ray is normal |
| IVR-110 | Arm / Elbow | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Elbow (AP + Lateral) | Suspected elbow fracture or dislocation |
| IVR-111 | Arm / Elbow | pain, swelling, stiffness, locking | - | first_line | X-ray Elbow (AP + Lateral) | Evaluate elbow joint space, alignment, or loose bodies |
| IVR-112 | Arm / Elbow | pain, swelling | duration >= 21d | if_needed | Ultrasound (USG) Musculoskeletal (High-resolution soft tissue / tendon) | Assess persistent tendon / soft-tissue inflammation |
| IVR-113 | Arm / Elbow | locking, instability, pain | duration >= 28d | if_needed | MRI Elbow (Plain) | Evaluate persistent elbow soft-tissue or ligament injury |
| IVR-114 | Arm / Elbow | numbness, weakness | - | specialist | NCV / EMG (Nerve Conduction & Electromyography) (Affected limb(s)) | Assess ulnar / radial nerve entrapment around elbow |
| IVR-115 | Forearm / Wrist | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Wrist / Forearm (AP + Lateral) | Suspected wrist / forearm fracture or dislocation |
| IVR-116 | Forearm / Wrist | pain, swelling, stiffness | - | first_line | X-ray Wrist / Forearm (AP + Lateral) | Baseline wrist & carpal bone alignment |
| IVR-117 | Forearm / Wrist | pain, swelling, instability | - | if_needed | MRI Wrist (Plain) | Evaluate occult scaphoid / TFCC / ligament injury |
| IVR-118 | Forearm / Wrist | numbness, weakness | - | specialist | NCV / EMG (Nerve Conduction & Electromyography) (Affected limb(s)) | Evaluate carpal tunnel / median or ulnar nerve compression |
| IVR-119 | Hand / Fingers | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Hand / Fingers (AP + Oblique) | Suspected hand / phalangeal fracture or dislocation |
| IVR-120 | Hand / Fingers | pain, swelling, stiffness, locking | - | first_line | X-ray Hand / Fingers (AP + Oblique) | Baseline hand & finger joint X-ray |
| IVR-121 | Hand / Fingers | locking, swelling | - | if_needed | Ultrasound (USG) Musculoskeletal (High-resolution soft tissue / tendon) | Evaluate flexor tendon / trigger finger / ganglion |
| IVR-122 | Upper back (Thoracic spine) | fracture_suspected, deformity, pain, stiffness | - | first_line | X-ray Thoracic Spine (AP + Lateral) | Evaluate thoracic vertebral alignment & bone integrity |
| IVR-123 | Upper back (Thoracic spine) | numbness, weakness | - | first_line | X-ray Thoracic Spine (AP + Lateral) | Baseline thoracic spine X-ray |
| IVR-124 | Lower back (Lumbar / Sacral) | fracture_suspected, deformity, pain, stiffness | - | first_line | X-ray Lumbosacral Spine (AP + Lateral) | Evaluate lumbar alignment, disc spaces, or SI joint |
| IVR-125 | Lower back (Lumbar / Sacral) | numbness, weakness | - | first_line | X-ray Lumbosacral Spine (AP + Lateral) | Baseline lumbosacral spine X-ray for radiating symptoms |
| IVR-126 | Lower back (Lumbar / Sacral) | numbness, weakness, pain | - | if_needed | MRI Lumbosacral Spine (Plain) | Evaluate disc bulge / nerve root compression if symptoms persist |
| IVR-127 | Lower back (Lumbar / Sacral) | numbness, weakness | - | specialist | NCV / EMG (Nerve Conduction & Electromyography) (Affected limb(s)) | Assess lumbar radiculopathy / nerve conduction |
| IVR-128 | Hip / Pelvis | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Pelvis with Both Hips (AP view) | Suspected hip / pelvic fracture or dislocation |
| IVR-129 | Hip / Pelvis | pain, stiffness, swelling | - | first_line | X-ray Pelvis with Both Hips (AP view) | Evaluate hip joint space, femoral head & pelvis |
| IVR-130 | Hip / Pelvis | pain, stiffness | duration >= 14d | if_needed | MRI Hip / Pelvis (Plain) | Rule out early AVN, labral tear, or occult fracture |
| IVR-131 | Thigh | fracture_suspected, deformity, open_wound | - | first_line | X-ray Thigh / Femur (AP + Lateral) | Suspected femur fracture |
| IVR-132 | Thigh | pain, swelling | - | if_needed | Ultrasound (USG) Musculoskeletal (High-resolution soft tissue / tendon) | Evaluate muscle / soft-tissue tear or hematoma |
| IVR-133 | Knee | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Knee (Standing AP + Lateral) | Suspected knee fracture or patellar dislocation |
| IVR-134 | Knee | pain, swelling, stiffness, locking, instability | - | first_line | X-ray Knee (Standing AP + Lateral) | Evaluate knee joint space, alignment & bone changes |
| IVR-135 | Knee | locking, instability, swelling, pain | - | if_needed | MRI Knee (Plain) | Assess meniscus, ACL/PCL ligaments & cartilage |
| IVR-136 | Leg / Shin | fracture_suspected, deformity, open_wound, pain | - | first_line | X-ray Leg (Tibia & Fibula) (AP + Lateral) | Evaluate tibia & fibula for fracture or stress reaction |
| IVR-137 | Ankle | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Ankle (AP + Mortise + Lateral) | Suspected ankle fracture or dislocation |
| IVR-138 | Ankle | pain, swelling, instability, stiffness | - | first_line | X-ray Ankle (AP + Mortise + Lateral) | Rule out malleolar fracture & assess ankle mortise |
| IVR-139 | Ankle | instability, pain, swelling | duration >= 14d | if_needed | MRI Ankle / Foot (Plain) | Assess ligament / Achilles tendon / osteochondral injury |
| IVR-140 | Foot / Toes | fracture_suspected, dislocation, deformity, open_wound | - | first_line | X-ray Foot (AP + Oblique + Lateral) | Suspected foot / metatarsal / toe fracture |
| IVR-141 | Foot / Toes | pain, swelling, stiffness | - | first_line | X-ray Foot (AP + Oblique + Lateral) | Evaluate foot bones, heel spur, or joint arthritis |
| IVR-142 | Foot / Toes | pain, swelling | locations: great_toe | if_needed | Serum Uric Acid (Fasting preferred) | Evaluate gout / hyperuricemia in great toe pain |
| IVR-143 | Whole spine | pain, deformity, stiffness, fracture_suspected | - | first_line | X-ray Whole Spine (Standing AP + Lateral) | Evaluate overall spinal alignment & curvature |
| IVR-144 | Multiple joints / Generalised | pain, swelling, stiffness | - | first_line | CBC & ESR (Complete blood count + ESR) | Screen for inflammatory / infective joint disease |
| IVR-145 | Multiple joints / Generalised | pain, swelling, stiffness | - | first_line | CRP (C-Reactive Protein) (Quantitative) | Assess active systemic inflammation |
| IVR-146 | Multiple joints / Generalised | pain, swelling, stiffness | - | first_line | RA Factor & Anti-CCP (Autoimmune arthritis panel) | Screen for rheumatoid / autoimmune arthritis |
| IVR-147 | Multiple joints / Generalised | pain, swelling | - | first_line | Serum Uric Acid (Fasting preferred) | Screen for crystal arthropathy (gout) |
| IVR-148 | Multiple joints / Generalised | pain, weakness, stiffness | - | first_line | Vitamin D (25-OH) & Serum Calcium (Bone health panel) | Evaluate Vitamin D & calcium metabolic bone status |
| IVR-149 | Multiple joints / Generalised | pain, weakness | - | if_needed | DEXA Bone Density Scan (BMD) (Lumbar spine + Hip) | Assess bone mineral density for osteoporosis |
| IVR-150 | Multiple joints / Generalised | pain, swelling, stiffness | - | if_needed | X-ray Affected Part / Joint (AP + Lateral) | X-ray of the most symptomatic joint(s) |
| IVR-151 | Fracture / Injury (Trauma) | fracture_suspected, dislocation, deformity, open_wound, pain | - | first_line | X-ray Affected Part / Joint (AP + Lateral) | Initial trauma X-ray of injured site(s) |
| IVR-152 | Fracture / Injury (Trauma) | fracture_suspected, dislocation | - | if_needed | CT Scan (Fracture / Complex Joint) (With 3D reconstruction) | Detailed 3D CT for complex / intra-articular fractures |
| IVR-153 | Post-operative review | post_operative, pain, swelling, stiffness | - | first_line | X-ray Affected Part / Joint (AP + Lateral) | Post-operative check X-ray for implant / union status |
