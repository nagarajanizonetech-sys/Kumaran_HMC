import type { BmiScheme, Vitals } from '../types/domain';

export type BmiCategoryLabel = 'Underweight' | 'Normal' | 'Overweight' | 'Obese';

export interface BmiCategoryInfo {
  label: BmiCategoryLabel;
  tone: 'warn' | 'success' | 'danger';
}

export const MIN_HEIGHT_CM = 30;
export const MAX_HEIGHT_CM = 250;
export const MIN_WEIGHT_KG = 1;
export const MAX_WEIGHT_KG = 400;

export const BMI_TOOLTIP_TEXT = 'Guide only, the doctor decides.';
export const BMI_CHILD_NOTE = 'Category not shown for children (needs age and sex growth charts)';

const HEIGHT_REGEX = /^([+-]?\d+(?:\.\d+)?)\s*(cm|cms|m)?$/i;
const WEIGHT_REGEX = /^([+-]?\d+(?:\.\d+)?)\s*(kg|kgs)?$/i;

export function parseHeightCm(raw?: string | number | null): number | null {
  if (raw === null || raw === undefined || typeof raw === 'boolean') return null;
  if (typeof raw === 'number') {
    if (!Number.isFinite(raw) || raw < MIN_HEIGHT_CM || raw > MAX_HEIGHT_CM) return null;
    return raw;
  }
  const text = String(raw).trim();
  if (!text) return null;
  const match = HEIGHT_REGEX.exec(text);
  if (!match) return null;
  let val = Number(match[1]);
  if (!Number.isFinite(val)) return null;
  const unit = (match[2] || 'cm').toLowerCase();
  if (unit === 'm') {
    val *= 100;
  }
  if (val < MIN_HEIGHT_CM || val > MAX_HEIGHT_CM) return null;
  return val;
}

export function parseWeightKg(raw?: string | number | null): number | null {
  if (raw === null || raw === undefined || typeof raw === 'boolean') return null;
  if (typeof raw === 'number') {
    if (!Number.isFinite(raw) || raw < MIN_WEIGHT_KG || raw > MAX_WEIGHT_KG) return null;
    return raw;
  }
  const text = String(raw).trim();
  if (!text) return null;
  const match = WEIGHT_REGEX.exec(text);
  if (!match) return null;
  const val = Number(match[1]);
  if (!Number.isFinite(val) || val < MIN_WEIGHT_KG || val > MAX_WEIGHT_KG) return null;
  return val;
}

/**
 * Computes BMI = weight(kg) / (height(m) * height(m)), rounded half-up to 1 decimal place.
 * Matches backend app/services/bmi.py rounding rules.
 */
export function calculateBmi(
  heightRaw?: string | number | null,
  weightRaw?: string | number | null,
): number | null {
  const heightCm = parseHeightCm(heightRaw);
  const weightKg = parseWeightKg(weightRaw);
  if (heightCm === null || weightKg === null) return null;
  const heightM = heightCm / 100;
  const denom = heightM * heightM;
  if (!Number.isFinite(denom) || denom <= 0) return null;
  const raw = weightKg / denom;
  if (!Number.isFinite(raw) || raw <= 0) return null;
  return Math.round(Number((raw * 10).toPrecision(12))) / 10;
}

export function formatBmiValue(bmi?: number | null): string {
  if (bmi === null || bmi === undefined || !Number.isFinite(bmi) || bmi <= 0) return '--';
  return bmi.toFixed(1);
}

export function getAgeAtDate(birthDate?: string | null, atDate?: string | Date | null): number | null {
  if (!birthDate) return null;
  const dobStr = birthDate.trim().slice(0, 10);
  const dobParts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dobStr);
  if (!dobParts) return null;
  const dobY = Number(dobParts[1]);
  const dobM = Number(dobParts[2]);
  const dobD = Number(dobParts[3]);

  let refY: number;
  let refM: number;
  let refD: number;
  if (!atDate) {
    const now = new Date();
    refY = now.getFullYear();
    refM = now.getMonth() + 1;
    refD = now.getDate();
  } else if (atDate instanceof Date) {
    if (Number.isNaN(atDate.getTime())) return null;
    refY = atDate.getFullYear();
    refM = atDate.getMonth() + 1;
    refD = atDate.getDate();
  } else {
    const parsed = new Date(atDate);
    if (Number.isNaN(parsed.getTime())) return null;
    refY = parsed.getFullYear();
    refM = parsed.getMonth() + 1;
    refD = parsed.getDate();
  }

  let years = refY - dobY;
  if (refM < dobM || (refM === dobM && refD < dobD)) {
    years -= 1;
  }
  return years >= 0 ? years : null;
}

export function getBmiCategory(
  bmi: number | null | undefined,
  ageYears: number | null | undefined,
  scheme: BmiScheme = 'asia_pacific',
): BmiCategoryInfo | null {
  if (bmi === null || bmi === undefined || !Number.isFinite(bmi) || bmi <= 0) return null;
  if (ageYears === null || ageYears === undefined || ageYears < 18) return null;

  if (bmi < 18.5) {
    return { label: 'Underweight', tone: 'warn' };
  }
  if (scheme === 'who') {
    if (bmi < 25.0) return { label: 'Normal', tone: 'success' };
    if (bmi < 30.0) return { label: 'Overweight', tone: 'warn' };
    return { label: 'Obese', tone: 'danger' };
  }
  // Default: asia_pacific
  if (bmi < 23.0) return { label: 'Normal', tone: 'success' };
  if (bmi < 25.0) return { label: 'Overweight', tone: 'warn' };
  return { label: 'Obese', tone: 'danger' };
}

export function resolveDisplayBmi(
  vitals: Partial<Vitals> | null | undefined,
  options?: { birthDate?: string | null; atDate?: string | Date | null; scheme?: BmiScheme },
): { bmi: number | null; category: BmiCategoryInfo | null; ageYears: number | null } {
  const heightRaw = vitals?.height;
  const weightRaw = vitals?.weight;
  const hasInputs = Boolean(heightRaw?.trim() && weightRaw?.trim());
  const computed = calculateBmi(heightRaw, weightRaw);
  const bmi = hasInputs
    ? computed
    : typeof vitals?.bmi === 'number' && Number.isFinite(vitals.bmi) && vitals.bmi > 0
    ? Number(vitals.bmi.toFixed(1))
    : null;
  const ageYears = getAgeAtDate(options?.birthDate, options?.atDate);
  const scheme = options?.scheme ?? 'asia_pacific';
  const category = getBmiCategory(bmi, ageYears, scheme);
  return { bmi, category, ageYears };
}

/** Remove derived BMI fields before sending vitals to the backend. */
export function stripDerivedVitals(vitals?: Vitals | null): Vitals | undefined {
  if (!vitals) return undefined;
  return {
    bloodPressure: vitals.bloodPressure ?? '',
    pulse: vitals.pulse ?? '',
    temperature: vitals.temperature ?? '',
    height: vitals.height ?? '',
    weight: vitals.weight ?? '',
    oxygenSaturation: vitals.oxygenSaturation ?? '',
  };
}
