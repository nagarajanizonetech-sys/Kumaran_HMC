import type {
  ExamFinding,
  ExaminationTree,
  InvestigationCatalogItem,
  InvestigationOrder,
  InvestigationSuggestion,
} from '../../../types/domain';
import { hospitalApi } from '../../../services/api/hospitalApi';
import type { PaginatedResponse } from '../../../services/api/contracts';
import { DATA_MODE } from '../../../services/repositories/mode';

let cachedTree: ExaminationTree | null = null;

export function clearExamTreeCache(): void {
  cachedTree = null;
}

export async function fetchExaminationTree(): Promise<ExaminationTree | null> {
  if (DATA_MODE !== 'api') {
    return cachedTree;
  }
  if (cachedTree) return cachedTree;
  const data = await hospitalApi.getExaminationTree();
  cachedTree = data;
  return data;
}

export async function searchInvestigationsCatalog(params: {
  query?: string;
  modality?: string;
  page?: number;
  pageSize?: number;
}): Promise<PaginatedResponse<InvestigationCatalogItem>> {
  if (DATA_MODE !== 'api') {
    return { items: [], page: 1, pageSize: 20, total: 0 };
  }
  return hospitalApi.listInvestigations({ ...params, activeOnly: true });
}

export async function fetchInvestigationSuggestions(
  findings: ExamFinding[],
): Promise<{ suggestions: InvestigationSuggestion[]; disclaimer: string }> {
  if (DATA_MODE !== 'api' || findings.length === 0) {
    return {
      suggestions: [],
      disclaimer: 'Suggestions are a guide. The doctor decides what to advise.',
    };
  }
  return hospitalApi.getInvestigationSuggestions(findings);
}

export function isRedFlagFinding(finding: Pick<ExamFinding, 'problemTypeCodes' | 'details'>): boolean {
  const codes = new Set(finding.problemTypeCodes || []);
  if (codes.has('fracture_suspected') || codes.has('open_wound') || codes.has('dislocation')) {
    return true;
  }
  const isSuddenInjury = finding.details?.onset === 'sudden_injury';
  if (isSuddenInjury && codes.has('numbness')) {
    return true;
  }
  if (isSuddenInjury && finding.details?.ableToBearWeight === false) {
    return true;
  }
  return false;
}

export function buildFindingSummary(finding: {
  regionLabel: string;
  sideOrLevel?: string | null;
  locationLabels: string[];
  problemLabels: string[];
  details: ExamFinding['details'];
}): string {
  const parts: string[] = [];
  const head = [finding.sideOrLevel, finding.regionLabel].filter(Boolean).join(' ');
  const locText = finding.locationLabels.length ? finding.locationLabels.join(', ').toLowerCase() : '';
  const prefix = locText ? `${head}, ${locText}` : head;

  const probs = finding.problemLabels.length ? finding.problemLabels.join(', ').toLowerCase() : 'examined';
  parts.push(`${prefix}: ${probs}`);

  if (finding.details.durationValue && finding.details.durationUnit) {
    parts.push(`for ${finding.details.durationValue} ${finding.details.durationUnit}`);
  }
  if (finding.details.onset === 'sudden_injury') {
    parts.push('sudden onset after injury');
  } else if (finding.details.onset === 'gradual') {
    parts.push('gradual onset');
  }
  if (finding.details.severity) {
    parts.push(`${finding.details.severity} severity`);
  } else if (typeof finding.details.severityScore === 'number') {
    parts.push(`pain ${finding.details.severityScore}/10`);
  }
  return parts.join(', ');
}

export function formatFindingsToLegacyText(findings: ExamFinding[], otherNotes: string): string {
  const lines = findings.map((f) => {
    const summary = f.pathLabels?.summary || f.regionCode;
    const urgent = f.redFlag ? ' [Urgent attention]' : '';
    const note = f.notes?.trim() ? ` — ${f.notes.trim()}` : '';
    return `• ${summary}${urgent}${note}`;
  });
  const trimmedOther = otherNotes.trim();
  if (trimmedOther) {
    lines.push(trimmedOther);
  }
  return lines.join('\n');
}

export function formatOrdersToLegacyText(orders: InvestigationOrder[]): string {
  return orders
    .map((o) => {
      const part = [o.side, o.bodyPart].filter(Boolean).join(' ');
      const title = part ? `${o.name} (${part})` : o.name;
      const note = o.note?.trim() ? ` — ${o.note.trim()}` : '';
      return `• ${title}${note}`;
    })
    .join('\n');
}
