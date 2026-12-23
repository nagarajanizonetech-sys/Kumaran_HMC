export interface ClinicChargeItem {
  id: string;
  name: string;
  category: 'Injection' | 'Consumable' | 'Procedure' | 'Service' | 'Other';
  price: number;
  unit?: string;
  department?: 'orthopaedics' | 'all';
}

export const CHARGES_UPDATED_EVENT = 'tosh-clinic-charges-updated';
const STORAGE_KEY = 'carehub_clinic_charges_master';

const defaultCharges: ClinicChargeItem[] = [
  { id: 'CHG-104', name: 'Local Anaesthetic Lidocaine 2% Injection', category: 'Injection', price: 250, unit: 'per vial', department: 'all' },
  { id: 'CHG-201', name: 'Sterile Cotton Roll / Cotton Pack', category: 'Consumable', price: 50, unit: 'pack', department: 'all' },
  { id: 'CHG-202', name: 'Sterile Gauze & Surgical Dressing Pack', category: 'Consumable', price: 120, unit: 'set', department: 'all' },
  { id: 'CHG-203', name: 'Disposable Syringe & 30G Needle Pack', category: 'Consumable', price: 60, unit: 'set of 2', department: 'all' },
  { id: 'CHG-204', name: 'Micropore Surgical Tape & Bandage', category: 'Consumable', price: 80, unit: 'roll', department: 'all' },
  { id: 'CHG-205', name: 'Betadine Antiseptic Cleansing Solution', category: 'Consumable', price: 100, unit: 'application', department: 'all' },
  { id: 'CHG-207', name: 'Surgical Latex Gloves & Disposable Drapes', category: 'Consumable', price: 90, unit: 'pair', department: 'all' },
  { id: 'CHG-301', name: 'Intra-articular Knee PRP Injection', category: 'Procedure', price: 4500, unit: 'per knee', department: 'orthopaedics' },
  { id: 'CHG-302', name: 'POP Slab / Cast Application', category: 'Procedure', price: 1200, unit: 'per limb', department: 'orthopaedics' },
];

import { DATA_MODE, requireDemoMode } from '../repositories/mode';
import { requestJson } from '../api/httpClient';

let cachedApiCharges: ClinicChargeItem[] | null = null;

export function clearChargesCache(): void {
  cachedApiCharges = null;
}

export async function fetchClinicCharges(): Promise<ClinicChargeItem[]> {
  if (DATA_MODE === 'api') {
    const items = await requestJson<any[]>('/catalog/charges');
    const mapped: ClinicChargeItem[] = Array.isArray(items)
      ? items.map((c) => ({
          id: c.displayId || c.id,
          name: c.name,
          category: c.category,
          price: c.price,
          unit: c.unit,
          department: c.department,
        }))
      : [];
    cachedApiCharges = mapped;
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent(CHARGES_UPDATED_EVENT, { detail: mapped }));
    }
    return mapped;
  }
  return getClinicCharges();
}

export function getClinicCharges(): ClinicChargeItem[] {
  if (DATA_MODE === 'api') {
    return cachedApiCharges ?? [];
  }
  if (cachedApiCharges !== null) {
    return cachedApiCharges;
  }
  if (typeof window !== 'undefined') {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          cachedApiCharges = parsed;
          return parsed;
        }
      }
    } catch {
      // Proceed to default fallback
    }
  }
  return defaultCharges;
}

export async function saveClinicCharge(charge: ClinicChargeItem): Promise<void> {
  if (DATA_MODE === 'api') {
    const current = cachedApiCharges ?? [];
    const existingIndex = current.findIndex((c) => c.id === charge.id);
    if (existingIndex >= 0) {
      await requestJson(`/catalog/charges/${encodeURIComponent(charge.id)}`, {
        method: 'PUT',
        body: JSON.stringify({
          name: charge.name,
          category: charge.category,
          price: charge.price,
          unit: charge.unit || '',
          department: charge.department || 'all',
        }),
      });
    } else {
      await requestJson('/catalog/charges', {
        method: 'POST',
        body: JSON.stringify({
          name: charge.name,
          category: charge.category,
          price: charge.price,
          unit: charge.unit || '',
          department: charge.department || 'all',
        }),
      });
    }
    await fetchClinicCharges();
    return;
  }

  const current = getClinicCharges();
  const existingIndex = current.findIndex((c) => c.id === charge.id);
  const updated =
    existingIndex >= 0
      ? current.map((c) => (c.id === charge.id ? charge : c))
      : [charge, ...current];
  cachedApiCharges = updated;
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
    window.dispatchEvent(new CustomEvent(CHARGES_UPDATED_EVENT, { detail: updated }));
  }
}

export async function deleteClinicCharge(id: string): Promise<void> {
  if (DATA_MODE === 'api') {
    await requestJson(`/catalog/charges/${encodeURIComponent(id)}`, { method: 'DELETE' });
    await fetchClinicCharges();
    return;
  }

  const current = getClinicCharges();
  const updated = current.filter((c) => c.id !== id);
  cachedApiCharges = updated;
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
    window.dispatchEvent(new CustomEvent(CHARGES_UPDATED_EVENT, { detail: updated }));
  }
}

export function resetClinicCharges(): ClinicChargeItem[] {
  requireDemoMode();
  cachedApiCharges = [...defaultCharges];
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(defaultCharges));
    window.dispatchEvent(new CustomEvent(CHARGES_UPDATED_EVENT, { detail: defaultCharges }));
  }
  return defaultCharges;
}
