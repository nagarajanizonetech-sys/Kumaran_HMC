import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { format, isValid, parseISO } from 'date-fns';
import {
  AlertCircle,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FileText,
  FlaskConical,
  Image as ImageIcon,
  Pill,
  Plus,
  Printer,
  Stethoscope,
  Activity,
  X,
} from 'lucide-react';
import type { BmiScheme, Consultation, Department, ExamFinding, ExaminationTree, InvestigationOrder, PatientDocument, PrescriptionImage, PrescriptionItem } from '../../../types/domain';
import { fetchExaminationTree, formatFindingsToLegacyText, formatOrdersToLegacyText } from './examCatalogService';
import { GuidedExamBuilder } from './GuidedExamBuilder';
import { InvestigationSection } from './InvestigationSection';
import { Card, SectionHeading } from '../../../components/ui/Card';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Modal } from '../../../components/ui/Modal';
import { AuthImage } from '../../../components/shared/AuthImage';
import { BmiBadge } from '../../../components/shared/BmiBadge';
import { resolveDisplayBmi } from '../../../utils/bmi';
import { hospitalApi } from '../../../services/api/hospitalApi';
import { DATA_MODE } from '../../../services/repositories/mode';
import { dateLabel, departmentLabel, downloadFile, fetchPdfBlobUrl, resolveDocumentUrl, resolveInlineDocumentUrl } from '../../../utils/format';
import {
  PrintLetterhead,
  PrintPatientMeta,
  PrintRxTable,
  PrintDoctorSignatureBlock,
} from '../../../components/shared/PrintTemplates';

interface UploadDateGroup<T> {
  dateKey: string;
  label: string;
  items: T[];
}

function groupByUploadDate<T extends { uploadedAt?: string }>(
  items?: T[],
  fallbackDate?: string
): UploadDateGroup<T>[] {
  if (!items || items.length === 0) return [];
  const map = new Map<string, { dateKey: string; label: string; items: T[] }>();

  items.forEach((item) => {
    const raw = item.uploadedAt || fallbackDate || new Date().toISOString();
    let dateKey = 'other';
    let label = 'Uploaded Files';
    try {
      const d = typeof raw === 'string' ? parseISO(raw) : new Date(raw);
      if (isValid(d)) {
        dateKey = format(d, 'yyyy-MM-dd');
        label = format(d, 'd MMMM yyyy');
      }
    } catch {
      dateKey = 'other';
      label = 'Uploaded Files';
    }

    if (!map.has(dateKey)) {
      map.set(dateKey, { dateKey, label, items: [] });
    }
    map.get(dateKey)!.items.push(item);
  });

  return Array.from(map.values()).sort((a, b) => b.dateKey.localeCompare(a.dateKey));
}


const doctorNames: Record<Department, string> = {
  orthopaedics: 'Dr. M. John, MBBS, MS (Orthopaedics), DNB (Ortho)',
};

/** Parse the stored diagnosis string (newline-separated) into an array of tags */
function parseDiagnosisTags(raw: string): string[] {
  return raw
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Serialize tags back to newline-separated string */
function serializeDiagnosisTags(tags: string[]): string {
  return tags.join('\n');
}

interface ClinicalNotesPanelProps {
  department: Department;
  consultation: Consultation;
  onChange: (patch: Partial<Consultation>) => void;
  previousVisits?: Consultation[];
  onCopyPrescription?: (items: PrescriptionItem[]) => void;
  onOpenDocumentsTab?: () => void;
  onJumpToOrder?: (orderId: string) => void;
  patient?: { id: string; fullName: string; dateOfBirth?: string; gender: string; phone?: string; address?: string };
  bmiScheme?: BmiScheme;
}

export function ClinicalNotesPanel({
  department,
  consultation,
  onChange,
  previousVisits = [],
  onCopyPrescription,
  onOpenDocumentsTab,
  onJumpToOrder,
  patient,
  bmiScheme,
}: ClinicalNotesPanelProps) {


  const [onDemandVisits, setOnDemandVisits] = useState<Consultation[] | null>(null);
  const [patientDocs, setPatientDocs] = useState<PatientDocument[]>([]);

  useEffect(() => {
    if (DATA_MODE !== 'api' || !consultation.patientId) {
      setOnDemandVisits(null);
      setPatientDocs([]);
      return;
    }
    let active = true;
    const loadHistoryAndDocs = async () => {
      try {
        const allVisits: Consultation[] = [];
        let vPage = 1;
        while (true) {
          const vRes = await hospitalApi.listVisits({
            patientId: consultation.patientId,
            department,
            page: vPage,
            pageSize: 200,
          });
          allVisits.push(...vRes.items);
          if (allVisits.length >= vRes.total || vRes.items.length === 0) break;
          vPage += 1;
        }
        if (active) setOnDemandVisits(allVisits);
      } catch {
        if (active) setOnDemandVisits(null);
      }

      try {
        const allDocs: PatientDocument[] = [];
        let dPage = 1;
        while (true) {
          const dRes = await hospitalApi.listDocuments({
            patientId: consultation.patientId,
            page: dPage,
            pageSize: 200,
          });
          allDocs.push(...dRes.items);
          if (allDocs.length >= dRes.total || dRes.items.length === 0) break;
          dPage += 1;
        }
        if (active) setPatientDocs(allDocs);
      } catch {
        if (active) setPatientDocs([]);
      }
    };
    loadHistoryAndDocs();
    return () => {
      active = false;
    };
  }, [consultation.patientId, consultation.id, department]);

  // Strictly isolate history: only show past finalized visits for the current doctor's department
  const deptPreviousVisits = useMemo(() => {
    const source = onDemandVisits !== null
      ? onDemandVisits.filter((v) => v.id !== consultation.id && v.status === 'Finalized')
      : (previousVisits || []);
    return source
      .filter((v) => v.department === department)
      .sort((a, b) => b.visitedAt.localeCompare(a.visitedAt));
  }, [onDemandVisits, previousVisits, consultation.id, department]);

  const otherPatientDocs = useMemo(() => {
    const visitDocIds = new Set<string>();
    deptPreviousVisits.forEach((v) => (v.documents || []).forEach((d) => visitDocIds.add(d.id)));
    (consultation.documents || []).forEach((d) => visitDocIds.add(d.id));
    return patientDocs.filter((d) => !d.visitId && !visitDocIds.has(d.id));
  }, [patientDocs, deptPreviousVisits, consultation.documents]);

  const [expandedVisits, setExpandedVisits] = useState<Record<string, boolean>>(() => {
    if (deptPreviousVisits.length > 0) {
      return { [deptPreviousVisits[0].id]: true };
    }
    return {};
  });

  useEffect(() => {
    if (deptPreviousVisits.length > 0) {
      setExpandedVisits((prev) => {
        if (Object.keys(prev).length === 0) {
          return { [deptPreviousVisits[0].id]: true };
        }
        return prev;
      });
    }
  }, [deptPreviousVisits]);

  const [previewImage, setPreviewImage] = useState<PrescriptionImage | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [copiedItemIds, setCopiedItemIds] = useState<Record<string, boolean>>({});
  const [printingPastVisit, setPrintingPastVisit] = useState<{
    visit: Consultation;
    mode: 'files' | 'prescription';
  } | null>(null);

  const handlePrintPastVisit = (visit: Consultation, mode: 'files' | 'prescription') => {
    setPrintingPastVisit({ visit, mode });
    const printClass = mode === 'files' ? 'print-past-clinical' : 'print-past-prescription';
    document.body.classList.add(printClass);
    window.setTimeout(() => {
      window.print();
      document.body.classList.remove(printClass);
      setPrintingPastVisit(null);
    }, 120);
  };

  // Diagnosis tag input state
  const [diagInput, setDiagInput] = useState('');
  const diagInputRef = useRef<HTMLInputElement>(null);
  const diagTags = parseDiagnosisTags(consultation.diagnosis ?? '');

  const [examTree, setExamTree] = useState<ExaminationTree | null>(null);
  const [examTreeLoading, setExamTreeLoading] = useState(false);
  const [examTreeError, setExamTreeError] = useState<string | null>(null);
  const [otherExamNotes, setOtherExamNotes] = useState('');

  useEffect(() => {
    const raw = (consultation.examination || '').trim();
    const hasStructured = (consultation.examinationFindings?.length ?? 0) > 0;
    if (!hasStructured) {
      setOtherExamNotes(raw);
    } else {
      const extra = raw
        .split('\n')
        .filter((line) => !line.trim().startsWith('•'))
        .join('\n')
        .trim();
      setOtherExamNotes(extra);
    }
  }, [consultation.id]);

  useEffect(() => {
    let active = true;
    setExamTreeLoading(true);
    setExamTreeError(null);
    fetchExaminationTree()
      .then((data) => {
        if (active) setExamTree(data);
      })
      .catch((err) => {
        if (active) setExamTreeError(err instanceof Error ? err.message : 'Failed to load exam catalog');
      })
      .finally(() => {
        if (active) setExamTreeLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  // Fetch local Blob URL for reliable PDF inline preview (bypasses cross-origin iframe blocking)
  useEffect(() => {
    let active = true;

    if (!previewImage) {
      setPdfBlobUrl(null);
      setPdfLoading(false);
      setPdfError(null);
      return;
    }

    const isPdf =
      previewImage.mimeType === 'application/pdf' ||
      previewImage.name?.toLowerCase().endsWith('.pdf');

    if (!isPdf) {
      setPdfBlobUrl(null);
      setPdfLoading(false);
      setPdfError(null);
      return;
    }

    setPdfLoading(true);
    setPdfError(null);

    fetchPdfBlobUrl(previewImage)
      .then((url) => {
        if (!active) {
          if (url && url.startsWith('blob:')) URL.revokeObjectURL(url);
          return;
        }
        setPdfBlobUrl(url);
        setPdfLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setPdfBlobUrl(resolveInlineDocumentUrl(previewImage));
        setPdfError(err instanceof Error ? err.message : 'Could not prepare inline PDF preview.');
        setPdfLoading(false);
      });

    return () => {
      active = false;
    };
  }, [previewImage]);

  const toggleVisit = (id: string) => {
    setExpandedVisits((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleCopySingleItem = (item: PrescriptionItem) => {
    if (!onCopyPrescription) return;
    onCopyPrescription([item]);
    setCopiedItemIds((prev) => ({ ...prev, [item.id]: true }));
    setTimeout(() => {
      setCopiedItemIds((prev) => ({ ...prev, [item.id]: false }));
    }, 2000);
  };

  const handleCopyAllItems = (items: PrescriptionItem[]) => {
    if (!onCopyPrescription || !items.length) return;
    onCopyPrescription(items);
  };

  // Diagnosis tag handlers
  const addDiagTag = () => {
    const val = diagInput.trim();
    if (!val) return;
    if (diagTags.includes(val)) {
      setDiagInput('');
      return;
    }
    const updated = [...diagTags, val];
    onChange({ diagnosis: serializeDiagnosisTags(updated) });
    setDiagInput('');
    diagInputRef.current?.focus();
  };

  const removeDiagTag = (tag: string) => {
    const updated = diagTags.filter((t) => t !== tag);
    onChange({ diagnosis: serializeDiagnosisTags(updated) });
  };

  const handleDiagKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addDiagTag();
    } else if (e.key === 'Backspace' && diagInput === '' && diagTags.length > 0) {
      removeDiagTag(diagTags[diagTags.length - 1]);
    }
  };

  const isLocked = consultation.status === 'Finalized';

  return (
    <div className="stack" style={{ gap: '18px' }}>

      {/* ── 1. Patient Clinical History & Previous Visits (Department-Specific) ── */}
      <Card>
        <SectionHeading
          title={`${departmentLabel(department)} Clinical History & Previous Visits`}
          subtitle={`Review previous consultation history, assigned prescriptions, and uploaded documents for ${departmentLabel(department)}.`}
          action={
            deptPreviousVisits.length > 0 ? (
              <Badge tone="neutral">
                {deptPreviousVisits.length} Previous Visit{deptPreviousVisits.length === 1 ? '' : 's'}
              </Badge>
            ) : null
          }
        />

        {deptPreviousVisits.length === 0 ? (
          <div
            style={{
              marginTop: '10px',
              padding: '10px 14px',
              borderRadius: '8px',
              background: '#F8FAFC',
              border: '1px dashed var(--line)',
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              fontSize: '13px',
              color: 'var(--muted)',
            }}
          >
            <Stethoscope size={16} color="var(--teal)" />
            <span>
              <strong style={{ color: 'var(--navy)' }}>First Visit</strong> · No prior {departmentLabel(department)} consultations recorded.
            </span>
          </div>
        ) : (
          <div className="stack" style={{ gap: '14px', marginTop: '12px' }}>
            {deptPreviousVisits.map((visit, index) => {
              const isExpanded = !!expandedVisits[visit.id];
              const isLatest = index === 0;
              const rxCount = visit.prescription?.length || 0;
              const imgCount = visit.prescriptionImages?.length || 0;
              const docCount = visit.documents?.length || 0;
              const hasVitals = visit.vitals && Object.values(visit.vitals).some(Boolean);

              return (
                <div
                  key={visit.id}
                  className="past-visit-card"
                  style={{
                    border: '1px solid var(--line)',
                    borderRadius: '10px',
                    overflow: 'hidden',
                    background: '#FFFFFF',
                    boxShadow: '0 1px 3px rgba(0,0,0,0.03)',
                  }}
                >
                  {/* Collapsible Card Header */}
                  <div
                    onClick={() => toggleVisit(visit.id)}
                    style={{
                      padding: '12px 16px',
                      background: isExpanded ? '#F8FAFC' : '#FFFFFF',
                      borderBottom: isExpanded ? '1px solid var(--line)' : 'none',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      cursor: 'pointer',
                      userSelect: 'none',
                      transition: 'background 0.15s',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontWeight: 700, color: 'var(--navy)', fontSize: '13px' }}>
                        <Calendar size={14} color="var(--teal)" />
                        {dateLabel(visit.visitedAt, 'd MMM yyyy')}
                      </span>
                      <span style={{ fontSize: '11px', color: 'var(--muted)', display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                        <Clock size={12} />
                        {dateLabel(visit.visitedAt, 'h:mm a')}
                      </span>
                      <Badge tone="neutral">
                        {departmentLabel(visit.department)}
                      </Badge>
                      <span style={{ fontSize: '11px', color: 'var(--ink)', fontWeight: 500 }}>
                        {visit.id}
                      </span>
                      {isLatest && (
                        <span style={{ fontSize: '10px', fontWeight: 600, padding: '2px 7px', borderRadius: '4px', background: '#FEF3C7', color: '#92400E' }}>
                          Most Recent Visit
                        </span>
                      )}
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                      <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                        {rxCount} meds · {docCount} doc{docCount === 1 ? '' : 's'}{imgCount > 0 ? ` · ${imgCount} rx` : ''}
                      </span>
                      <button
                        type="button"
                        className="icon-button"
                        style={{ width: 28, height: 28 }}
                        aria-label={isExpanded ? 'Collapse visit details' : 'Expand visit details'}
                      >
                        {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                      </button>
                    </div>
                  </div>

                  {/* Collapsible Card Body */}
                  {isExpanded && (
                    <div style={{ padding: '16px', display: 'grid', gap: '16px' }}>

                      {/* Vitals Summary Strip if recorded */}
                      {hasVitals && (
                        <div style={{ background: '#F8FAFC', border: '1px solid #E2E8F0', borderRadius: '8px', padding: '10px 14px' }}>
                          <span style={{ fontSize: '11px', fontWeight: 600, color: 'var(--muted)', display: 'block', marginBottom: '6px', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                            <Activity size={12} style={{ display: 'inline', marginRight: '4px', verticalAlign: '-1px' }} />
                            Vitals at this visit
                          </span>
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 16px' }}>
                            {visit.vitals.bloodPressure && (
                              <div style={{ fontSize: '12px' }}>
                                <span style={{ color: 'var(--muted)' }}>BP: </span>
                                <strong style={{ color: 'var(--navy)' }}>{visit.vitals.bloodPressure}</strong>
                              </div>
                            )}
                            {visit.vitals.pulse && (
                              <div style={{ fontSize: '12px' }}>
                                <span style={{ color: 'var(--muted)' }}>Pulse: </span>
                                <strong style={{ color: 'var(--navy)' }}>{visit.vitals.pulse}</strong>
                              </div>
                            )}
                            {visit.vitals.temperature && (
                              <div style={{ fontSize: '12px' }}>
                                <span style={{ color: 'var(--muted)' }}>Temp: </span>
                                <strong style={{ color: 'var(--navy)' }}>{visit.vitals.temperature}</strong>
                              </div>
                            )}
                            {visit.vitals.oxygenSaturation && (
                              <div style={{ fontSize: '12px' }}>
                                <span style={{ color: 'var(--muted)' }}>SpO₂: </span>
                                <strong style={{ color: 'var(--navy)' }}>{visit.vitals.oxygenSaturation}</strong>
                              </div>
                            )}
                            {visit.vitals.weight && (
                              <div style={{ fontSize: '12px' }}>
                                <span style={{ color: 'var(--muted)' }}>Weight: </span>
                                <strong style={{ color: 'var(--navy)' }}>{visit.vitals.weight}</strong>
                              </div>
                            )}
                            {visit.vitals.height && (
                              <div style={{ fontSize: '12px' }}>
                                <span style={{ color: 'var(--muted)' }}>Height: </span>
                                <strong style={{ color: 'var(--navy)' }}>{visit.vitals.height}</strong>
                              </div>
                            )}
                            {(() => {
                              const prevBmi = resolveDisplayBmi(visit.vitals, {
                                birthDate: patient?.dateOfBirth,
                                atDate: visit.visitedAt,
                                scheme: bmiScheme,
                              });
                              if (prevBmi.bmi === null) return null;
                              return (
                                <div style={{ fontSize: '12px', display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                                  <span style={{ color: 'var(--muted)' }}>BMI: </span>
                                  <BmiBadge
                                    bmi={prevBmi.bmi}
                                    category={prevBmi.category}
                                    ageYears={prevBmi.ageYears}
                                    compact
                                  />
                                </div>
                              );
                            })()}
                          </div>
                        </div>
                      )}

                      {/* Symptoms & Diagnosis */}
                      <div
                        style={{
                          display: 'grid',
                          gridTemplateColumns: visit.diagnosis ? 'repeat(2, minmax(0, 1fr))' : '1fr',
                          gap: '16px',
                          alignItems: 'stretch',
                        }}
                      >
                        <div style={{ background: '#FFFBEB', border: '1px solid #FDE68A', borderRadius: '8px', padding: '14px 16px', display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 700, color: '#92400E', marginBottom: '6px' }}>
                            <AlertCircle size={14} />
                            <span>Previous Chief Complaints</span>
                          </div>
                          <p style={{ margin: 0, fontSize: '13px', color: '#78350F', lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>
                            {visit.symptoms || 'No specific complaints logged.'}
                          </p>
                          {visit.department === 'orthopaedics' && !(visit.examinationFindings?.length) && (visit.painLocation || (visit.side && visit.side !== 'Not applicable')) && (
                            <p style={{ margin: '8px 0 0', fontSize: '12px', color: '#92400E' }}>
                              <strong>Location:</strong> {visit.painLocation || 'General'} · <strong>Side:</strong> {visit.side || 'N/A'}
                            </p>
                          )}
                        </div>

                        {visit.diagnosis && (
                          <div style={{ background: '#F0FDF4', border: '1px solid #BBF7D0', borderRadius: '8px', padding: '14px 16px', display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 700, color: '#166534', marginBottom: '6px' }}>
                              <CheckCircle2 size={14} />
                              <span>Previous Diagnosis</span>
                            </div>
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                              {parseDiagnosisTags(visit.diagnosis).map((tag, i) => (
                                <span
                                  key={i}
                                  style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    padding: '3px 10px',
                                    borderRadius: '999px',
                                    background: '#DCFCE7',
                                    color: '#14532D',
                                    fontSize: '12px',
                                    fontWeight: 600,
                                  }}
                                >
                                  {tag}
                                </span>
                              ))}
                            </div>
                            {visit.treatmentPlan && (
                              <p style={{ margin: '8px 0 0', fontSize: '12px', color: '#166534' }}>
                                <strong>Advice:</strong> {visit.treatmentPlan}
                              </p>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Past History Snapshot (for visits with snapshot) or legacy text */}
                      {(visit.pastHistorySnapshot || visit.medicalHistory || visit.allergies) && (
                        <div
                          style={{
                            background: '#FFFDF7',
                            border: '1px solid #FDE68A',
                            borderRadius: '8px',
                            padding: '10px 14px',
                            fontSize: '12.5px',
                            color: '#334155',
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px', flexWrap: 'wrap', gap: '6px' }}>
                            <strong style={{ color: '#92400E' }}>Past History Snapshot</strong>
                            {visit.pastHistoryReviewedAt && (
                              <Badge tone="success">Reviewed by {visit.pastHistoryReviewedByName || 'Doctor'}</Badge>
                            )}
                          </div>
                          {visit.pastHistorySnapshot ? (
                            <div className="stack" style={{ gap: '2px' }}>
                              {visit.pastHistorySnapshot.allergies?.noKnownAllergies ? (
                                <div><strong>Allergies:</strong> No known allergies</div>
                              ) : visit.pastHistorySnapshot.allergies?.items?.length ? (
                                <div style={{ color: '#991B1B' }}>
                                  <strong>Allergies:</strong> {visit.pastHistorySnapshot.allergies.items.map((a) => a.substance).join(', ')}
                                </div>
                              ) : null}
                              {visit.pastHistorySnapshot.medical?.items?.length ? (
                                <div><strong>Medical:</strong> {visit.pastHistorySnapshot.medical.items.map((m) => m.otherText || m.label).join(', ')}</div>
                              ) : null}
                              {visit.pastHistorySnapshot.surgical?.items?.length ? (
                                <div><strong>Surgical:</strong> {visit.pastHistorySnapshot.surgical.items.map((s) => s.operationLabel).join(', ')}</div>
                              ) : null}
                              {visit.pastHistorySnapshot.drugs?.items?.length || visit.pastHistorySnapshot.drugs?.medicines?.length ? (
                                <div>
                                  <strong>Drugs:</strong>{' '}
                                  {[
                                    ...(visit.pastHistorySnapshot.drugs.items || []).map((d) => d.label),
                                    ...(visit.pastHistorySnapshot.drugs.medicines || []).map((m) => m.name),
                                  ].join(', ')}
                                </div>
                              ) : null}
                            </div>
                          ) : (
                            <div>
                              {visit.medicalHistory && <div><strong>Medical History:</strong> {visit.medicalHistory}</div>}
                              {visit.allergies && <div><strong>Allergies:</strong> {visit.allergies}</div>}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Previous Examination & Investigations */}
                      {(visit.examinationFindings?.length || visit.examination || visit.bodyRegionTemplate) && (
                        <div
                          style={{
                            background: '#F8FAFC',
                            border: '1px solid #E2E8F0',
                            borderRadius: '8px',
                            padding: '12px 16px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '4px',
                          }}
                        >
                          <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--navy)' }}>
                            Previous Examination Findings
                          </div>
                          {visit.examinationFindings?.length ? (
                            <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '13px', color: '#334155', lineHeight: 1.5 }}>
                              {visit.examinationFindings.map((f) => (
                                <li key={f.id}>
                                  {f.pathLabels?.summary || f.regionCode}
                                  {f.redFlag ? ' [Urgent attention]' : ''}
                                  {f.notes ? ` — ${f.notes}` : ''}
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p style={{ margin: 0, fontSize: '13px', color: '#334155', lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>
                              {visit.examination}
                              {visit.bodyRegionTemplate?.findings ? `\n${visit.bodyRegionTemplate.findings}` : ''}
                            </p>
                          )}
                        </div>
                      )}

                      {(visit.investigationOrders?.length || visit.investigation) && (
                        <div
                          style={{
                            background: '#F0F9FF',
                            border: '1px solid #BAE6FD',
                            borderRadius: '8px',
                            padding: '12px 16px',
                            display: 'flex',
                            flexDirection: 'column',
                            minWidth: 0,
                          }}
                        >
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: '6px',
                              fontSize: '12px',
                              fontWeight: 700,
                              color: '#0369A1',
                              marginBottom: '6px',
                            }}
                          >
                            <FlaskConical size={14} />
                            <span>Previous Investigations &amp; Diagnostic Tests</span>
                          </div>
                          {visit.investigationOrders?.length ? (
                            <div className="stack" style={{ gap: '8px' }}>
                              <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '13px', color: '#0C4A6E', lineHeight: 1.5 }}>
                                {visit.investigationOrders.map((ord) => {
                                  const part = [ord.side, ord.bodyPart].filter(Boolean).join(' ');
                                  const linkedDocs = (visit.documents || []).filter((d) => d.investigationOrderId === ord.id);
                                  const ordStatus = linkedDocs.length > 0 ? 'Received' : ord.skipped ? 'Skipped' : 'Pending';
                                  return (
                                    <li key={ord.id}>
                                      <strong>{ord.name}{part ? ` (${part})` : ''}</strong> — [{ordStatus}]
                                      {ord.skipped && ord.skippedReason ? ` (${ord.skippedReason})` : ''}
                                      {ord.note ? ` · ${ord.note}` : ''}
                                      {linkedDocs.length > 0 && (
                                        <span style={{ display: 'block', fontSize: '12px', color: '#0369A1' }}>
                                          Files: {linkedDocs.map((d) => d.name).join(', ')}
                                        </span>
                                      )}
                                    </li>
                                  );
                                })}
                              </ul>
                            </div>
                          ) : (
                            <p
                              style={{
                                margin: 0,
                                fontSize: '13px',
                                color: '#0C4A6E',
                                lineHeight: 1.5,
                                whiteSpace: 'pre-wrap',
                              }}
                            >
                              {visit.investigation}
                            </p>
                          )}
                        </div>
                      )}

                      {/* Assigned Prescriptions */}
                      <div style={{ border: '1px solid #E2E8F0', borderRadius: '8px', padding: '14px', background: '#FFFFFF' }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px', flexWrap: 'wrap', gap: '8px' }}>
                          <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--navy)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                            <Pill size={15} color="var(--teal)" />
                            Assigned Prescriptions ({rxCount} medication{rxCount === 1 ? '' : 's'})
                          </span>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                            {rxCount > 0 && (
                              <Button
                                size="small"
                                variant="secondary"
                                onClick={() => handlePrintPastVisit(visit, 'prescription')}
                                icon={<Printer size={13} />}
                                title="Print past visit prescription"
                              >
                                Print prescription
                              </Button>
                            )}
                            {rxCount > 0 && onCopyPrescription && (
                              <Button
                                size="small"
                                variant="secondary"
                                onClick={() => handleCopyAllItems(visit.prescription)}
                                icon={<Copy size={13} />}
                              >
                                Copy all to today's prescription
                              </Button>
                            )}
                          </div>
                        </div>

                        {rxCount > 0 ? (
                          <div className="table-wrap" style={{ margin: 0 }}>
                            <table className="data-table past-rx-table" style={{ width: '100%', tableLayout: 'fixed', fontSize: '12px', borderCollapse: 'collapse' }}>
                              <thead>
                                <tr>
                                  <th style={{ width: '40px', textAlign: 'center' }}>#</th>
                                  <th style={{ width: onCopyPrescription ? '28%' : '32%', padding: '10px 12px' }}>Medicine Name &amp; Strength</th>
                                  <th style={{ width: onCopyPrescription ? '18%' : '20%', padding: '10px 12px' }}>Dosage &amp; Route</th>
                                  <th style={{ width: onCopyPrescription ? '18%' : '20%', padding: '10px 12px' }}>Frequency &amp; Duration</th>
                                  <th style={{ width: onCopyPrescription ? '26%' : '28%', padding: '10px 12px' }}>Instructions</th>
                                  {onCopyPrescription && <th style={{ textAlign: 'center', width: '90px' }}>Action</th>}
                                </tr>
                              </thead>
                              <tbody>
                                {visit.prescription.map((rx, rxIdx) => {
                                  const isCopied = copiedItemIds[rx.id];
                                  return (
                                    <tr key={rx.id || rxIdx}>
                                      <td style={{ textAlign: 'center', color: 'var(--muted)', verticalAlign: 'top', padding: '12px 6px' }}>{rxIdx + 1}</td>
                                      <td>
                                        <strong style={{ color: 'var(--navy)' }}>{rx.medicineName}</strong>
                                        {rx.strength && <span style={{ color: 'var(--muted)', display: 'block', fontSize: '11px' }}>{rx.strength}</span>}
                                        {rx.appliedAreas && rx.appliedAreas.length > 0 && (
                                          <span style={{ color: '#047857', display: 'block', fontSize: '11px', fontWeight: 600, marginTop: '2px' }}>
                                           Area: {rx.appliedAreas.join(', ')}
                                          </span>
                                        )}
                                      </td>
                                      <td>
                                        <span>{rx.dosage || '—'}</span>
                                        {rx.route && <span style={{ color: 'var(--muted)', display: 'block', fontSize: '11px' }}>{rx.route}</span>}
                                      </td>
                                      <td>
                                        <span>{rx.frequency || '—'}</span>
                                        {rx.duration && <span style={{ color: 'var(--muted)', display: 'block', fontSize: '11px' }}>{rx.duration}</span>}
                                      </td>
                                      <td>
                                        <span style={{ color: 'var(--ink)', fontSize: '12px' }}>{rx.instructions || 'As directed'}</span>
                                      </td>
                                      {onCopyPrescription && (
                                        <td style={{ textAlign: 'center' }}>
                                          <Button
                                            size="small"
                                            variant={isCopied ? 'primary' : 'ghost'}
                                            onClick={() => handleCopySingleItem(rx)}
                                            icon={isCopied ? <Check size={12} /> : <Copy size={12} />}
                                            style={{ fontSize: '11px', padding: '3px 8px' }}
                                          >
                                            {isCopied ? 'Copied' : 'Copy'}
                                          </Button>
                                        </td>
                                      )}
                                    </tr>
                                  );
                                })}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)', fontStyle: 'italic' }}>
                            No digital medications were prescribed in this visit.
                          </p>
                        )}
                      </div>

                      {/* Uploaded Prescription / Scans (Grouped & Separated by Upload Date) */}
                      <div style={{ border: '1px solid #E2E8F0', borderRadius: '8px', padding: '14px', background: '#FFFFFF' }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
                          <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--navy)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                            <ImageIcon size={15} color="var(--teal)" />
                            Uploaded Prescription &amp; Attachments ({imgCount})
                          </span>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                            {imgCount > 0 && (
                              <span style={{ fontSize: '11px', color: '#64748B', background: '#F1F5F9', padding: '2px 8px', borderRadius: '6px', fontWeight: 500 }}>
                                Separated by upload date
                              </span>
                            )}
                            {imgCount > 0 && (
                              <Button
                                size="small"
                                variant="secondary"
                                onClick={() => handlePrintPastVisit(visit, 'files')}
                                icon={<Printer size={13} />}
                                title="Print uploaded files and prescription scans"
                              >
                                Print old files
                              </Button>
                            )}
                          </div>
                        </div>

                        {imgCount > 0 ? (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                            {groupByUploadDate(visit.prescriptionImages, visit.visitedAt).map((group) => (
                              <div key={group.dateKey} style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                                {/* Dashed Date Separator Bar */}
                                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', margin: '4px 0 2px' }}>
                                  <div style={{ flex: 1, borderTop: '1px dashed #CBD5E1' }} />
                                  <span
                                    style={{
                                      fontSize: '11.5px',
                                      fontWeight: 700,
                                      color: '#334155',
                                      background: '#F8FAFC',
                                      border: '1px solid #CBD5E1',
                                      padding: '3px 12px',
                                      borderRadius: '16px',
                                      display: 'inline-flex',
                                      alignItems: 'center',
                                      gap: '6px',
                                      boxShadow: '0 1px 2px rgba(0,0,0,0.02)',
                                    }}
                                  >
                                    <Calendar size={13} color="#0D9488" />
                                    <span>{group.label}</span>
                                    <span style={{ fontSize: '10.5px', color: '#64748B', fontWeight: 600 }}>
                                      ({group.items.length} {group.items.length === 1 ? 'file' : 'files'})
                                    </span>
                                  </span>
                                  <div style={{ flex: 1, borderTop: '1px dashed #CBD5E1' }} />
                                </div>

                                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(130px, 1fr))', gap: '12px' }}>
                                  {group.items.map((img, imgIdx) => {
                                    const isPdf = img.mimeType === 'application/pdf' || img.name?.toLowerCase().endsWith('.pdf');
                                    const url = resolveInlineDocumentUrl(img);

                                    return (
                                      <div
                                        key={img.id || imgIdx}
                                        onClick={() => setPreviewImage(img)}
                                        style={{
                                          border: '1px solid #CBD5E1',
                                          borderRadius: '8px',
                                          overflow: 'hidden',
                                          background: '#F8FAFC',
                                          cursor: 'pointer',
                                          transition: 'transform 0.15s, box-shadow 0.15s',
                                        }}
                                        title="Click to preview"
                                      >
                                        {isPdf ? (
                                          <div style={{ height: '90px', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', background: '#FEE2E2', color: '#DC2626' }}>
                                            <FileText size={28} />
                                            <span style={{ fontSize: '10px', fontWeight: 700, marginTop: '4px' }}>PDF File</span>
                                          </div>
                                        ) : (
                                          <div style={{ height: '90px', background: '#E2E8F0', display: 'flex', alignItems: 'center', justifyContent: 'center', overflow: 'hidden' }}>
                                            <img
                                              src={url}
                                              alt={img.name}
                                              style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                                              onError={(e) => {
                                                e.currentTarget.style.display = 'none';
                                              }}
                                            />
                                          </div>
                                        )}
                                        <div style={{ padding: '6px 8px', display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '4px' }}>
                                            <span style={{ fontSize: '11px', color: 'var(--navy)', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                              {img.name || `Scan ${imgIdx + 1}`}
                                            </span>
                                            <Eye size={13} color="var(--muted)" style={{ flexShrink: 0 }} />
                                          </div>
                                          {img.uploadedAt && (
                                            <span style={{ fontSize: '10px', color: '#64748B' }}>
                                              {dateLabel(img.uploadedAt, 'h:mm a')} · {(img.size / 1024).toFixed(0)} KB
                                            </span>
                                          )}
                                        </div>
                                      </div>
                                    );
                                  })}
                                </div>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)', fontStyle: 'italic' }}>
                            No prescription images or scans attached for this visit.
                          </p>
                        )}
                      </div>

                      {/* Clinical Documents */}
                      {visit.documents && visit.documents.length > 0 && (
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '12px' }}>
                          <div style={{ background: '#F8FAFC', border: '1px solid #E2E8F0', borderRadius: '8px', padding: '10px 14px' }}>
                            <span style={{ fontSize: '11px', fontWeight: 600, color: 'var(--navy)', display: 'block', marginBottom: '8px' }}>
                              Attached Clinical Documents ({visit.documents.length})
                            </span>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                              {visit.documents.map((doc) => (
                                <div
                                  key={doc.id}
                                  style={{
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'space-between',
                                    gap: '8px',
                                    padding: '6px 10px',
                                    background: '#FFFFFF',
                                    border: '1px solid #E2E8F0',
                                    borderRadius: '6px',
                                  }}
                                >
                                  <div style={{ minWidth: 0, display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                    <FileText size={13} color="var(--teal)" />
                                    <strong style={{ fontSize: '12px', color: 'var(--navy)' }}>{doc.name}</strong>
                                    <Badge tone="neutral">{doc.category}</Badge>
                                    <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                                      {dateLabel(doc.uploadedAt, 'd MMM yyyy')}
                                    </span>
                                  </div>
                                  <div style={{ display: 'inline-flex', gap: '4px', flexShrink: 0 }}>
                                    <Button
                                      type="button"
                                      variant="secondary"
                                      size="small"
                                      onClick={() => setPreviewImage(doc as any)}
                                      icon={<Eye size={12} />}
                                    >
                                      Preview
                                    </Button>
                                    <Button
                                      type="button"
                                      variant="ghost"
                                      size="small"
                                      onClick={() => downloadFile(resolveDocumentUrl(doc), doc.name)}
                                      icon={<Download size={12} />}
                                    >
                                      Download
                                    </Button>
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {otherPatientDocs.length > 0 && (
          <div style={{ marginTop: '16px', paddingTop: '14px', borderTop: '1px solid var(--line)' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
              <strong style={{ fontSize: '12.5px', color: 'var(--navy)' }}>
                Other patient documents (not linked to a visit)
              </strong>
              <Badge tone="neutral">{otherPatientDocs.length}</Badge>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {otherPatientDocs.map((doc) => (
                <div
                  key={doc.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '8px',
                    padding: '8px 12px',
                    background: '#F8FAFC',
                    border: '1px solid #E2E8F0',
                    borderRadius: '8px',
                  }}
                >
                  <div style={{ minWidth: 0, display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <FileText size={13} color="var(--teal)" />
                    <strong style={{ fontSize: '12px', color: 'var(--navy)' }}>{doc.name}</strong>
                    <Badge tone="neutral">{doc.category}</Badge>
                    <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                      {dateLabel(doc.uploadedAt, 'd MMM yyyy')}
                    </span>
                  </div>
                  <div style={{ display: 'inline-flex', gap: '4px', flexShrink: 0 }}>
                    <Button
                      type="button"
                      variant="secondary"
                      size="small"
                      onClick={() => setPreviewImage(doc as any)}
                      icon={<Eye size={12} />}
                    >
                      Preview
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="small"
                      onClick={() => downloadFile(resolveDocumentUrl(doc), doc.name)}
                      icon={<Download size={12} />}
                    >
                      Download
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>

      {/* ── 2. Chief Complaints / Reason for visit ── */}
      <Card>
        <SectionHeading
          title="Chief Complaints / Reason for visit"
          subtitle="Document the patient's presenting complaints and chief problem for this visit."
        />
        {!isLocked && (examTree?.complaintChips?.length ?? 0) > 0 && (
          <div style={{ marginTop: '10px', display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
            {examTree!.complaintChips.map((chip) => (
              <button
                key={chip.id}
                type="button"
                onClick={() => {
                  const current = (consultation.symptoms || '').trim();
                  if (!current) {
                    onChange({ symptoms: chip.label });
                  } else if (!current.toLowerCase().includes(chip.label.toLowerCase())) {
                    onChange({ symptoms: `${current}, ${chip.label}` });
                  }
                }}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '4px',
                  padding: '4px 10px',
                  borderRadius: '999px',
                  background: '#F1F5F9',
                  border: '1px solid #CBD5E1',
                  fontSize: '12px',
                  color: '#334155',
                  cursor: 'pointer',
                  fontWeight: 500,
                }}
              >
                <Plus size={12} color="#0D9488" />
                <span>{chip.label}</span>
              </button>
            ))}
          </div>
        )}
        <div style={{ marginTop: '12px' }}>
          <textarea
            id="clinical-chief-complaints"
            className="control textarea"
            value={consultation.symptoms}
            onChange={(event) => onChange({ symptoms: event.target.value })}
            placeholder="Enter the patient's chief complaints, duration, and presenting problems..."
            rows={4}
            style={{ width: '100%', minHeight: 96 }}
          />
        </div>
      </Card>

      {/* ── 3. Examination Findings ── */}
      <Card>
        <SectionHeading
          title="Examination Findings"
          subtitle="Build structured joint or spine findings step by step and add clinical Assessment."
        />
        {consultation.bodyRegionTemplate && (
          <div
            style={{
              marginTop: '12px',
              padding: '10px 12px',
              borderRadius: '8px',
              background: '#F8FAFC',
              border: '1px solid var(--line)',
              fontSize: '12.5px',
            }}
          >
            <strong style={{ display: 'block', color: 'var(--navy)', marginBottom: '4px' }}>
              Legacy Body Region Notes ({consultation.bodyRegionTemplate.region} · {consultation.bodyRegionTemplate.side})
            </strong>
            {consultation.bodyRegionTemplate.findings && (
              <p style={{ margin: 0, color: '#334155', whiteSpace: 'pre-wrap' }}>{consultation.bodyRegionTemplate.findings}</p>
            )}
          </div>
        )}
        <div style={{ marginTop: '12px' }}>
          <GuidedExamBuilder
            tree={examTree}
            treeLoading={examTreeLoading}
            treeError={examTreeError}
            findings={consultation.examinationFindings ?? []}
            otherNotes={otherExamNotes}
            disabled={isLocked}
            onChangeFindings={(nextFindings: ExamFinding[]) => {
              onChange({
                examinationFindings: nextFindings,
                examination: formatFindingsToLegacyText(nextFindings, otherExamNotes),
              });
            }}
            onChangeOtherNotes={(nextNotes: string) => {
              setOtherExamNotes(nextNotes);
              onChange({
                examination: formatFindingsToLegacyText(consultation.examinationFindings ?? [], nextNotes),
              });
            }}
          />
        </div>
      </Card>

      {/* ── 4. Investigations / Diagnostic Tests ── */}
      <Card>
        <SectionHeading
          title="Investigations / Diagnostic Tests"
          subtitle="Review rule-based suggestions from findings, tick what to advise, or add other tests."
        />
        {!(consultation.investigationOrders?.length) && consultation.investigation && (
          <div
            style={{
              marginTop: '12px',
              padding: '10px 12px',
              borderRadius: '8px',
              background: '#F8FAFC',
              border: '1px solid var(--line)',
              fontSize: '12.5px',
            }}
          >
            <strong style={{ display: 'block', color: 'var(--navy)', marginBottom: '4px' }}>
              Recorded Investigation Notes (Legacy)
            </strong>
            <p style={{ margin: 0, color: '#334155', whiteSpace: 'pre-wrap' }}>{consultation.investigation}</p>
          </div>
        )}
        <div style={{ marginTop: '12px' }}>
          <InvestigationSection
            findings={consultation.examinationFindings ?? []}
            orders={consultation.investigationOrders ?? []}
            documents={consultation.documents ?? []}
            disabled={isLocked}
            onChangeOrders={(nextOrders: InvestigationOrder[]) => {
              onChange({
                investigationOrders: nextOrders,
                investigation: formatOrdersToLegacyText(nextOrders),
              });
            }}
            onOpenDocumentsTab={onOpenDocumentsTab}
            onJumpToOrder={onJumpToOrder}
          />
        </div>
      </Card>

      {/* ── 4. Diagnosis ── */}
      <Card>
        <SectionHeading
          title="Diagnosis"
          subtitle="Add one or more diagnoses for this visit. Type a diagnosis name and press Enter or Save."
        />

        {/* Tag display area */}
        <div style={{ marginTop: '12px' }}>
          {diagTags.length > 0 && (
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '8px',
                marginBottom: '14px',
                padding: '10px 12px',
                background: '#F0FDF4',
                border: '1px solid #BBF7D0',
                borderRadius: '8px',
              }}
            >
              {diagTags.map((tag, i) => (
                <span
                  key={i}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '5px',
                    padding: '4px 10px 4px 12px',
                    borderRadius: '999px',
                    background: '#DCFCE7',
                    border: '1px solid #86EFAC',
                    color: '#14532D',
                    fontSize: '13px',
                    fontWeight: 600,
                    lineHeight: 1.3,
                  }}
                >
                  {tag}
                  {!isLocked && (
                    <button
                      type="button"
                      onClick={() => removeDiagTag(tag)}
                      aria-label={`Remove diagnosis: ${tag}`}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        width: '16px',
                        height: '16px',
                        borderRadius: '50%',
                        background: '#86EFAC',
                        border: 'none',
                        cursor: 'pointer',
                        padding: 0,
                        color: '#14532D',
                        flexShrink: 0,
                      }}
                    >
                      <X size={10} strokeWidth={2.5} />
                    </button>
                  )}
                </span>
              ))}
            </div>
          )}

          {/* Input row */}
          {!isLocked && (
            <div style={{ display: 'flex', gap: '8px', alignItems: 'flex-start' }}>
              <div style={{ flex: 1 }}>
                <input
                  ref={diagInputRef}
                  id="diagnosis-input"
                  type="text"
                  className="control"
                  value={diagInput}
                  onChange={(e) => setDiagInput(e.target.value)}
                  onKeyDown={handleDiagKeyDown}
                  placeholder="Type a diagnosis name and press Enter or Save…"
                  autoComplete="off"
                />
              </div>
              <Button
                variant="primary"
                size="small"
                onClick={addDiagTag}
                disabled={!diagInput.trim()}
                icon={<Plus size={14} />}
                style={{ marginTop: '1px', whiteSpace: 'nowrap' }}
              >
                Save
              </Button>
            </div>
          )}

          {diagTags.length === 0 && (
            <div
              style={{
                padding: '10px 14px',
                marginTop: '14px',
                background: '#F8FAFC',
                border: '1px dashed #CBD5E1',
                borderRadius: '8px',
                fontSize: '12px',
                color: 'var(--muted)',
                fontStyle: 'italic',
              }}
            >
              No diagnosis added yet. Type below and press Enter or click Save.
            </div>
          )}
        </div>
      </Card>

      {/* Image & PDF Preview Modal */}
      {previewImage && (() => {
        const isPdf =
          previewImage.mimeType === 'application/pdf' ||
          previewImage.name?.toLowerCase().endsWith('.pdf');
        const resolvedDirectUrl = resolveInlineDocumentUrl(previewImage);
        const activeUrl = pdfBlobUrl || resolvedDirectUrl;

        return (
          <Modal
            open={!!previewImage}
            onClose={() => setPreviewImage(null)}
            title={previewImage.name || 'Prescription Attachment Preview'}
            subtitle={previewImage.size ? `${(previewImage.size / 1024).toFixed(0)} KB · Prescription attachment` : undefined}
            wide
          >
            <div style={{ textAlign: 'center', padding: '6px' }}>
              {pdfError && <div style={{ color: '#DC2626', fontSize: '12px', marginBottom: '8px' }}>{pdfError}</div>}
              {isPdf ? (
                <div style={{ position: 'relative', width: '100%', minHeight: '65vh' }}>
                  {pdfLoading ? (
                    <div
                      style={{
                        height: '65vh',
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        justifyContent: 'center',
                        background: '#F8FAFC',
                        borderRadius: '8px',
                        border: '1px solid var(--line)',
                        gap: '12px',
                      }}
                    >
                      <Activity size={32} style={{ color: 'var(--teal)', animation: 'spin 1.5s linear infinite' }} />
                      <span style={{ fontSize: '13px', fontWeight: 500, color: 'var(--navy)' }}>Preparing PDF preview…</span>
                    </div>
                  ) : (
                    <iframe
                      src={activeUrl}
                      title={previewImage.name || 'Prescription PDF Preview'}
                      style={{ width: '100%', height: '72vh', border: '1px solid var(--line)', borderRadius: '8px', background: '#FFFFFF' }}
                    />
                  )}
                </div>
              ) : (
                <AuthImage
                  doc={previewImage as any}
                  alt={previewImage.name}
                  style={{ maxWidth: '100%', maxHeight: '72vh', objectFit: 'contain', borderRadius: '6px', border: '1px solid #E2E8F0' }}
                />
              )}

              <div style={{ marginTop: '14px', display: 'flex', justifyContent: 'center', flexWrap: 'wrap', gap: '8px' }}>
                {isPdf && (
                  <Button
                    size="small"
                    variant="primary"
                    onClick={() => window.open(activeUrl, '_blank', 'noopener,noreferrer')}
                    icon={<ExternalLink size={14} />}
                    style={{ background: '#13808D', borderColor: '#13808D' }}
                  >
                    Open in New Tab
                  </Button>
                )}
                <Button
                  size="small"
                  variant="secondary"
                  onClick={() => {
                    if (isPdf) {
                      window.open(activeUrl, '_blank', 'noopener,noreferrer');
                    } else {
                      const win = window.open('', '_blank');
                      if (win) {
                        win.document.write(`<html><head><title>${previewImage.name || 'Medical File'}</title><style>body{margin:0;display:flex;align-items:center;justify-content:center;height:100vh;}img{max-width:100%;max-height:100%;}</style></head><body><img src="${resolvedDirectUrl}" onload="window.print();window.close();"/></body></html>`);
                        win.document.close();
                      }
                    }
                  }}
                  icon={<Printer size={14} />}
                >
                  Print File
                </Button>
                <Button
                  size="small"
                  variant="secondary"
                  onClick={() => downloadFile(resolveDocumentUrl(previewImage), previewImage.name)}
                  icon={<Download size={14} />}
                >
                  Download File
                </Button>
                <Button size="small" variant="secondary" onClick={() => setPreviewImage(null)}>
                  Close Preview
                </Button>
              </div>
            </div>
          </Modal>
        );
      })()}

      {/* Printable Historical Visit Record (Portaled to body so .doctor-workspace print-hide rules don't hide it) */}
      {printingPastVisit &&
        createPortal(
          <section
            className={`print-sheet ${printingPastVisit.mode === 'files' ? 'past-clinical-print-sheet' : 'past-prescription-print-sheet'}`}
            aria-label="Printable historical visit record"
          >
            <PrintLetterhead
              department={department}
              documentTitle={printingPastVisit.mode === 'files' ? 'HISTORICAL MEDICAL FILES & SCANNED PRESCRIPTIONS' : 'HISTORICAL PRESCRIPTION / MEDICAL ORDER'}
              documentSubTitle={`Previous Consultation Record · Visit ${printingPastVisit.visit.id || 'N/A'}`}
            />
            {patient && (
              <PrintPatientMeta
                patient={patient as any}
                visitedAt={printingPastVisit.visit.visitedAt}
                doctorName={doctorNames[department]}
                tokenOrVisitLabel={`Historical Visit ${printingPastVisit.visit.id || ''} · ${dateLabel(printingPastVisit.visit.visitedAt, 'd MMM yyyy, h:mm a')}`}
              />
            )}

            {printingPastVisit.visit.diagnosis && (
              <div className="print-diagnosis-banner">
                <span className="print-diag-label">Clinical Indication / Diagnosis:</span>
                <strong className="print-diag-value">{printingPastVisit.visit.diagnosis}</strong>
              </div>
            )}

            {/* If printing prescription, show Rx table */}
            {printingPastVisit.mode === 'prescription' && (
              <PrintRxTable items={printingPastVisit.visit.prescription ?? []} />
            )}

            {/* Uploaded Scans / Old Files */}
            {printingPastVisit.visit.prescriptionImages && printingPastVisit.visit.prescriptionImages.length > 0 && (
              <div className="print-prescription-images-wrap print-no-break" style={{ marginTop: 14 }}>
                <div className="print-block-heading">
                  Uploaded Prescription Scans &amp; Attached Files ({printingPastVisit.visit.prescriptionImages.length})
                </div>
                <div className="print-prescription-images-grid">
                  {printingPastVisit.visit.prescriptionImages.map((img, i) => {
                    const isPdf = img.mimeType === 'application/pdf' || img.name?.toLowerCase().endsWith('.pdf');
                    return (
                      <div key={img.id || i} className="print-prescription-img-tile">
                        {isPdf ? (
                          <div style={{ padding: '20px 10px', textAlign: 'center', background: '#F8FAFC', borderRadius: 4, border: '1px solid #CBD5E1' }}>
                            <span style={{ fontWeight: 700, color: '#DC2626', fontSize: 13, display: 'block' }}>[PDF Document]</span>
                            <p style={{ margin: '6px 0 0', fontSize: 11, color: '#334155' }}>{img.name}</p>
                          </div>
                        ) : (
                          <AuthImage doc={img} alt={img.name || `Prescription Attachment ${i + 1}`} />
                        )}
                        <span className="print-prescription-img-caption">
                          {img.name || `File ${i + 1}`}
                          {img.uploadedAt && <span> · {dateLabel(img.uploadedAt, 'd MMM yyyy')}</span>}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {printingPastVisit.visit.documents && printingPastVisit.visit.documents.length > 0 && (
              <div className="print-block print-no-break" style={{ marginTop: 14 }}>
                <div className="print-block-heading">Attached Diagnostic Documents &amp; Imaging ({printingPastVisit.visit.documents.length})</div>
                <div className="print-documents-grid">
                  {printingPastVisit.visit.documents.map((doc, idx) => (
                    <div key={doc.id || idx} className="print-document-tile">
                      <strong>{doc.name}</strong>
                      <span>Category: {doc.category || 'Diagnostic'} · {doc.uploadedAt ? dateLabel(doc.uploadedAt, 'd MMM yyyy') : ''}</span>
                      {doc.size ? <span>Size: {(doc.size / 1024).toFixed(0)} KB</span> : null}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {((printingPastVisit.visit.investigationOrders?.length ?? 0) > 0 || printingPastVisit.visit.investigation) && (
              <div className="print-block print-no-break" style={{ marginTop: 14 }}>
                <div className="print-block-heading">Recommended Investigations &amp; Diagnostic Tests</div>
                {printingPastVisit.visit.investigationOrders?.length ? (
                  <ul style={{ margin: 0, paddingLeft: '18px' }}>
                    {printingPastVisit.visit.investigationOrders.map((ord) => {
                      const part = [ord.side, ord.bodyPart].filter(Boolean).join(' ');
                      return (
                        <li key={ord.id}>
                          {ord.name}{part ? ` (${part})` : ''}{ord.note ? ` — ${ord.note}` : ''}
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="print-block-content">{printingPastVisit.visit.investigation}</p>
                )}
              </div>
            )}

            {printingPastVisit.visit.treatmentPlan && (
              <div className="print-block print-no-break" style={{ marginTop: 14 }}>
                <div className="print-block-heading">Medication Advice &amp; Patient Instructions</div>
                <p className="print-block-content">{printingPastVisit.visit.treatmentPlan}</p>
              </div>
            )}

            <PrintDoctorSignatureBlock
              doctorName={doctorNames[department]}
              department={department}
              date={printingPastVisit.visit.visitedAt}
            />
          </section>,
          document.body,
        )}

    </div>
  );
}
