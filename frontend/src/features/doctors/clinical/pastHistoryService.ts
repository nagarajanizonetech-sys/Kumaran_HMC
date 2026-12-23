import type {
  AllergyEntry,
  PastHistoryCatalogResponse,
  PastHistoryData,
} from '../../../types/domain';
import { hospitalApi } from '../../../services/api/hospitalApi';
import { DATA_MODE } from '../../../services/repositories/mode';

let cachedPastHistoryCatalog: PastHistoryCatalogResponse | null = null;

export function clearPastHistoryCatalogCache(): void {
  cachedPastHistoryCatalog = null;
}

export async function fetchPastHistoryCatalog(): Promise<PastHistoryCatalogResponse | null> {
  if (DATA_MODE !== 'api') {
    return cachedPastHistoryCatalog;
  }
  if (cachedPastHistoryCatalog) return cachedPastHistoryCatalog;
  const res = await hospitalApi.getPastHistoryCatalog();
  cachedPastHistoryCatalog = res;
  return res;
}

export function createEmptyPastHistory(): PastHistoryData {
  return {
    schemaVersion: 1,
    medical: { status: 'not_asked', items: [], notes: '' },
    surgical: { status: 'not_asked', items: [], notes: '' },
    injuries: { status: 'not_asked', items: [], notes: '' },
    drugs: { status: 'not_asked', items: [], medicines: [], notes: '' },
    allergies: { status: 'not_asked', noKnownAllergies: false, items: [], notes: '' },
    family: { status: 'not_asked', items: [], notes: '' },
    personal: {
      status: 'not_asked',
      occupation: '',
      dominantHand: '',
      smoking: '',
      smokingDetails: '',
      alcohol: '',
      physicalActivity: '',
      sportName: '',
      notes: '',
    },
    menstrual: {
      status: 'not_asked',
      menstrualStatus: '',
      ageAtMenopause: '',
      gravida: '',
      para: '',
      abortions: '',
      currentlyPregnantOrBreastfeeding: false,
      hormoneTherapy: false,
      notes: '',
    },
  };
}

export interface CriticalSummaryBadge {
  key: string;
  label: string;
  tone: 'danger' | 'warn' | 'info';
}

export function extractCriticalSummaryBadges(data: PastHistoryData | null | undefined): CriticalSummaryBadge[] {
  if (!data) return [];
  const badges: CriticalSummaryBadge[] = [];

  if (data.allergies?.items?.length) {
    const names = data.allergies.items.map((a) => a.substance).slice(0, 2).join(', ');
    const more = data.allergies.items.length > 2 ? ` +${data.allergies.items.length - 2}` : '';
    badges.push({ key: 'allergies', label: `Allergy: ${names}${more}`, tone: 'danger' });
  } else if (data.allergies?.noKnownAllergies) {
    badges.push({ key: 'nkda', label: 'No known allergies', tone: 'info' });
  }

  for (const d of data.drugs?.items ?? []) {
    if (d.code === 'blood_thinners') {
      badges.push({ key: 'blood_thinners', label: 'Blood thinners', tone: 'warn' });
    } else if (d.code === 'steroids') {
      badges.push({ key: 'steroids', label: 'Steroids', tone: 'warn' });
    }
  }

  for (const m of data.medical?.items ?? []) {
    if (m.code === 'diabetes') badges.push({ key: 'diabetes', label: 'Diabetes', tone: 'info' });
    if (m.code === 'hypertension') badges.push({ key: 'hypertension', label: 'Hypertension', tone: 'info' });
    if (m.code === 'heart_disease') badges.push({ key: 'heart_disease', label: 'Heart disease', tone: 'warn' });
    if (m.code === 'kidney_disease') badges.push({ key: 'kidney_disease', label: 'Kidney disease', tone: 'warn' });
  }

  const implants = (data.surgical?.items ?? []).filter((s) => s.implantPresent);
  if (implants.length > 0) {
    badges.push({ key: 'implants', label: `Implant / Replacement (${implants.length})`, tone: 'warn' });
  }

  return badges;
}

export function findMatchingAllergy(
  medicineName: string,
  data: PastHistoryData | null | undefined,
  allergySynonyms: Record<string, string[]> = {},
): AllergyEntry | null {
  const med = (medicineName || '').trim().toLowerCase();
  if (!med || !data?.allergies?.items?.length) return null;

  for (const allergy of data.allergies.items) {
    if (allergy.allergyType !== 'Drug') continue;
    const sub = (allergy.substance || '').trim().toLowerCase();
    if (sub && (med.includes(sub) || sub.includes(med))) {
      return allergy;
    }
    const code = (allergy.code || '').trim().toLowerCase();
    if (code && allergySynonyms[code]) {
      const hit = allergySynonyms[code].some((syn) => med.includes(syn.toLowerCase()));
      if (hit) return allergy;
    }
  }
  return null;
}
