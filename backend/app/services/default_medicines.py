"""Deduplicated default medicines imported from the legacy body-region templates."""


def _infer_form(name: str, route: str) -> str:
    lower = name.lower()
    if lower.startswith("tab.") or "tablet" in lower:
        return "Tablet"
    if lower.startswith("cap.") or "capsule" in lower:
        return "Capsule"
    if lower.startswith("syr.") or "syrup" in lower:
        return "Syrup"
    if lower.startswith("inj.") or "injection" in lower:
        return "Injection"
    if lower.startswith("gel.") or "ointment" in lower or "cream" in lower or route.lower() == "topical":
        return "Ointment/Gel"
    if lower.startswith("drop") or "drops" in lower:
        return "Drops"
    return "Other"


RAW_TEMPLATE_MEDICATIONS: list[tuple[str, str, str, str, str, str, str]] = [
    ("Tab. Aceclofenac + Paracetamol", "100mg / 325mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take after meals (Pain & anti-inflammatory)"),
    ("Tab. Pantoprazole", "40mg", "1 Tab", "Oral", "Once daily (OD)", "5 Days", "Take in morning on empty stomach"),
    ("Tab. Thiocolchicoside", "4mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take after meals (Muscle relaxant)"),
    ("Tab. Calcium Carbonate + Vitamin D3", "500mg / 250IU", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after dinner for bone mineralization"),
    ("Tab. Glucosamine Sulfate + Chondroitin", "750mg / 500mg", "1 Tab", "Oral", "Twice daily (BD)", "60 Days", "Take with water for knee joint cartilage preservation"),
    ("Sachet. Rosehip Extract + Collagen Peptide Type II", "275mg / 40mg", "1 Sachet", "Oral", "Once daily (OD)", "30 Days", "Dissolve in 100ml plain water and drink"),
    ("Tab. Serratiopeptidase", "10mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take before meals for joint effusion/swelling"),
    ("Gel. Diclofenac Diethylamine + Linseed Oil + Menthol", "1.16% w/w", "Thin layer", "Topical", "3 times daily (TDS)", "7 Days", "Apply gently around knee joint; do not massage vigorously"),
    ("Cap. Pregabalin", "75mg", "1 Cap", "Oral", "Once daily at night (HS)", "10 Days", "Take at bedtime for neuropathic / radiating knee pain"),
    ("Tab. Tramadol + Paracetamol", "37.5mg / 325mg", "1 Tab", "Oral", "SOS (As needed)", "3 Days", "Take only in case of severe acute knee pain (Max 2 tabs/day)"),
    ("Tab. Etoricoxib", "90mg", "1 Tab", "Oral", "Once daily (OD)", "5 Days", "Take after breakfast (Anti-inflammatory)"),
    ("Tab. Rabeprazole", "20mg", "1 Tab", "Oral", "Once daily (OD)", "5 Days", "Take 30 mins before breakfast"),
    ("Tab. Tolperisone HCl", "150mg", "1 Tab", "Oral", "Twice daily (BD)", "7 Days", "Take after meals for rotator cuff / trapezius spasm"),
    ("Tab. Calcium + Calcitriol", "500mg / 0.25mcg", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after lunch"),
    ("Tab. Methylcobalamin + Alpha Lipoic Acid", "1500mcg / 100mg", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after breakfast for nerve recovery"),
    ("Tab. Serratiopeptidase + Aceclofenac", "15mg / 100mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take after meals for subacromial bursitis swelling"),
    ("Tab. Paracetamol", "650mg", "1 Tab", "Oral", "SOS (Max 3/day)", "5 Days", "For breakthrough shoulder ache"),
    ("Spray. Diclofenac Diethylamine", "1.16% w/w", "2-3 Sprays", "Topical", "3 times daily (TDS)", "7 Days", "Spray directly over painful shoulder area"),
    ("Tab. Collagen Peptide Type I", "40mg", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take with water for tendon tissue elasticity"),
    ("Sachet. Cholecalciferol (Vitamin D3)", "60,000 IU", "1 Sachet", "Oral", "Once weekly", "8 Weeks", "Mix in 1 glass of warm milk once every Sunday"),
    ("Tab. Aceclofenac + Paracetamol + Chlorzoxazone", "100 / 325 / 250mg", "1 Tab", "Oral", "Twice daily (BD)", "7 Days", "Take after meals (Spinal pain & relaxant)"),
    ("Tab. Pregabalin + Methylcobalamin", "75mg / 750mcg", "1 Tab", "Oral", "Once daily at night (HS)", "14 Days", "Take at bedtime for sciatica / radicular nerve pain"),
    ("Tab. Trypsin + Chymotrypsin", "100,000 AU", "1 Tab", "Oral", "Thrice daily (TDS)", "5 Days", "Take 30 mins before food for nerve root edema"),
    ("Gel. Diclofenac + Capsaicin", "0.025%", "Thin layer", "Topical", "Twice daily (BD)", "10 Days", "Gently apply over lumbosacral spine region"),
    ("Tab. Baclofen", "10mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take after meals for severe back stiffness and spasticity"),
    ("Tab. Etodolac + Paracetamol", "400mg / 325mg", "1 Tab", "Oral", "Twice daily (BD)", "7 Days", "Take after meals (Anti-inflammatory)"),
    ("Tab. Esomeprazole", "40mg", "1 Tab", "Oral", "Once daily (OD)", "7 Days", "Take 30 mins before morning breakfast"),
    ("Tab. Thiocolchicoside", "8mg", "1 Tab", "Oral", "Once daily (OD)", "5 Days", "Take after dinner for pelvic / gluteal muscle spasm"),
    ("Tab. Glucosamine + Chondroitin + MSM", "750 / 500 / 250mg", "1 Tab", "Oral", "Twice daily (BD)", "60 Days", "Take with meals for hip joint cartilage preservation"),
    ("Tab. Calcium Citrate Malate + Vitamin D3", "250mg / 100IU", "2 Tabs", "Oral", "Once daily (OD)", "30 Days", "Take after lunch"),
    ("Tab. Methylcobalamin", "1500mcg", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after breakfast for nerve and bone health"),
    ("Gel. Ketoprofen Gel", "2.5%", "Thin layer", "Topical", "Twice daily (BD)", "10 Days", "Apply over lateral hip and trochanteric area"),
    ("Tab. Alendronate Sodium", "70mg", "1 Tab", "Oral", "Once weekly", "4 Weeks", "Take with full glass of water on empty stomach; stay upright for 30 mins"),
    ("Tab. Aceclofenac + Serratiopeptidase", "100mg / 15mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take after food for tendinitis & swelling"),
    ("Gel. Diclofenac + Methyl Salicylate + Menthol", "1.16% w/w", "Thin layer", "Topical", "3 times daily (TDS)", "10 Days", "Apply over lateral epicondyle; do not press hard"),
    ("Tab. Bromelain + Trypsin + Rutoside", "90 / 48 / 100mg", "1 Tab", "Oral", "Twice daily (BD)", "7 Days", "Take 30 mins before food for enzymatic healing"),
    ("Tab. Calcium + Vitamin D3", "500mg / 250IU", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after dinner for bone health"),
    ("Tab. Vitamin B-Complex with B12", "Forte", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after breakfast for tendon repair"),
    ("Ice pack compression", "Cold pack", "15 mins", "Physical", "3 times daily", "7 Days", "Apply cold compression over lateral elbow 3 times daily"),
    ("Tab. Aceclofenac", "100mg", "1 Tab", "Oral", "Twice daily (BD)", "5 Days", "Take after meals"),
    ("Tab. Alpha Lipoic Acid + Benfotiamine", "100mg / 50mg", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after breakfast for median nerve recovery"),
    ("Gel. Piroxicam Gel", "0.5%", "Thin layer", "Topical", "Twice daily (BD)", "7 Days", "Gently apply over dorsal wrist and radial styloid"),
    ("Tab. Calcium Carbonate", "500mg", "1 Tab", "Oral", "Once daily (OD)", "30 Days", "Take after food"),
    ("Tab. Chymoral Forte", "100,000 AU", "1 Tab", "Oral", "Thrice daily (TDS)", "5 Days", "Take 30 mins before food for soft tissue edema"),
    ("Gel. Diclofenac Diethylamine", "1.16% w/w", "Thin layer", "Topical", "3 times daily (TDS)", "7 Days", "Apply gently around lateral malleolus; do not rub"),
    ("Sachet. Collagen Peptide Type I & II", "10g", "1 Sachet", "Oral", "Once daily (OD)", "30 Days", "Mix in 100ml water for ligament & plantar fascia recovery"),
]


def get_default_medicines() -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    items: list[dict[str, str]] = []
    for name, strength, dosage, route, frequency, duration, instructions in RAW_TEMPLATE_MEDICATIONS:
        key = (name.strip().lower(), strength.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "name": name.strip(),
                "strength": strength.strip(),
                "form": _infer_form(name, route),
                "default_dosage": dosage.strip(),
                "default_route": route.strip(),
                "default_frequency": frequency.strip(),
                "default_duration": duration.strip(),
                "default_instructions": instructions.strip(),
            }
        )
    return items
