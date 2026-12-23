/**
 * Helper to match a patient against a search term across name, ID, phone number, email, and area.
 * Normalizes digits so searches like "9876541021" will match "+91 98765 41021",
 * and matches area case-insensitively and accent-tolerantly.
 */
function normalizeText(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

export function matchesPatient(
  patient: { fullName: string; id: string; phone: string; email?: string | null; area?: string | null },
  search: string,
): boolean {
  if (!search || !search.trim()) return true;
  const q = normalizeText(search.trim());

  // 1. Full name match (e.g. 'Aarav', 'Mehta')
  if (normalizeText(patient.fullName).includes(q)) return true;

  // 2. Patient ID match (e.g. 'PT-2041', '2041', 'pt-2041')
  if (normalizeText(patient.id).includes(q)) return true;

  // 3. Area match
  if (patient.area && normalizeText(patient.area).includes(q)) return true;

  // 4. Email match
  if (patient.email && normalizeText(patient.email).includes(q)) return true;

  // 5. Exact raw phone string match
  if (patient.phone.toLowerCase().includes(q)) return true;

  // 5. Normalized digits-only phone match (e.g. '9876541021' matches '+91 98765 41021')
  const qDigits = q.replace(/\D/g, '');
  if (qDigits.length >= 3) {
    const patientPhoneDigits = patient.phone.replace(/\D/g, '');
    if (patientPhoneDigits.includes(qDigits)) return true;
  }

  return false;
}
