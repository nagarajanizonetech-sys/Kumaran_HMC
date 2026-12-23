import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  History,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import type {
  AllergyEntry,
  CurrentMedicineEntry,
  ExamRegionNode,
  MedicalHistoryItem,
  MedicineCatalogItem,
  PastHistoryCatalogResponse,
  PastHistoryData,
  PastHistoryRevision,
  PastHistorySectionStatus,
  Patient,
  PreviousInjuryItem,
  SurgicalHistoryItem,
} from '../../../types/domain';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card } from '../../../components/ui/Card';
import { Modal } from '../../../components/ui/Modal';
import { hospitalApi } from '../../../services/api/hospitalApi';
import { DATA_MODE } from '../../../services/repositories/mode';
import { dateLabel, getAge } from '../../../utils/format';

export interface PastHistoryPanelProps {
  patient: Patient;
  data: PastHistoryData;
  version: number;
  updatedAt?: string | null;
  updatedByName?: string | null;
  catalog: PastHistoryCatalogResponse | null;
  examRegions?: ExamRegionNode[];
  visitId?: string;
  isVisitFinalized?: boolean;
  reviewedAt?: string | null;
  reviewedByName?: string | null;
  conflictError?: boolean;
  saveStatus?: 'idle' | 'saving' | 'saved' | 'error';
  showRevisionsButton?: boolean;
  onChangeData: (next: PastHistoryData) => void;
  onReloadLatest?: () => void;
  onMarkReviewed?: () => Promise<void>;
}

const STATUS_BADGE: Record<PastHistorySectionStatus, { label: string; tone: 'neutral' | 'success' | 'info' }> = {
  not_asked: { label: 'Not asked', tone: 'neutral' },
  none: { label: 'None / not applicable', tone: 'info' },
  has_entries: { label: 'Has entries', tone: 'success' },
};

function SectionShell({
  title,
  status,
  open,
  onToggle,
  children,
}: {
  title: string;
  status: PastHistorySectionStatus;
  open: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}) {
  const meta = STATUS_BADGE[status];
  return (
    <Card>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          width: '100%',
          background: 'transparent',
          border: 0,
          padding: 0,
          cursor: 'pointer',
          textAlign: 'left',
          gap: '8px',
          flexWrap: 'wrap',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '14.5px', fontWeight: 700, color: 'var(--navy)' }}>
          {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
          {title}
        </span>
        <Badge tone={meta.tone}>{meta.label}</Badge>
      </button>
      {open && <div style={{ marginTop: '12px' }} className="stack">{children}</div>}
    </Card>
  );
}

export function PastHistoryPanel({
  patient,
  data,
  version,
  updatedAt,
  updatedByName,
  catalog,
  examRegions = [],
  visitId,
  isVisitFinalized = false,
  reviewedAt,
  reviewedByName,
  conflictError = false,
  saveStatus = 'idle',
  showRevisionsButton = false,
  onChangeData,
  onReloadLatest,
  onMarkReviewed,
}: PastHistoryPanelProps) {
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({
    medical: true,
    surgical: true,
    injuries: false,
    drugs: true,
    allergies: true,
    family: false,
    personal: false,
    menstrual: false,
  });

  const patientAge = useMemo(() => {
    try {
      return getAge(patient.dateOfBirth);
    } catch {
      return 30;
    }
  }, [patient.dateOfBirth]);

  const defaultShowMenstrual = patient.gender === 'Female' && (patientAge ?? 30) >= 10;
  const [showMenstrualOverride, setShowMenstrualOverride] = useState(false);
  const menstrualVisible = defaultShowMenstrual || showMenstrualOverride || data.menstrual.status === 'has_entries';

  const [markingReview, setMarkingReview] = useState(false);

  // Surgical modal/form state
  const [showAddSurgery, setShowAddSurgery] = useState(false);
  const [surgOpSearch, setSurgOpSearch] = useState('');
  const [surgOpCode, setSurgOpCode] = useState('joint_replacement_knee');
  const [surgOpLabel, setSurgOpLabel] = useState('Joint replacement - knee');
  const [surgSite, setSurgSite] = useState('');
  const [surgSide, setSurgSide] = useState<SurgicalHistoryItem['side']>('Right');
  const [surgYear, setSurgYear] = useState('');
  const [surgImplant, setSurgImplant] = useState(false);
  const [surgImplantDetails, setSurgImplantDetails] = useState('');
  const [surgComplications, setSurgComplications] = useState('');
  const [surgNote, setSurgNote] = useState('');

  // Injury form state
  const [showAddInjury, setShowAddInjury] = useState(false);
  const [injSite, setInjSite] = useState('');
  const [injSide, setInjSide] = useState<PreviousInjuryItem['side']>('Right');
  const [injType, setInjType] = useState('fracture');
  const [injYear, setInjYear] = useState('');
  const [injTreatment, setInjTreatment] = useState<PreviousInjuryItem['treatment']>('cast');
  const [injHealed, setInjHealed] = useState<PreviousInjuryItem['healedWell']>('yes');
  const [injNote, setInjNote] = useState('');

  // Drug medicine search & add
  const [medName, setMedName] = useState('');
  const [medDose, setMedDose] = useState('');
  const [medSince, setMedSince] = useState('');
  const [medNote, setMedNote] = useState('');
  const [medSuggestions, setMedSuggestions] = useState<MedicineCatalogItem[]>([]);

  // Allergy add form
  const [allergyType, setAllergyType] = useState<AllergyEntry['allergyType']>('Drug');
  const [allergyCode, setAllergyCode] = useState('penicillin');
  const [allergySubstance, setAllergySubstance] = useState('');
  const [allergyReaction, setAllergyReaction] = useState('');
  const [allergySeverity, setAllergySeverity] = useState<'mild' | 'moderate' | 'severe' | ''>('');

  // Revisions modal
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [revisions, setRevisions] = useState<PastHistoryRevision[]>([]);
  const [loadingRevisions, setLoadingRevisions] = useState(false);

  useEffect(() => {
    if (DATA_MODE !== 'api' || medName.trim().length < 2) {
      setMedSuggestions([]);
      return;
    }
    let active = true;
    const t = window.setTimeout(() => {
      hospitalApi
        .listMedicines({ query: medName.trim(), activeOnly: true, pageSize: 8 })
        .then((res) => {
          if (active) setMedSuggestions(res.items || []);
        })
        .catch(() => {
          if (active) setMedSuggestions([]);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(t);
    };
  }, [medName]);

  const openRevisions = async () => {
    setRevisionsOpen(true);
    if (DATA_MODE !== 'api') return;
    setLoadingRevisions(true);
    try {
      const res = await hospitalApi.listPastHistoryRevisions(patient.id, { page: 1, pageSize: 30 });
      setRevisions(res.items || []);
    } catch {
      setRevisions([]);
    } finally {
      setLoadingRevisions(false);
    }
  };

  const toggleSection = (key: string) => {
    setOpenSections((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const medItems = catalog?.sections?.medical ?? [];
  const surgItems = catalog?.sections?.surgical ?? [];
  const injuryItems = catalog?.sections?.injury ?? [];
  const drugGroups = catalog?.sections?.drug_group ?? [];
  const allergyItems = catalog?.sections?.allergy ?? [];
  const drugQuickAllergies = allergyItems.filter((a) => a.config?.kind === 'drug_quick');
  const familyItems = catalog?.sections?.family ?? [];

  const filteredSurgCatalog = useMemo(() => {
    const q = surgOpSearch.trim().toLowerCase();
    if (!q) return surgItems;
    return surgItems.filter((s) => s.label.toLowerCase().includes(q));
  }, [surgItems, surgOpSearch]);

  const handleReviewClick = async () => {
    if (!onMarkReviewed) return;
    setMarkingReview(true);
    try {
      await onMarkReviewed();
    } finally {
      setMarkingReview(false);
    }
  };

  const renderReviewBar = () => (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '10px',
        padding: '10px 14px',
        borderRadius: '10px',
        background: reviewedAt ? '#F0FDFA' : '#FFFBEB',
        border: reviewedAt ? '1px solid #99F6E4' : '1px solid #FDE68A',
      }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          {reviewedAt ? (
            <Badge tone="success">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                <CheckCircle2 size={12} /> Reviewed for this visit
              </span>
            </Badge>
          ) : (
            <Badge tone="warn">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                <Clock size={12} /> Past history not reviewed
              </span>
            </Badge>
          )}
          <span style={{ fontSize: '12px', color: '#475569' }}>
            {saveStatus === 'saving'
              ? 'Saving...'
              : saveStatus === 'saved'
              ? 'Saved'
              : saveStatus === 'error'
              ? 'Save error'
              : `v${version}`}
          </span>
        </div>
        <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
          {updatedAt
            ? `Last updated by ${updatedByName || 'Doctor'} on ${dateLabel(updatedAt, 'd MMM yyyy, h:mm a')}`
            : 'No past history recorded yet'}
          {reviewedAt ? ` · Reviewed by ${reviewedByName || 'Doctor'}` : ''}
        </span>
      </div>

      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
        {showRevisionsButton && (
          <Button type="button" size="small" variant="secondary" onClick={openRevisions} icon={<History size={14} />}>
            View change history
          </Button>
        )}
        {visitId && !isVisitFinalized && onMarkReviewed && (
          <Button
            type="button"
            size="small"
            onClick={handleReviewClick}
            disabled={markingReview}
            icon={<CheckCircle2 size={14} />}
          >
            {markingReview ? 'Saving...' : 'Mark as reviewed for this visit'}
          </Button>
        )}
      </div>
    </div>
  );

  return (
    <div className="stack" style={{ gap: '14px' }}>
      {conflictError && (
        <div
          role="alert"
          style={{
            padding: '10px 14px',
            borderRadius: '8px',
            background: '#FEF2F2',
            border: '1px solid #FECACA',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '8px',
            flexWrap: 'wrap',
          }}
        >
          <span style={{ fontSize: '13px', color: '#991B1B', fontWeight: 600 }}>
            Past history was updated in another session. Reload the latest version before editing.
          </span>
          {onReloadLatest && (
            <Button type="button" size="small" variant="secondary" onClick={onReloadLatest} icon={<RefreshCw size={13} />}>
              Reload latest
            </Button>
          )}
        </div>
      )}

      {renderReviewBar()}

      {/* 1. Medical history */}
      <SectionShell
        title="1. Medical history"
        status={data.medical.status}
        open={openSections.medical}
        onToggle={() => toggleSection('medical')}
      >
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            disabled={isVisitFinalized}
            checked={data.medical.status === 'none'}
            onChange={(e) => {
              const checked = e.target.checked;
              onChangeData({
                ...data,
                medical: {
                  ...data.medical,
                  status: checked ? 'none' : data.medical.items.length ? 'has_entries' : 'not_asked',
                  items: checked ? [] : data.medical.items,
                },
              });
            }}
          />
          None / not applicable
        </label>

        {data.medical.status !== 'none' && (
          <div className="stack" style={{ gap: '8px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: '8px' }}>
              {medItems.map((cat) => {
                const existing = data.medical.items.find((i) => i.code === cat.code);
                const ticked = Boolean(existing);
                return (
                  <label
                    key={cat.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      border: ticked ? '1.5px solid #0EA5B0' : '1px solid #CBD5E1',
                      background: ticked ? '#F0FDFA' : '#FFFFFF',
                      fontSize: '13px',
                      cursor: isVisitFinalized ? 'default' : 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      disabled={isVisitFinalized}
                      checked={ticked}
                      onChange={(e) => {
                        const nextItems: MedicalHistoryItem[] = e.target.checked
                          ? [...data.medical.items, { code: cat.code, label: cat.label }]
                          : data.medical.items.filter((i) => i.code !== cat.code);
                        onChangeData({
                          ...data,
                          medical: {
                            ...data.medical,
                            items: nextItems,
                            status: nextItems.length ? 'has_entries' : data.medical.notes.trim() ? 'has_entries' : 'not_asked',
                          },
                        });
                      }}
                    />
                    <span>{cat.label}</span>
                  </label>
                );
              })}
            </div>

            {data.medical.items.map((item) => (
              <div
                key={item.code}
                style={{
                  padding: '10px 12px',
                  borderRadius: '8px',
                  background: '#F8FAFC',
                  border: '1px solid #E2E8F0',
                }}
              >
                <strong style={{ fontSize: '13px', color: 'var(--navy)', display: 'block', marginBottom: '6px' }}>
                  {item.label} details
                </strong>
                {item.code === 'other' && (
                  <input
                    className="control"
                    disabled={isVisitFinalized}
                    placeholder="Specify other medical condition..."
                    value={item.otherText ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      onChangeData({
                        ...data,
                        medical: {
                          ...data.medical,
                          items: data.medical.items.map((x) => (x.code === item.code ? { ...x, otherText: val } : x)),
                        },
                      });
                    }}
                    style={{ marginBottom: '8px' }}
                  />
                )}
                <div className="form-grid three">
                  <input
                    className="control"
                    disabled={isVisitFinalized}
                    placeholder="Since (e.g. 2018 or 5 yrs)"
                    value={item.since ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      onChangeData({
                        ...data,
                        medical: {
                          ...data.medical,
                          items: data.medical.items.map((x) => (x.code === item.code ? { ...x, since: val } : x)),
                        },
                      });
                    }}
                  />
                  <select
                    className="control"
                    disabled={isVisitFinalized}
                    value={item.underTreatment === true ? 'yes' : item.underTreatment === false ? 'no' : ''}
                    onChange={(e) => {
                      const v = e.target.value;
                      onChangeData({
                        ...data,
                        medical: {
                          ...data.medical,
                          items: data.medical.items.map((x) =>
                            x.code === item.code ? { ...x, underTreatment: v === '' ? null : v === 'yes' } : x
                          ),
                        },
                      });
                    }}
                  >
                    <option value="">Under treatment?</option>
                    <option value="yes">Under treatment: Yes</option>
                    <option value="no">Under treatment: No</option>
                  </select>
                  <select
                    className="control"
                    disabled={isVisitFinalized}
                    value={item.controlled ?? ''}
                    onChange={(e) => {
                      const val = (e.target.value || null) as MedicalHistoryItem['controlled'];
                      onChangeData({
                        ...data,
                        medical: {
                          ...data.medical,
                          items: data.medical.items.map((x) => (x.code === item.code ? { ...x, controlled: val } : x)),
                        },
                      });
                    }}
                  >
                    <option value="">Controlled?</option>
                    <option value="yes">Controlled: Yes</option>
                    <option value="no">Controlled: No</option>
                    <option value="unknown">Controlled: Unknown</option>
                  </select>
                </div>
              </div>
            ))}
          </div>
        )}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Additional medical history notes..."
          value={data.medical.notes}
          onChange={(e) => {
            const notes = e.target.value;
            const nextStatus: PastHistorySectionStatus =
              data.medical.status === 'none'
                ? 'none'
                : data.medical.items.length || notes.trim()
                ? 'has_entries'
                : 'not_asked';
            onChangeData({ ...data, medical: { ...data.medical, notes, status: nextStatus } });
          }}
        />
      </SectionShell>

      {/* 2. Surgical history */}
      <SectionShell
        title="2. Surgical history"
        status={data.surgical.status}
        open={openSections.surgical}
        onToggle={() => toggleSection('surgical')}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
            <input
              type="checkbox"
              disabled={isVisitFinalized}
              checked={data.surgical.status === 'none'}
              onChange={(e) => {
                const checked = e.target.checked;
                onChangeData({
                  ...data,
                  surgical: {
                    ...data.surgical,
                    status: checked ? 'none' : data.surgical.items.length ? 'has_entries' : 'not_asked',
                    items: checked ? [] : data.surgical.items,
                  },
                });
              }}
            />
            None / not applicable
          </label>
          {!isVisitFinalized && data.surgical.status !== 'none' && (
            <Button type="button" size="small" variant="secondary" onClick={() => setShowAddSurgery((v) => !v)} icon={<Plus size={14} />}>
              Add operation
            </Button>
          )}
        </div>

        {showAddSurgery && !isVisitFinalized && data.surgical.status !== 'none' && (
          <div style={{ padding: '12px', borderRadius: '8px', background: '#F8FAFC', border: '1px solid #CBD5E1' }} className="stack">
            <div className="form-grid two">
              <div className="field">
                <label>Search / choose operation</label>
                <input
                  className="control"
                  placeholder="Filter operations or type custom..."
                  value={surgOpSearch}
                  onChange={(e) => {
                    setSurgOpSearch(e.target.value);
                    if (e.target.value.trim()) {
                      setSurgOpCode('other');
                      setSurgOpLabel(e.target.value.trim());
                    }
                  }}
                />
                <select
                  className="control"
                  value={surgOpCode}
                  onChange={(e) => {
                    const found = surgItems.find((s) => s.code === e.target.value);
                    setSurgOpCode(e.target.value);
                    setSurgOpLabel(found?.label || surgOpSearch || 'Other');
                    if (found?.config?.orthopaedicImplant) setSurgImplant(true);
                  }}
                  style={{ marginTop: '6px' }}
                >
                  {filteredSurgCatalog.map((s) => (
                    <option key={s.id} value={s.code}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Site / Side / Year</label>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 110px 90px', gap: '6px' }}>
                  <input className="control" placeholder="Site (e.g. Knee)" value={surgSite} onChange={(e) => setSurgSite(e.target.value)} />
                  <select className="control" value={surgSide} onChange={(e) => setSurgSide(e.target.value as SurgicalHistoryItem['side'])}>
                    <option value="Right">Right</option>
                    <option value="Left">Left</option>
                    <option value="Both">Both</option>
                    <option value="Not applicable">N/A</option>
                  </select>
                  <input className="control" placeholder="Year" value={surgYear} onChange={(e) => setSurgYear(e.target.value)} />
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', alignItems: 'center' }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
                <input type="checkbox" checked={surgImplant} onChange={(e) => setSurgImplant(e.target.checked)} />
                Orthopaedic implant present
              </label>
              {surgImplant && (
                <input
                  className="control"
                  placeholder="Implant details (e.g. Titanium plate, cemented TKR)"
                  value={surgImplantDetails}
                  onChange={(e) => setSurgImplantDetails(e.target.value)}
                  style={{ flex: 1, minWidth: '200px' }}
                />
              )}
            </div>

            <div className="form-grid two">
              <input className="control" placeholder="Complications (optional)" value={surgComplications} onChange={(e) => setSurgComplications(e.target.value)} />
              <input className="control" placeholder="Note (optional)" value={surgNote} onChange={(e) => setSurgNote(e.target.value)} />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <Button type="button" size="small" variant="ghost" onClick={() => setShowAddSurgery(false)}>
                Cancel
              </Button>
              <Button
                type="button"
                size="small"
                onClick={() => {
                  const newItem: SurgicalHistoryItem = {
                    id: `PHI-${Date.now().toString(36)}`,
                    operationCode: surgOpCode,
                    operationLabel: surgOpLabel.trim() || 'Operation',
                    site: surgSite.trim(),
                    side: surgSide,
                    year: surgYear.trim() || null,
                    implantPresent: surgImplant,
                    implantDetails: surgImplantDetails.trim() || null,
                    complications: surgComplications.trim() || null,
                    note: surgNote.trim() || null,
                  };
                  onChangeData({
                    ...data,
                    surgical: { ...data.surgical, status: 'has_entries', items: [...data.surgical.items, newItem] },
                  });
                  setSurgSite('');
                  setSurgYear('');
                  setSurgImplant(false);
                  setSurgImplantDetails('');
                  setSurgComplications('');
                  setSurgNote('');
                  setShowAddSurgery(false);
                }}
              >
                Save operation
              </Button>
            </div>
          </div>
        )}

        {data.surgical.items.map((item) => (
          <div
            key={item.id}
            style={{
              padding: '10px 12px',
              borderRadius: '8px',
              border: item.implantPresent ? '1.5px solid #F59E0B' : '1px solid #E2E8F0',
              background: item.implantPresent ? '#FFFBEB' : '#FFFFFF',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '8px',
              flexWrap: 'wrap',
            }}
          >
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>
                  {item.operationLabel}
                  {item.site ? ` — ${item.side !== 'Not applicable' ? `${item.side} ` : ''}${item.site}` : ''}
                </strong>
                {item.year && <Badge tone="neutral">{item.year}</Badge>}
                {item.implantPresent && <Badge tone="warn">Implant present</Badge>}
              </div>
              {item.implantDetails && <div style={{ fontSize: '12px', color: '#92400E' }}>Implant: {item.implantDetails}</div>}
              {item.note && <div style={{ fontSize: '12px', color: 'var(--muted)' }}>{item.note}</div>}
            </div>
            {!isVisitFinalized && (
              <Button
                type="button"
                size="small"
                variant="ghost"
                onClick={() => {
                  const next = data.surgical.items.filter((x) => x.id !== item.id);
                  onChangeData({
                    ...data,
                    surgical: {
                      ...data.surgical,
                      items: next,
                      status: next.length || data.surgical.notes.trim() ? 'has_entries' : 'not_asked',
                    },
                  });
                }}
                icon={<Trash2 size={13} />}
              >
                Remove
              </Button>
            )}
          </div>
        ))}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Additional surgical history notes..."
          value={data.surgical.notes}
          onChange={(e) => {
            const notes = e.target.value;
            const nextStatus: PastHistorySectionStatus =
              data.surgical.status === 'none'
                ? 'none'
                : data.surgical.items.length || notes.trim()
                ? 'has_entries'
                : 'not_asked';
            onChangeData({ ...data, surgical: { ...data.surgical, notes, status: nextStatus } });
          }}
        />
      </SectionShell>

      {/* 3. Previous injuries and fractures */}
      <SectionShell
        title="3. Previous injuries and fractures"
        status={data.injuries.status}
        open={openSections.injuries}
        onToggle={() => toggleSection('injuries')}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
            <input
              type="checkbox"
              disabled={isVisitFinalized}
              checked={data.injuries.status === 'none'}
              onChange={(e) => {
                const checked = e.target.checked;
                onChangeData({
                  ...data,
                  injuries: {
                    ...data.injuries,
                    status: checked ? 'none' : data.injuries.items.length ? 'has_entries' : 'not_asked',
                    items: checked ? [] : data.injuries.items,
                  },
                });
              }}
            />
            None / not applicable
          </label>
          {!isVisitFinalized && data.injuries.status !== 'none' && (
            <Button type="button" size="small" variant="secondary" onClick={() => setShowAddInjury((v) => !v)} icon={<Plus size={14} />}>
              Add injury
            </Button>
          )}
        </div>

        {showAddInjury && !isVisitFinalized && data.injuries.status !== 'none' && (
          <div style={{ padding: '12px', borderRadius: '8px', background: '#F8FAFC', border: '1px solid #CBD5E1' }} className="stack">
            <div className="form-grid three">
              <div>
                <input
                  className="control"
                  list="ph-injury-sites"
                  placeholder="Site (e.g. Wrist, Knee)"
                  value={injSite}
                  onChange={(e) => setInjSite(e.target.value)}
                />
                <datalist id="ph-injury-sites">
                  {examRegions.map((r) => (
                    <option key={r.id} value={r.label} />
                  ))}
                </datalist>
              </div>
              <select className="control" value={injSide} onChange={(e) => setInjSide(e.target.value as PreviousInjuryItem['side'])}>
                <option value="Right">Right</option>
                <option value="Left">Left</option>
                <option value="Both">Both</option>
                <option value="Not applicable">Not applicable</option>
              </select>
              <select className="control" value={injType} onChange={(e) => setInjType(e.target.value)}>
                {(injuryItems.length ? injuryItems : [{ id: '1', code: 'fracture', label: 'Fracture' }]).map((t) => (
                  <option key={t.id} value={t.code}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-grid three">
              <input className="control" placeholder="Year (e.g. 2021)" value={injYear} onChange={(e) => setInjYear(e.target.value)} />
              <select className="control" value={injTreatment} onChange={(e) => setInjTreatment(e.target.value as PreviousInjuryItem['treatment'])}>
                <option value="cast">Treatment: Cast</option>
                <option value="surgery">Treatment: Surgery</option>
                <option value="physiotherapy">Treatment: Physiotherapy</option>
                <option value="none">Treatment: None</option>
                <option value="other">Treatment: Other</option>
              </select>
              <select className="control" value={injHealed} onChange={(e) => setInjHealed(e.target.value as PreviousInjuryItem['healedWell'])}>
                <option value="yes">Healed well: Yes</option>
                <option value="no">Healed well: No</option>
                <option value="unknown">Healed well: Unknown</option>
              </select>
            </div>
            <input className="control" placeholder="Note (optional)" value={injNote} onChange={(e) => setInjNote(e.target.value)} />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <Button type="button" size="small" variant="ghost" onClick={() => setShowAddInjury(false)}>
                Cancel
              </Button>
              <Button
                type="button"
                size="small"
                disabled={!injSite.trim()}
                onClick={() => {
                  const typeLabel = injuryItems.find((t) => t.code === injType)?.label || injType;
                  const nextItem: PreviousInjuryItem = {
                    id: `PHI-${Date.now().toString(36)}`,
                    site: injSite.trim(),
                    side: injSide,
                    injuryType: injType,
                    injuryTypeLabel: typeLabel,
                    year: injYear.trim() || null,
                    treatment: injTreatment,
                    healedWell: injHealed,
                    note: injNote.trim() || null,
                  };
                  onChangeData({
                    ...data,
                    injuries: { ...data.injuries, status: 'has_entries', items: [...data.injuries.items, nextItem] },
                  });
                  setInjSite('');
                  setInjYear('');
                  setInjNote('');
                  setShowAddInjury(false);
                }}
              >
                Save injury
              </Button>
            </div>
          </div>
        )}

        {data.injuries.items.map((item) => (
          <div
            key={item.id}
            style={{
              padding: '8px 12px',
              borderRadius: '8px',
              border: '1px solid #E2E8F0',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '8px',
              flexWrap: 'wrap',
            }}
          >
            <div>
              <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>
                {item.injuryTypeLabel}: {item.side !== 'Not applicable' ? `${item.side} ` : ''}{item.site}
              </strong>
              <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
                {item.year ? `${item.year} · ` : ''}Treatment: {item.treatment} · Healed well: {item.healedWell}
                {item.note ? ` · ${item.note}` : ''}
              </div>
            </div>
            {!isVisitFinalized && (
              <Button
                type="button"
                size="small"
                variant="ghost"
                onClick={() => {
                  const next = data.injuries.items.filter((x) => x.id !== item.id);
                  onChangeData({
                    ...data,
                    injuries: {
                      ...data.injuries,
                      items: next,
                      status: next.length || data.injuries.notes.trim() ? 'has_entries' : 'not_asked',
                    },
                  });
                }}
                icon={<Trash2 size={13} />}
              >
                Remove
              </Button>
            )}
          </div>
        ))}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Additional injury / fracture notes..."
          value={data.injuries.notes}
          onChange={(e) => {
            const notes = e.target.value;
            const nextStatus: PastHistorySectionStatus =
              data.injuries.status === 'none'
                ? 'none'
                : data.injuries.items.length || notes.trim()
                ? 'has_entries'
                : 'not_asked';
            onChangeData({ ...data, injuries: { ...data.injuries, notes, status: nextStatus } });
          }}
        />
      </SectionShell>

      {/* 4. Drug history (current medications) */}
      <SectionShell
        title="4. Drug history (current medications)"
        status={data.drugs.status}
        open={openSections.drugs}
        onToggle={() => toggleSection('drugs')}
      >
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            disabled={isVisitFinalized}
            checked={data.drugs.status === 'none'}
            onChange={(e) => {
              const checked = e.target.checked;
              onChangeData({
                ...data,
                drugs: {
                  ...data.drugs,
                  status: checked ? 'none' : (data.drugs.items.length || data.drugs.medicines.length) ? 'has_entries' : 'not_asked',
                  items: checked ? [] : data.drugs.items,
                  medicines: checked ? [] : data.drugs.medicines,
                },
              });
            }}
          />
          None / not applicable
        </label>

        {data.drugs.status !== 'none' && (
          <div className="stack" style={{ gap: '10px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '8px' }}>
              {drugGroups.map((grp) => {
                const ticked = data.drugs.items.some((i) => i.code === grp.code);
                const isHighlight = Boolean(grp.config?.highlight);
                return (
                  <label
                    key={grp.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      border: ticked
                        ? isHighlight
                          ? '1.5px solid #D97706'
                          : '1.5px solid #0EA5B0'
                        : isHighlight
                        ? '1px solid #FDE68A'
                        : '1px solid #CBD5E1',
                      background: ticked
                        ? isHighlight
                          ? '#FFFBEB'
                          : '#F0FDFA'
                        : isHighlight
                        ? '#FFFDF5'
                        : '#FFFFFF',
                      fontSize: '12.5px',
                      cursor: isVisitFinalized ? 'default' : 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      disabled={isVisitFinalized}
                      checked={ticked}
                      onChange={(e) => {
                        const nextItems = e.target.checked
                          ? [...data.drugs.items, { code: grp.code, label: grp.label }]
                          : data.drugs.items.filter((i) => i.code !== grp.code);
                        onChangeData({
                          ...data,
                          drugs: {
                            ...data.drugs,
                            items: nextItems,
                            status:
                              nextItems.length || data.drugs.medicines.length || data.drugs.notes.trim()
                                ? 'has_entries'
                                : 'not_asked',
                          },
                        });
                      }}
                    />
                    <span style={{ fontWeight: isHighlight ? 600 : 400 }}>{grp.label}</span>
                  </label>
                );
              })}
            </div>

            {!isVisitFinalized && (
              <div style={{ padding: '10px', borderRadius: '8px', background: '#F8FAFC', border: '1px solid #E2E8F0' }} className="stack">
                <strong style={{ fontSize: '12.5px', color: 'var(--navy)' }}>Add specific current medicine</strong>
                <div className="form-grid four">
                  <div style={{ position: 'relative' }}>
                    <input
                      className="control"
                      placeholder="Medicine name..."
                      value={medName}
                      onChange={(e) => setMedName(e.target.value)}
                    />
                    {medSuggestions.length > 0 && (
                      <div
                        style={{
                          position: 'absolute',
                          zIndex: 10,
                          top: '100%',
                          left: 0,
                          right: 0,
                          background: '#FFFFFF',
                          border: '1px solid #CBD5E1',
                          borderRadius: '6px',
                          maxHeight: '140px',
                          overflowY: 'auto',
                        }}
                      >
                        {medSuggestions.map((m) => (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => {
                              setMedName(m.name);
                              setMedDose(m.defaultDosage || m.strength || '');
                              setMedSuggestions([]);
                            }}
                            style={{
                              display: 'block',
                              width: '100%',
                              textAlign: 'left',
                              padding: '6px 8px',
                              border: 0,
                              background: 'transparent',
                              cursor: 'pointer',
                              fontSize: '12px',
                            }}
                          >
                            {m.name} {m.strength}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <input className="control" placeholder="Dose (e.g. 75mg OD)" value={medDose} onChange={(e) => setMedDose(e.target.value)} />
                  <input className="control" placeholder="Since" value={medSince} onChange={(e) => setMedSince(e.target.value)} />
                  <Button
                    type="button"
                    size="small"
                    disabled={!medName.trim()}
                    onClick={() => {
                      const entry: CurrentMedicineEntry = {
                        id: `PHI-${Date.now().toString(36)}`,
                        name: medName.trim(),
                        dose: medDose.trim() || null,
                        since: medSince.trim() || null,
                        note: medNote.trim() || null,
                      };
                      onChangeData({
                        ...data,
                        drugs: {
                          ...data.drugs,
                          status: 'has_entries',
                          medicines: [...data.drugs.medicines, entry],
                        },
                      });
                      setMedName('');
                      setMedDose('');
                      setMedSince('');
                      setMedNote('');
                    }}
                    icon={<Plus size={13} />}
                  >
                    Add medicine
                  </Button>
                </div>
              </div>
            )}

            {data.drugs.medicines.map((m) => (
              <div
                key={m.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '6px 10px',
                  borderRadius: '6px',
                  border: '1px solid #E2E8F0',
                }}
              >
                <span style={{ fontSize: '13px' }}>
                  <strong>{m.name}</strong> {m.dose ? `(${m.dose})` : ''} {m.since ? `· since ${m.since}` : ''}
                </span>
                {!isVisitFinalized && (
                  <Button
                    type="button"
                    size="small"
                    variant="ghost"
                    onClick={() => {
                      const nextMeds = data.drugs.medicines.filter((x) => x.id !== m.id);
                      onChangeData({
                        ...data,
                        drugs: {
                          ...data.drugs,
                          medicines: nextMeds,
                          status:
                            data.drugs.items.length || nextMeds.length || data.drugs.notes.trim()
                              ? 'has_entries'
                              : 'not_asked',
                        },
                      });
                    }}
                    icon={<Trash2 size={13} />}
                  >
                    Remove
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Additional drug history notes..."
          value={data.drugs.notes}
          onChange={(e) => {
            const notes = e.target.value;
            const nextStatus: PastHistorySectionStatus =
              data.drugs.status === 'none'
                ? 'none'
                : data.drugs.items.length || data.drugs.medicines.length || notes.trim()
                ? 'has_entries'
                : 'not_asked';
            onChangeData({ ...data, drugs: { ...data.drugs, notes, status: nextStatus } });
          }}
        />
      </SectionShell>

      {/* 5. Allergies */}
      <SectionShell
        title="5. Allergies"
        status={data.allergies.status}
        open={openSections.allergies}
        onToggle={() => toggleSection('allergies')}
      >
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            disabled={isVisitFinalized}
            checked={data.allergies.noKnownAllergies}
            onChange={(e) => {
              const checked = e.target.checked;
              onChangeData({
                ...data,
                allergies: {
                  ...data.allergies,
                  noKnownAllergies: checked,
                  status: checked ? 'none' : data.allergies.items.length ? 'has_entries' : 'not_asked',
                  items: checked ? [] : data.allergies.items,
                },
              });
            }}
          />
          No known allergies (NKDA)
        </label>

        {!data.allergies.noKnownAllergies && !isVisitFinalized && (
          <div style={{ padding: '12px', borderRadius: '8px', background: '#FEF2F2', border: '1px solid #FECACA' }} className="stack">
            <strong style={{ fontSize: '12.5px', color: '#991B1B', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
              <ShieldAlert size={14} /> Add allergy
            </strong>
            <div className="form-grid three">
              <select
                className="control"
                value={allergyType}
                onChange={(e) => setAllergyType(e.target.value as AllergyEntry['allergyType'])}
              >
                <option value="Drug">Drug</option>
                <option value="Latex">Latex</option>
                <option value="Adhesive / plaster">Adhesive / plaster</option>
                <option value="Food">Food</option>
                <option value="Other">Other</option>
              </select>

              {allergyType === 'Drug' ? (
                <select
                  className="control"
                  value={allergyCode}
                  onChange={(e) => {
                    setAllergyCode(e.target.value);
                    const found = drugQuickAllergies.find((a) => a.code === e.target.value);
                    if (found && found.code !== 'other_drug') {
                      setAllergySubstance(found.label);
                    } else {
                      setAllergySubstance('');
                    }
                  }}
                >
                  {drugQuickAllergies.map((a) => (
                    <option key={a.id} value={a.code}>
                      {a.label}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  className="control"
                  placeholder="Substance / allergen..."
                  value={allergySubstance}
                  onChange={(e) => setAllergySubstance(e.target.value)}
                />
              )}

              {(allergyType === 'Drug' && allergyCode === 'other_drug') && (
                <input
                  className="control"
                  placeholder="Specify drug name..."
                  value={allergySubstance}
                  onChange={(e) => setAllergySubstance(e.target.value)}
                />
              )}
            </div>

            <div className="form-grid three">
              <input
                className="control"
                placeholder="Reaction (e.g. rash, anaphylaxis)"
                value={allergyReaction}
                onChange={(e) => setAllergyReaction(e.target.value)}
              />
              <select
                className="control"
                value={allergySeverity}
                onChange={(e) => setAllergySeverity(e.target.value as 'mild' | 'moderate' | 'severe' | '')}
              >
                <option value="">Severity (optional)</option>
                <option value="mild">Mild</option>
                <option value="moderate">Moderate</option>
                <option value="severe">Severe</option>
              </select>
              <Button
                type="button"
                size="small"
                onClick={() => {
                  const quickLabel =
                    allergyType === 'Drug' && allergyCode !== 'other_drug'
                      ? drugQuickAllergies.find((a) => a.code === allergyCode)?.label || allergyCode
                      : allergySubstance.trim();
                  if (!quickLabel) return;
                  const entry: AllergyEntry = {
                    id: `PHI-${Date.now().toString(36)}`,
                    allergyType,
                    substance: quickLabel,
                    code: allergyType === 'Drug' ? allergyCode : null,
                    reaction: allergyReaction.trim() || null,
                    severity: allergySeverity || null,
                  };
                  onChangeData({
                    ...data,
                    allergies: {
                      ...data.allergies,
                      noKnownAllergies: false,
                      status: 'has_entries',
                      items: [...data.allergies.items, entry],
                    },
                  });
                  setAllergySubstance('');
                  setAllergyReaction('');
                  setAllergySeverity('');
                }}
                icon={<Plus size={13} />}
              >
                Add allergy
              </Button>
            </div>
          </div>
        )}

        {data.allergies.items.map((item) => (
          <div
            key={item.id}
            style={{
              padding: '8px 12px',
              borderRadius: '8px',
              border: '1.5px solid #FCA5A5',
              background: '#FFFBFB',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '8px',
              flexWrap: 'wrap',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <AlertTriangle size={14} color="#B91C1C" />
              <strong style={{ fontSize: '13px', color: '#991B1B' }}>
                {item.allergyType}: {item.substance}
              </strong>
              {item.reaction && <Badge tone="danger">{item.reaction}</Badge>}
              {item.severity && <Badge tone="warn">{item.severity}</Badge>}
            </div>
            {!isVisitFinalized && (
              <Button
                type="button"
                size="small"
                variant="ghost"
                onClick={() => {
                  const next = data.allergies.items.filter((x) => x.id !== item.id);
                  onChangeData({
                    ...data,
                    allergies: {
                      ...data.allergies,
                      items: next,
                      status: next.length || data.allergies.notes.trim() ? 'has_entries' : 'not_asked',
                    },
                  });
                }}
                icon={<Trash2 size={13} />}
              >
                Remove
              </Button>
            )}
          </div>
        ))}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Additional allergy notes..."
          value={data.allergies.notes}
          onChange={(e) => {
            const notes = e.target.value;
            const nextStatus: PastHistorySectionStatus = data.allergies.noKnownAllergies
              ? 'none'
              : data.allergies.items.length || notes.trim()
              ? 'has_entries'
              : 'not_asked';
            onChangeData({ ...data, allergies: { ...data.allergies, notes, status: nextStatus } });
          }}
        />
      </SectionShell>

      {/* 6. Family history */}
      <SectionShell
        title="6. Family history"
        status={data.family.status}
        open={openSections.family}
        onToggle={() => toggleSection('family')}
      >
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            disabled={isVisitFinalized}
            checked={data.family.status === 'none'}
            onChange={(e) => {
              const checked = e.target.checked;
              onChangeData({
                ...data,
                family: {
                  ...data.family,
                  status: checked ? 'none' : data.family.items.length ? 'has_entries' : 'not_asked',
                  items: checked ? [] : data.family.items,
                },
              });
            }}
          />
          None / not applicable
        </label>

        {data.family.status !== 'none' && (
          <div className="stack" style={{ gap: '8px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: '8px' }}>
              {familyItems.map((cat) => {
                const ticked = data.family.items.some((i) => i.code === cat.code);
                return (
                  <label
                    key={cat.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      border: ticked ? '1.5px solid #0EA5B0' : '1px solid #CBD5E1',
                      background: ticked ? '#F0FDFA' : '#FFFFFF',
                      fontSize: '13px',
                      cursor: isVisitFinalized ? 'default' : 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      disabled={isVisitFinalized}
                      checked={ticked}
                      onChange={(e) => {
                        const nextItems = e.target.checked
                          ? [...data.family.items, { code: cat.code, label: cat.label }]
                          : data.family.items.filter((i) => i.code !== cat.code);
                        onChangeData({
                          ...data,
                          family: {
                            ...data.family,
                            items: nextItems,
                            status: nextItems.length || data.family.notes.trim() ? 'has_entries' : 'not_asked',
                          },
                        });
                      }}
                    />
                    <span>{cat.label}</span>
                  </label>
                );
              })}
            </div>

            {data.family.items.map((item) => (
              <div key={item.code} className="form-grid two" style={{ alignItems: 'center' }}>
                <span style={{ fontSize: '13px', fontWeight: 600 }}>{item.label}:</span>
                <div style={{ display: 'flex', gap: '6px' }}>
                  {item.code === 'other' && (
                    <input
                      className="control"
                      disabled={isVisitFinalized}
                      placeholder="Specify condition..."
                      value={item.otherText ?? ''}
                      onChange={(e) => {
                        const val = e.target.value;
                        onChangeData({
                          ...data,
                          family: {
                            ...data.family,
                            items: data.family.items.map((x) => (x.code === item.code ? { ...x, otherText: val } : x)),
                          },
                        });
                      }}
                    />
                  )}
                  <select
                    className="control"
                    disabled={isVisitFinalized}
                    value={item.who ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      onChangeData({
                        ...data,
                        family: {
                          ...data.family,
                          items: data.family.items.map((x) => (x.code === item.code ? { ...x, who: val } : x)),
                        },
                      });
                    }}
                  >
                    <option value="">Who? (optional)</option>
                    <option value="Father">Father</option>
                    <option value="Mother">Mother</option>
                    <option value="Sibling">Sibling</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
              </div>
            ))}
          </div>
        )}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Additional family history notes..."
          value={data.family.notes}
          onChange={(e) => {
            const notes = e.target.value;
            const nextStatus: PastHistorySectionStatus =
              data.family.status === 'none'
                ? 'none'
                : data.family.items.length || notes.trim()
                ? 'has_entries'
                : 'not_asked';
            onChangeData({ ...data, family: { ...data.family, notes, status: nextStatus } });
          }}
        />
      </SectionShell>

      {/* 7. Personal and social history */}
      <SectionShell
        title="7. Personal and social history"
        status={data.personal.status}
        open={openSections.personal}
        onToggle={() => toggleSection('personal')}
      >
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            disabled={isVisitFinalized}
            checked={data.personal.status === 'none'}
            onChange={(e) => {
              const checked = e.target.checked;
              onChangeData({
                ...data,
                personal: {
                  ...data.personal,
                  status: checked ? 'none' : 'not_asked',
                },
              });
            }}
          />
          None / not applicable
        </label>

        {data.personal.status !== 'none' && (
          <div className="stack" style={{ gap: '10px' }}>
            <div className="form-grid two">
              <div className="field">
                <label htmlFor="ph-occupation">Occupation</label>
                <input
                  id="ph-occupation"
                  className="control"
                  disabled={isVisitFinalized}
                  placeholder="e.g. Teacher, Farmer, Software engineer"
                  value={data.personal.occupation ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      personal: { ...data.personal, occupation: e.target.value, status: 'has_entries' },
                    })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="ph-hand">Dominant hand</label>
                <select
                  id="ph-hand"
                  className="control"
                  disabled={isVisitFinalized}
                  value={data.personal.dominantHand ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      personal: {
                        ...data.personal,
                        dominantHand: e.target.value as PastHistoryData['personal']['dominantHand'],
                        status: 'has_entries',
                      },
                    })
                  }
                >
                  <option value="">Not specified</option>
                  <option value="Right">Right</option>
                  <option value="Left">Left</option>
                  <option value="Ambidextrous">Ambidextrous</option>
                </select>
              </div>
            </div>

            <div className="form-grid three">
              <div className="field">
                <label htmlFor="ph-smoking">Smoking</label>
                <select
                  id="ph-smoking"
                  className="control"
                  disabled={isVisitFinalized}
                  value={data.personal.smoking ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      personal: {
                        ...data.personal,
                        smoking: e.target.value as PastHistoryData['personal']['smoking'],
                        status: 'has_entries',
                      },
                    })
                  }
                >
                  <option value="">Not specified</option>
                  <option value="Never">Never</option>
                  <option value="Former">Former</option>
                  <option value="Current">Current</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="ph-alcohol">Alcohol</label>
                <select
                  id="ph-alcohol"
                  className="control"
                  disabled={isVisitFinalized}
                  value={data.personal.alcohol ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      personal: {
                        ...data.personal,
                        alcohol: e.target.value as PastHistoryData['personal']['alcohol'],
                        status: 'has_entries',
                      },
                    })
                  }
                >
                  <option value="">Not specified</option>
                  <option value="None">None</option>
                  <option value="Occasional">Occasional</option>
                  <option value="Regular">Regular</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="ph-activity">Physical activity</label>
                <select
                  id="ph-activity"
                  className="control"
                  disabled={isVisitFinalized}
                  value={data.personal.physicalActivity ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      personal: {
                        ...data.personal,
                        physicalActivity: e.target.value as PastHistoryData['personal']['physicalActivity'],
                        status: 'has_entries',
                      },
                    })
                  }
                >
                  <option value="">Not specified</option>
                  <option value="Sedentary">Sedentary</option>
                  <option value="Light">Light</option>
                  <option value="Moderate">Moderate</option>
                  <option value="Heavy">Heavy</option>
                  <option value="Sports person">Sports person</option>
                </select>
              </div>
            </div>

            {(data.personal.smoking === 'Former' || data.personal.smoking === 'Current') && (
              <input
                className="control"
                disabled={isVisitFinalized}
                placeholder="Smoking duration or amount (optional)"
                value={data.personal.smokingDetails ?? ''}
                onChange={(e) =>
                  onChangeData({
                    ...data,
                    personal: { ...data.personal, smokingDetails: e.target.value, status: 'has_entries' },
                  })
                }
              />
            )}
            {data.personal.physicalActivity === 'Sports person' && (
              <input
                className="control"
                disabled={isVisitFinalized}
                placeholder="Sport name (optional)"
                value={data.personal.sportName ?? ''}
                onChange={(e) =>
                  onChangeData({
                    ...data,
                    personal: { ...data.personal, sportName: e.target.value, status: 'has_entries' },
                  })
                }
              />
            )}
          </div>
        )}

        <textarea
          className="control textarea"
          rows={2}
          maxLength={1000}
          disabled={isVisitFinalized}
          placeholder="Diet or other personal/social notes..."
          value={data.personal.notes}
          onChange={(e) =>
            onChangeData({
              ...data,
              personal: {
                ...data.personal,
                notes: e.target.value,
                status: data.personal.status === 'none' ? 'none' : 'has_entries',
              },
            })
          }
        />
      </SectionShell>

      {/* 8. Menstrual and obstetric history */}
      {!menstrualVisible ? (
        <Card>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
            <span style={{ fontSize: '13.5px', fontWeight: 700, color: 'var(--navy)' }}>
              8. Menstrual and obstetric history <Badge tone="neutral">Not applicable</Badge>
            </span>
            <Button type="button" size="small" variant="ghost" onClick={() => setShowMenstrualOverride(true)}>
              Show this section
            </Button>
          </div>
        </Card>
      ) : (
        <SectionShell
          title="8. Menstrual and obstetric history"
          status={data.menstrual.status}
          open={openSections.menstrual}
          onToggle={() => toggleSection('menstrual')}
        >
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}>
            <input
              type="checkbox"
              disabled={isVisitFinalized}
              checked={data.menstrual.status === 'none'}
              onChange={(e) =>
                onChangeData({
                  ...data,
                  menstrual: { ...data.menstrual, status: e.target.checked ? 'none' : 'not_asked' },
                })
              }
            />
            None / not applicable
          </label>

          {data.menstrual.status !== 'none' && (
            <div className="stack" style={{ gap: '10px' }}>
              <div className="form-grid two">
                <select
                  className="control"
                  disabled={isVisitFinalized}
                  value={data.menstrual.menstrualStatus ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      menstrual: {
                        ...data.menstrual,
                        menstrualStatus: e.target.value as PastHistoryData['menstrual']['menstrualStatus'],
                        status: 'has_entries',
                      },
                    })
                  }
                >
                  <option value="">Menstrual status...</option>
                  <option value="Regular">Regular</option>
                  <option value="Irregular">Irregular</option>
                  <option value="Menopause">Menopause</option>
                  <option value="Not applicable">Not applicable</option>
                </select>
                {data.menstrual.menstrualStatus === 'Menopause' && (
                  <input
                    className="control"
                    disabled={isVisitFinalized}
                    placeholder="Age at menopause"
                    value={data.menstrual.ageAtMenopause ?? ''}
                    onChange={(e) =>
                      onChangeData({
                        ...data,
                        menstrual: { ...data.menstrual, ageAtMenopause: e.target.value, status: 'has_entries' },
                      })
                    }
                  />
                )}
              </div>
              <div className="form-grid three">
                <input
                  className="control"
                  disabled={isVisitFinalized}
                  placeholder="Gravida (G)"
                  value={data.menstrual.gravida ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      menstrual: { ...data.menstrual, gravida: e.target.value, status: 'has_entries' },
                    })
                  }
                />
                <input
                  className="control"
                  disabled={isVisitFinalized}
                  placeholder="Para (P)"
                  value={data.menstrual.para ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      menstrual: { ...data.menstrual, para: e.target.value, status: 'has_entries' },
                    })
                  }
                />
                <input
                  className="control"
                  disabled={isVisitFinalized}
                  placeholder="Abortions (A)"
                  value={data.menstrual.abortions ?? ''}
                  onChange={(e) =>
                    onChangeData({
                      ...data,
                      menstrual: { ...data.menstrual, abortions: e.target.value, status: 'has_entries' },
                    })
                  }
                />
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '14px' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    disabled={isVisitFinalized}
                    checked={data.menstrual.currentlyPregnantOrBreastfeeding}
                    onChange={(e) =>
                      onChangeData({
                        ...data,
                        menstrual: {
                          ...data.menstrual,
                          currentlyPregnantOrBreastfeeding: e.target.checked,
                          status: 'has_entries',
                        },
                      })
                    }
                  />
                  Currently pregnant or breastfeeding
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    disabled={isVisitFinalized}
                    checked={data.menstrual.hormoneTherapy}
                    onChange={(e) =>
                      onChangeData({
                        ...data,
                        menstrual: { ...data.menstrual, hormoneTherapy: e.target.checked, status: 'has_entries' },
                      })
                    }
                  />
                  Hormone therapy
                </label>
              </div>
            </div>
          )}

          <textarea
            className="control textarea"
            rows={2}
            maxLength={1000}
            disabled={isVisitFinalized}
            placeholder="Additional menstrual / obstetric notes..."
            value={data.menstrual.notes}
            onChange={(e) =>
              onChangeData({
                ...data,
                menstrual: {
                  ...data.menstrual,
                  notes: e.target.value,
                  status: data.menstrual.status === 'none' ? 'none' : 'has_entries',
                },
              })
            }
          />
        </SectionShell>
      )}

      {renderReviewBar()}

      <Modal open={revisionsOpen} onClose={() => setRevisionsOpen(false)} title="Past History Change History" wide>
        {loadingRevisions ? (
          <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted)' }}>Loading revisions...</p>
        ) : revisions.length === 0 ? (
          <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted)' }}>No saved revisions yet.</p>
        ) : (
          <div className="stack" style={{ gap: '8px', maxHeight: '360px', overflowY: 'auto' }}>
            {revisions.map((rev) => (
              <div key={rev.id} style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '6px' }}>
                  <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>
                    Version {rev.version} · {rev.changedByName || 'Doctor'}
                  </strong>
                  <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                    {dateLabel(rev.changedAt, 'd MMM yyyy, h:mm a')}
                  </span>
                </div>
                <div style={{ fontSize: '12px', color: '#475569', marginTop: '4px' }}>
                  Changed sections: {rev.changedSections.length ? rev.changedSections.join(', ') : 'Initial save'}
                </div>
              </div>
            ))}
          </div>
        )}
      </Modal>
    </div>
  );
}
