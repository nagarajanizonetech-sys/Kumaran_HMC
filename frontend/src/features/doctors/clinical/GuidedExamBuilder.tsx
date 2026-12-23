import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ChevronLeft, Edit2, Plus, Search, Trash2 } from 'lucide-react';
import type { ExamFinding, ExamFindingDetails, ExaminationTree, ExamRegionNode } from '../../../types/domain';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Modal } from '../../../components/ui/Modal';
import { buildFindingSummary, isRedFlagFinding } from './examCatalogService';

type WizardStep = 'region' | 'side_or_level' | 'location' | 'problem_type' | 'details' | 'note';

interface GuidedExamBuilderProps {
  tree: ExaminationTree | null;
  treeLoading: boolean;
  treeError: string | null;
  findings: ExamFinding[];
  otherNotes: string;
  disabled?: boolean;
  onChangeFindings: (next: ExamFinding[]) => void;
  onChangeOtherNotes: (notes: string) => void;
}

const emptyDetails = (): ExamFindingDetails => ({
  onset: '',
  durationValue: '',
  durationUnit: 'weeks',
  severity: '',
  severityScore: null,
  aggravatingFactors: '',
  nightPain: null,
  ableToBearWeight: null,
  ableToMoveJoint: null,
  previousInjuryOrSurgery: '',
  otherRegionText: '',
  otherLocationText: '',
  otherProblemText: '',
});

const cardOptionStyle = (selected: boolean): React.CSSProperties => ({
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'flex-start',
  justifyContent: 'center',
  gap: '4px',
  padding: '12px 14px',
  minHeight: '54px',
  borderRadius: '10px',
  border: selected ? '2px solid #0EA5B0' : '1px solid #CBD5E1',
  background: selected ? '#F0FDFA' : '#FFFFFF',
  color: '#0F172A',
  fontSize: '13.5px',
  fontWeight: selected ? 700 : 500,
  textAlign: 'left',
  cursor: 'pointer',
  width: '100%',
});

export function GuidedExamBuilder({
  tree,
  treeLoading,
  treeError,
  findings,
  otherNotes,
  disabled = false,
  onChangeFindings,
  onChangeOtherNotes,
}: GuidedExamBuilderProps) {
  const [wizardOpen, setWizardOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [step, setStep] = useState<WizardStep>('region');
  const [regionQuery, setRegionQuery] = useState('');

  // Draft wizard state
  const [regionCode, setRegionCode] = useState('');
  const [side, setSide] = useState<string>('');
  const [level, setLevel] = useState<string>('');
  const [locationCodes, setLocationCodes] = useState<string[]>([]);
  const [problemTypeCodes, setProblemTypeCodes] = useState<string[]>([]);
  const [details, setDetails] = useState<ExamFindingDetails>(emptyDetails);
  const [notes, setNotes] = useState('');

  const regions = tree?.regions ?? [];
  const problemTypes = tree?.problemTypes ?? [];

  const selectedRegion: ExamRegionNode | undefined = useMemo(
    () => regions.find((r) => r.code === regionCode),
    [regions, regionCode],
  );

  const sideMode = selectedRegion?.appliesTo?.sideMode ?? 'left_right';
  const regionLevels = selectedRegion?.appliesTo?.levels ?? [];
  const isLowerLimb = Boolean(selectedRegion?.appliesTo?.isLowerLimb);

  const filteredRegions = useMemo(() => {
    const q = regionQuery.trim().toLowerCase();
    if (!q) return regions;
    return regions.filter((r) => {
      if (r.label.toLowerCase().includes(q) || r.code.toLowerCase().includes(q)) return true;
      const aliases = r.appliesTo?.aliases ?? [];
      if (aliases.some((a) => String(a).toLowerCase().includes(q))) return true;
      return r.locations.some((loc) => loc.label.toLowerCase().includes(q));
    });
  }, [regions, regionQuery]);

  const openAddWizard = () => {
    setEditingId(null);
    setStep('region');
    setRegionQuery('');
    setRegionCode('');
    setSide('');
    setLevel('');
    setLocationCodes([]);
    setProblemTypeCodes([]);
    setDetails(emptyDetails());
    setNotes('');
    setWizardOpen(true);
  };

  const openEditWizard = (finding: ExamFinding) => {
    setEditingId(finding.id);
    setStep('region');
    setRegionQuery('');
    setRegionCode(finding.regionCode);
    setSide(finding.side || '');
    setLevel(finding.level || '');
    setLocationCodes(finding.locationCodes || []);
    setProblemTypeCodes(finding.problemTypeCodes || []);
    setDetails({ ...emptyDetails(), ...(finding.details || {}) });
    setNotes(finding.notes || '');
    setWizardOpen(true);
  };

  // Auto-select single level if level mode has 1 option
  useEffect(() => {
    if (step === 'side_or_level' && sideMode === 'level' && regionLevels.length === 1 && !level) {
      setLevel(regionLevels[0].label);
    }
  }, [step, sideMode, regionLevels, level]);

  const getStepOrder = (): WizardStep[] => {
    if (sideMode === 'midline') {
      return ['region', 'location', 'problem_type', 'details', 'note'];
    }
    return ['region', 'side_or_level', 'location', 'problem_type', 'details', 'note'];
  };

  const goBack = () => {
    const order = getStepOrder();
    const idx = order.indexOf(step);
    if (idx > 0) setStep(order[idx - 1]);
  };

  const goNext = () => {
    const order = getStepOrder();
    const idx = order.indexOf(step);
    if (idx >= 0 && idx < order.length - 1) setStep(order[idx + 1]);
  };

  const currentRegionLabel = useMemo(() => {
    if (regionCode === 'other_custom' && details.otherRegionText?.trim()) {
      return details.otherRegionText.trim();
    }
    return selectedRegion?.label || regionCode || 'Problem area';
  }, [regionCode, details.otherRegionText, selectedRegion]);

  const currentLocationLabels = useMemo(() => {
    const locs = selectedRegion?.locations ?? [];
    const mapped = locationCodes
      .filter((c) => c !== 'other_custom')
      .map((c) => locs.find((l) => l.code === c)?.label || c);
    if (locationCodes.includes('other_custom') && details.otherLocationText?.trim()) {
      mapped.push(details.otherLocationText.trim());
    }
    return mapped;
  }, [selectedRegion, locationCodes, details.otherLocationText]);

  const currentProblemLabels = useMemo(() => {
    const mapped = problemTypeCodes
      .filter((c) => c !== 'other_custom')
      .map((c) => problemTypes.find((p) => p.code === c)?.label || c);
    if (problemTypeCodes.includes('other_custom') && details.otherProblemText?.trim()) {
      mapped.push(details.otherProblemText.trim());
    }
    return mapped;
  }, [problemTypes, problemTypeCodes, details.otherProblemText]);

  const breadcrumbParts = useMemo(() => {
    const items: string[] = [];
    if (regionCode) items.push(currentRegionLabel);
    if (sideMode === 'left_right' && side) items.push(side);
    if (sideMode === 'level' && level) items.push(level);
    if (currentLocationLabels.length) items.push(currentLocationLabels.join(', '));
    if (currentProblemLabels.length) items.push(currentProblemLabels.join(' + '));
    return items;
  }, [regionCode, currentRegionLabel, sideMode, side, level, currentLocationLabels, currentProblemLabels]);

  const handleSaveFinding = () => {
    const sideOrLevel = sideMode === 'left_right' ? side : sideMode === 'level' ? level : '';
    const summary = buildFindingSummary({
      regionLabel: currentRegionLabel,
      sideOrLevel,
      locationLabels: currentLocationLabels,
      problemLabels: currentProblemLabels,
      details,
    });
    const redFlag = isRedFlagFinding({ problemTypeCodes, details });

    const nextFinding: ExamFinding = {
      id: editingId || `EXF-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
      regionCode: regionCode || 'other',
      side: sideMode === 'left_right' ? side || null : null,
      level: sideMode === 'level' ? level || null : null,
      locationCodes,
      problemTypeCodes,
      details,
      notes: notes.trim(),
      freeTextOther: details.otherProblemText?.trim() || details.otherLocationText?.trim() || details.otherRegionText?.trim() || null,
      redFlag,
      pathLabels: {
        region: currentRegionLabel,
        sideOrLevel: sideOrLevel || undefined,
        locations: currentLocationLabels,
        problemTypes: currentProblemLabels,
        summary,
      },
    };

    if (editingId) {
      onChangeFindings(findings.map((f) => (f.id === editingId ? nextFinding : f)));
    } else {
      onChangeFindings([...findings, nextFinding]);
    }
    setWizardOpen(false);
  };

  const toggleLocation = (code: string) => {
    setLocationCodes((prev) => (prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]));
  };

  const toggleProblem = (code: string) => {
    setProblemTypeCodes((prev) => (prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]));
  };

  return (
    <div className="stack" style={{ gap: '12px' }}>
      {treeError && (
        <div
          role="alert"
          style={{
            padding: '10px 12px',
            borderRadius: '8px',
            background: '#FEF2F2',
            border: '1px solid #FECACA',
            color: '#991B1B',
            fontSize: '12.5px',
          }}
        >
          Could not load guided examination catalog: {treeError}. You can still record notes below.
        </div>
      )}

      {findings.length === 0 ? (
        <div
          style={{
            padding: '16px',
            borderRadius: '10px',
            border: '1px dashed #CBD5E1',
            background: '#F8FAFC',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '10px',
          }}
        >
          <div>
            <strong style={{ fontSize: '13.5px', color: 'var(--navy)', display: 'block' }}>
              No examination findings added yet
            </strong>
            <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
              Use the guided problem builder to record joint/spine findings and get investigation suggestions.
            </span>
          </div>
          {!disabled && (
            <Button
              type="button"
              size="small"
              onClick={openAddWizard}
              disabled={treeLoading && regions.length === 0}
              icon={<Plus size={14} />}
            >
              Add problem
            </Button>
          )}
        </div>
      ) : (
        <div className="stack" style={{ gap: '10px' }}>
          {findings.map((finding) => (
            <div
              key={finding.id}
              data-testid={`exam-finding-${finding.id}`}
              style={{
                border: finding.redFlag ? '1px solid #FCA5A5' : '1px solid var(--line)',
                borderRadius: '10px',
                padding: '12px 14px',
                background: finding.redFlag ? '#FFFBFB' : '#FFFFFF',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '8px', flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <strong style={{ fontSize: '13.5px', color: 'var(--navy)' }}>
                      {finding.pathLabels?.summary || finding.regionCode}
                    </strong>
                    {finding.redFlag && (
                      <Badge tone="danger">
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                          <AlertTriangle size={11} />
                          Urgent attention
                        </span>
                      </Badge>
                    )}
                  </div>
                </div>
                {!disabled && (
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <Button
                      type="button"
                      variant="ghost"
                      size="small"
                      onClick={() => openEditWizard(finding)}
                      icon={<Edit2 size={13} />}
                    >
                      Edit
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="small"
                      onClick={() => onChangeFindings(findings.filter((f) => f.id !== finding.id))}
                      icon={<Trash2 size={13} />}
                    >
                      Delete
                    </Button>
                  </div>
                )}
              </div>

              <div style={{ marginTop: '8px' }}>
                <label
                  htmlFor={`finding-note-${finding.id}`}
                  style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--muted)', display: 'block', marginBottom: '4px' }}
                >
                  Finding notes
                </label>
                <textarea
                  id={`finding-note-${finding.id}`}
                  className="control textarea"
                  rows={2}
                  disabled={disabled}
                  value={finding.notes}
                  onChange={(e) => {
                    const val = e.target.value;
                    onChangeFindings(findings.map((f) => (f.id === finding.id ? { ...f, notes: val } : f)));
                  }}
                  placeholder="Optional clinical examination notes for this finding..."
                  style={{ width: '100%', minHeight: 54 }}
                />
              </div>
            </div>
          ))}

          {!disabled && (
            <div>
              <Button
                type="button"
                variant="secondary"
                size="small"
                onClick={openAddWizard}
                disabled={treeLoading && regions.length === 0}
                icon={<Plus size={14} />}
              >
                Add another problem
              </Button>
            </div>
          )}
        </div>
      )}

      <div>
        <label
          htmlFor="clinical-other-exam-notes"
          style={{ fontSize: '12px', fontWeight: 600, color: 'var(--navy)', display: 'block', marginBottom: '6px' }}
        >
          Other examination notes
        </label>
        <textarea
          id="clinical-other-exam-notes"
          className="control textarea"
          rows={3}
          disabled={disabled}
          value={otherNotes}
          onChange={(e) => onChangeOtherNotes(e.target.value)}
          placeholder="General physical examination observations, gait, posture, neurovascular status..."
          style={{ width: '100%', minHeight: 74 }}
        />
      </div>

      <Modal
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        title={editingId ? 'Edit Examination Finding' : 'Add Examination Finding'}
        wide
      >
        <div className="stack" style={{ gap: '14px' }}>
          {/* Breadcrumb */}
          {breadcrumbParts.length > 0 && (
            <div
              aria-label="Selected path"
              style={{
                padding: '8px 12px',
                borderRadius: '8px',
                background: '#F1F5F9',
                fontSize: '12.5px',
                color: '#334155',
                fontWeight: 600,
              }}
            >
              {breadcrumbParts.join(' > ')}
            </div>
          )}

          {/* Step 1: Problem area */}
          {step === 'region' && (
            <div className="stack" style={{ gap: '12px' }}>
              <div className="search-field">
                <Search size={15} />
                <input
                  type="search"
                  aria-label="Search problem area"
                  placeholder="Search body part or problem (e.g. elbow, tennis, sciatica, knee)..."
                  value={regionQuery}
                  onChange={(e) => setRegionQuery(e.target.value)}
                  autoFocus
                />
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(155px, 1fr))', gap: '8px' }}>
                {filteredRegions.map((reg) => (
                  <button
                    key={reg.id}
                    type="button"
                    style={cardOptionStyle(regionCode === reg.code)}
                    onClick={() => {
                      setRegionCode(reg.code);
                      if (reg.appliesTo?.sideMode === 'midline') {
                        setSide('');
                        setLevel('');
                        setStep('location');
                      } else {
                        setStep('side_or_level');
                      }
                    }}
                  >
                    <span>{reg.label}</span>
                  </button>
                ))}
                <button
                  type="button"
                  style={cardOptionStyle(regionCode === 'other_custom')}
                  onClick={() => setRegionCode('other_custom')}
                >
                  <span>Other / not listed</span>
                </button>
              </div>
              {regionCode === 'other_custom' && (
                <div className="stack" style={{ gap: '8px' }}>
                  <input
                    className="control"
                    placeholder="Specify body part or problem area..."
                    value={details.otherRegionText ?? ''}
                    onChange={(e) => setDetails((d) => ({ ...d, otherRegionText: e.target.value }))}
                  />
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <Button type="button" onClick={() => setStep('side_or_level')}>
                      Continue
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Step 2: Side or Level */}
          {step === 'side_or_level' && (
            <div className="stack" style={{ gap: '12px' }}>
              <strong style={{ fontSize: '14px', color: 'var(--navy)' }}>
                {sideMode === 'level' ? 'Select spinal level' : 'Select side'}
              </strong>
              {sideMode === 'level' ? (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', gap: '8px' }}>
                  {regionLevels.map((lv) => (
                    <button
                      key={lv.code}
                      type="button"
                      style={cardOptionStyle(level === lv.label)}
                      onClick={() => {
                        setLevel(lv.label);
                        setStep('location');
                      }}
                    >
                      <span>{lv.label}</span>
                    </button>
                  ))}
                  <button
                    type="button"
                    style={cardOptionStyle(level === 'Other')}
                    onClick={() => {
                      setLevel('Other');
                      setStep('location');
                    }}
                  >
                    <span>Other / not listed</span>
                  </button>
                </div>
              ) : (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: '8px' }}>
                  {['Left', 'Right', 'Both', 'Not applicable'].map((s) => (
                    <button
                      key={s}
                      type="button"
                      style={cardOptionStyle(side === s)}
                      onClick={() => {
                        setSide(s);
                        setStep('location');
                      }}
                    >
                      <span>{s}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Step 3: Location */}
          {step === 'location' && (
            <div className="stack" style={{ gap: '12px' }}>
              <strong style={{ fontSize: '14px', color: 'var(--navy)' }}>
                Where on the {currentRegionLabel.toLowerCase()}? (select one or more)
              </strong>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: '8px' }}>
                {(selectedRegion?.locations ?? []).map((loc) => (
                  <button
                    key={loc.id}
                    type="button"
                    style={cardOptionStyle(locationCodes.includes(loc.code))}
                    onClick={() => toggleLocation(loc.code)}
                  >
                    <span>{loc.label}</span>
                  </button>
                ))}
                <button
                  type="button"
                  style={cardOptionStyle(locationCodes.includes('other_custom'))}
                  onClick={() => toggleLocation('other_custom')}
                >
                  <span>Other / not listed</span>
                </button>
              </div>
              {locationCodes.includes('other_custom') && (
                <input
                  className="control"
                  placeholder="Specify location..."
                  value={details.otherLocationText ?? ''}
                  onChange={(e) => setDetails((d) => ({ ...d, otherLocationText: e.target.value }))}
                />
              )}
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button type="button" onClick={goNext}>
                  Next: Type of problem
                </Button>
              </div>
            </div>
          )}

          {/* Step 4: Type of problem */}
          {step === 'problem_type' && (
            <div className="stack" style={{ gap: '12px' }}>
              <strong style={{ fontSize: '14px', color: 'var(--navy)' }}>
                Type of problem (select all that apply)
              </strong>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(165px, 1fr))', gap: '8px' }}>
                {problemTypes.map((pt) => (
                  <button
                    key={pt.id}
                    type="button"
                    style={cardOptionStyle(problemTypeCodes.includes(pt.code))}
                    onClick={() => toggleProblem(pt.code)}
                  >
                    <span>{pt.label}</span>
                    {pt.redFlag && (
                      <small style={{ color: '#B91C1C', fontSize: '11px', fontWeight: 600 }}>
                        Urgent flag
                      </small>
                    )}
                  </button>
                ))}
                <button
                  type="button"
                  style={cardOptionStyle(problemTypeCodes.includes('other_custom'))}
                  onClick={() => toggleProblem('other_custom')}
                >
                  <span>Other / not listed</span>
                </button>
              </div>
              {problemTypeCodes.includes('other_custom') && (
                <input
                  className="control"
                  placeholder="Specify problem type..."
                  value={details.otherProblemText ?? ''}
                  onChange={(e) => setDetails((d) => ({ ...d, otherProblemText: e.target.value }))}
                />
              )}
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button type="button" onClick={goNext}>
                  Next: Further details
                </Button>
              </div>
            </div>
          )}

          {/* Step 5: Further details */}
          {step === 'details' && (
            <div className="stack" style={{ gap: '12px' }}>
              <strong style={{ fontSize: '14px', color: 'var(--navy)' }}>Further details (optional)</strong>
              <div className="form-grid two">
                <div className="field">
                  <label htmlFor="exam-onset">Onset</label>
                  <select
                    id="exam-onset"
                    className="control"
                    value={details.onset ?? ''}
                    onChange={(e) => setDetails((d) => ({ ...d, onset: e.target.value as ExamFindingDetails['onset'] }))}
                  >
                    <option value="">Not specified</option>
                    <option value="sudden_injury">Sudden after injury</option>
                    <option value="gradual">Gradual</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="exam-severity">Severity</label>
                  <select
                    id="exam-severity"
                    className="control"
                    value={details.severity ?? ''}
                    onChange={(e) => setDetails((d) => ({ ...d, severity: e.target.value as ExamFindingDetails['severity'] }))}
                  >
                    <option value="">Not specified</option>
                    <option value="mild">Mild</option>
                    <option value="moderate">Moderate</option>
                    <option value="severe">Severe</option>
                  </select>
                </div>
              </div>

              <div className="form-grid two">
                <div className="field">
                  <label htmlFor="exam-duration-val">Duration</label>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <input
                      id="exam-duration-val"
                      type="number"
                      min={0}
                      className="control"
                      placeholder="e.g. 3"
                      value={details.durationValue ?? ''}
                      onChange={(e) => setDetails((d) => ({ ...d, durationValue: e.target.value }))}
                    />
                    <select
                      aria-label="Duration unit"
                      className="control"
                      value={details.durationUnit ?? 'weeks'}
                      onChange={(e) =>
                        setDetails((d) => ({ ...d, durationUnit: e.target.value as ExamFindingDetails['durationUnit'] }))
                      }
                    >
                      <option value="days">days</option>
                      <option value="weeks">weeks</option>
                      <option value="months">months</option>
                      <option value="years">years</option>
                    </select>
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="exam-aggravating">What makes it worse</label>
                  <input
                    id="exam-aggravating"
                    className="control"
                    placeholder="e.g. lifting, climbing stairs, twisting"
                    value={details.aggravatingFactors ?? ''}
                    onChange={(e) => setDetails((d) => ({ ...d, aggravatingFactors: e.target.value }))}
                  />
                </div>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '14px', paddingTop: '4px' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={Boolean(details.nightPain)}
                    onChange={(e) => setDetails((d) => ({ ...d, nightPain: e.target.checked }))}
                  />
                  Night pain
                </label>
                {isLowerLimb && (
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={details.ableToBearWeight === false}
                      onChange={(e) => setDetails((d) => ({ ...d, ableToBearWeight: e.target.checked ? false : null }))}
                    />
                    Unable to bear weight
                  </label>
                )}
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={details.ableToMoveJoint === false}
                    onChange={(e) => setDetails((d) => ({ ...d, ableToMoveJoint: e.target.checked ? false : null }))}
                  />
                  Unable to move joint
                </label>
              </div>

              <div className="field">
                <label htmlFor="exam-prev-injury">Previous injury or surgery on same part</label>
                <input
                  id="exam-prev-injury"
                  className="control"
                  placeholder="Optional"
                  value={details.previousInjuryOrSurgery ?? ''}
                  onChange={(e) => setDetails((d) => ({ ...d, previousInjuryOrSurgery: e.target.value }))}
                />
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button type="button" onClick={goNext}>
                  Next: Finding note
                </Button>
              </div>
            </div>
          )}

          {/* Step 6: Free-text note & save */}
          {step === 'note' && (
            <div className="stack" style={{ gap: '12px' }}>
              <div style={{ padding: '10px 12px', borderRadius: '8px', background: '#F8FAFC', border: '1px solid var(--line)' }}>
                <small style={{ color: 'var(--muted)', display: 'block' }}>Summary preview</small>
                <strong style={{ fontSize: '13.5px', color: 'var(--navy)' }}>
                  {buildFindingSummary({
                    regionLabel: currentRegionLabel,
                    sideOrLevel: sideMode === 'left_right' ? side : sideMode === 'level' ? level : '',
                    locationLabels: currentLocationLabels,
                    problemLabels: currentProblemLabels,
                    details,
                  })}
                </strong>
              </div>
              <div className="field">
                <label htmlFor="exam-wizard-note">Clinical note for this finding (optional)</label>
                <textarea
                  id="exam-wizard-note"
                  className="control textarea"
                  rows={3}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Tenderness, ROM degrees, special tests (e.g. Cozen's positive, Lachman negative)..."
                />
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button type="button" onClick={handleSaveFinding}>
                  {editingId ? 'Save finding' : 'Add finding'}
                </Button>
              </div>
            </div>
          )}

          {/* Footer Back / Cancel */}
          <div style={{ display: 'flex', justifyContent: 'space-between', borderTop: '1px solid var(--line)', paddingTop: '12px' }}>
            <div>
              {step !== 'region' && (
                <Button type="button" variant="secondary" size="small" onClick={goBack} icon={<ChevronLeft size={14} />}>
                  Back
                </Button>
              )}
            </div>
            <Button type="button" variant="ghost" size="small" onClick={() => setWizardOpen(false)}>
              Cancel
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
