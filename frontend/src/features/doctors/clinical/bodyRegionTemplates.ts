import { DATA_MODE } from '../../../services/repositories/mode';
import { requestJson } from '../../../services/api/httpClient';

export interface BodyRegionDefinition {
  region: string;
  fields: string[];
}

export const TEMPLATES_UPDATED_EVENT = 'tosh-body-region-templates-updated';

let cachedApiTemplates: BodyRegionDefinition[] | null = null;

export function clearTemplatesCache(): void {
  cachedApiTemplates = null;
}

export async function fetchBodyRegionTemplates(): Promise<BodyRegionDefinition[]> {
  if (DATA_MODE !== 'api') {
    return cachedApiTemplates ?? [];
  }
  try {
    const data = await requestJson<BodyRegionDefinition[]>('/templates/body-regions');
    const resolved = Array.isArray(data)
      ? data.map((item) => ({
          region: item.region,
          fields: Array.isArray(item.fields) ? item.fields : [],
        }))
      : [];
    cachedApiTemplates = resolved;
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent(TEMPLATES_UPDATED_EVENT, { detail: resolved }));
    }
    return resolved;
  } catch {
    cachedApiTemplates = [];
    return [];
  }
}

export function readBodyRegionTemplates(): BodyRegionDefinition[] {
  return cachedApiTemplates ?? [];
}
