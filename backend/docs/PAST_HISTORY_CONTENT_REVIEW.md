# Patient Past History Content Review (DRAFT — Unreviewed)

> **IMPORTANT CLINICAL DISCLAIMER:** All Past History catalog items and allergy synonym mappings listed below carry `contentStatus: draft`. They are unreviewed starter defaults and are **not** medical advice. They must be reviewed, corrected, and approved by the clinic's orthopaedic doctor before clinical reliance.

## 1. Seeded Sections & Items (`draft`)
| Section | Code | Label | Highlight / Notes |
|---|---|---|---|
| `medical` | `diabetes` | Diabetes | High-importance highlight |
| `medical` | `hypertension` | Hypertension | High-importance highlight |
| `medical` | `thyroid_disorder` | Thyroid disorder | - |
| `medical` | `tuberculosis` | Tuberculosis (TB) | - |
| `medical` | `asthma_copd` | Asthma / COPD | - |
| `medical` | `heart_disease` | Heart disease | High-importance highlight |
| `medical` | `kidney_disease` | Kidney disease | High-importance highlight |
| `medical` | `osteoporosis` | Osteoporosis | - |
| `medical` | `rheumatoid_arthritis` | Rheumatoid arthritis | - |
| `medical` | `gout` | Gout | - |
| `medical` | `other` | Other | - |
| `surgical` | `joint_replacement_knee` | Joint replacement - knee | Orthopaedic implant |
| `surgical` | `joint_replacement_hip` | Joint replacement - hip | Orthopaedic implant |
| `surgical` | `joint_replacement_shoulder` | Joint replacement - shoulder | Orthopaedic implant |
| `surgical` | `fracture_fixation` | Fracture fixation (plate, nail, screws) | Orthopaedic implant |
| `surgical` | `arthroscopy` | Arthroscopy | - |
| `surgical` | `spine_surgery` | Spine surgery | Orthopaedic implant |
| `surgical` | `ligament_reconstruction` | Ligament reconstruction | - |
| `surgical` | `amputation` | Amputation | - |
| `surgical` | `other` | Other | - |
| `injury` | `fracture` | Fracture | - |
| `injury` | `dislocation` | Dislocation | - |
| `injury` | `ligament_injury` | Ligament injury | - |
| `injury` | `soft_tissue_injury` | Soft-tissue injury | - |
| `injury` | `other` | Other | - |
| `drug_group` | `blood_thinners` | Blood thinners (warfarin, aspirin, clopidogrel, rivaroxaban, apixaban) | High-importance highlight |
| `drug_group` | `steroids` | Steroids (oral, injections) | High-importance highlight |
| `drug_group` | `nsaids` | NSAIDs / painkillers | - |
| `drug_group` | `insulin` | Insulin | - |
| `drug_group` | `anti_diabetic_tablets` | Anti-diabetic tablets | - |
| `drug_group` | `anti_hypertensives` | Anti-hypertensives | - |
| `drug_group` | `thyroid_medicines` | Thyroid medicines | - |
| `drug_group` | `calcium_vit_d` | Calcium / Vitamin D | - |
| `drug_group` | `bisphosphonates` | Bisphosphonates / osteoporosis medicines | - |
| `drug_group` | `anti_tb` | Anti-TB | - |
| `drug_group` | `other` | Other | - |
| `allergy` | `type_drug` | Drug | kind=category |
| `allergy` | `type_latex` | Latex | kind=category |
| `allergy` | `type_adhesive` | Adhesive / plaster | kind=category |
| `allergy` | `type_food` | Food | kind=category |
| `allergy` | `type_other` | Other | kind=category |
| `allergy` | `penicillin` | Penicillin | kind=drug_quick |
| `allergy` | `sulfa_drugs` | Sulfa drugs | kind=drug_quick |
| `allergy` | `nsaids_allergy` | NSAIDs | kind=drug_quick |
| `allergy` | `aspirin_allergy` | Aspirin | kind=drug_quick |
| `allergy` | `local_anaesthetic` | Local anaesthetic | kind=drug_quick |
| `allergy` | `other_drug` | Other | kind=drug_quick |
| `family` | `arthritis` | Arthritis | - |
| `family` | `osteoporosis` | Osteoporosis | - |
| `family` | `genetic_bone_disorders` | Genetic bone disorders | - |
| `family` | `gout` | Gout | - |
| `family` | `diabetes` | Diabetes | - |
| `family` | `other` | Other | - |

## 2. Detail Fields per Section
- **Medical history:** `since` (year / duration), `underTreatment` (yes/no), `controlled` (yes/no/unknown), `note`.
- **Surgical history:** `operationLabel` (catalog + free text), `site`, `side`, `year`, `implantPresent`, `implantDetails`, `complications`, `note`.
- **Previous injuries & fractures:** `site` (exam tree region or free text), `side`, `injuryType`, `year`, `treatment` (cast/surgery/physiotherapy/none/other), `healedWell` (yes/no/unknown), `note`.
- **Drug history:** Quick-select groups + current medicines (`name`, `dose`, `since`, `note`).
- **Allergies:** `allergyType` (Drug/Latex/Adhesive/Food/Other), `substance`, `reaction`, `severity` (mild/moderate/severe), `noKnownAllergies` toggle.
- **Family history:** Condition + optional `who` (Father/Mother/Sibling/Other).
- **Personal & social:** `occupation`, `dominantHand`, `smoking` + details, `alcohol`, `physicalActivity` + `sportName`.
- **Menstrual & obstetric (default Female >= 10 yrs, toggleable):** `menstrualStatus`, `ageAtMenopause`, `gravida`, `para`, `abortions`, `currentlyPregnantOrBreastfeeding`, `hormoneTherapy`.

## 3. Drug-Class Allergy Synonym Map (`draft`, informational only)
| Allergy Code | Label | Matched Synonyms / Class Members |
|---|---|---|
| `penicillin` | Penicillin | penicillin, amoxicillin, ampicillin, amoxiclav, augmentin, piperacillin, cloxacillin, flucloxacillin |
| `sulfa_drugs` | Sulfa drugs | sulfa, sulfamethoxazole, cotrimoxazole, bactrim, septran, sulfasalazine, sulfadiazine |
| `nsaids_allergy` | NSAIDs | nsaid, ibuprofen, diclofenac, naproxen, aceclofenac, ketorolac, piroxicam, etoricoxib, indomethacin, mefenamic |
| `aspirin_allergy` | Aspirin | aspirin, ecosprin, acetylsalicylic |
| `local_anaesthetic` | Local anaesthetic | lignocaine, lidocaine, bupivacaine, xylocaine, prilocaine |
