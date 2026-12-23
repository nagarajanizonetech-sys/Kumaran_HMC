import { useEffect, useMemo, useState } from 'react';
import { formatDistanceToNow } from 'date-fns';
import { ArrowLeft, Check, CheckCheck, ClipboardList, Edit2, FileText, Printer, Save, Stethoscope } from 'lucide-react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import type { Consultation, Department, PrescriptionItem } from '../../types/domain';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { hospitalApi } from '../../services/api/hospitalApi';
import { ConsultationQueueView } from './ConsultationQueueView';
import { useToast } from '../../components/ui/Toast';
import { dateLabel, departmentLabel, getAge } from '../../utils/format';
import { PageHeading, PatientAvatar } from '../../components/shared/Primitives';
import { AuthImage } from '../../components/shared/AuthImage';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, SectionHeading } from '../../components/ui/Card';
import { EmptyState } from '../../components/ui/EmptyState';
import { Modal } from '../../components/ui/Modal';
import { TabPanel, Tabs } from '../../components/ui/Tabs';
import type { ExamRegionNode, PastHistoryCatalogResponse, PastHistoryData, PatientPastHistoryResponse } from '../../types/domain';
import { ClinicalNotesPanel } from './clinical/ClinicalNotesPanel';
import { PastHistoryPanel } from './clinical/PastHistoryPanel';
import { PrescriptionPanel } from './clinical/PrescriptionPanel';
import { DocumentsPanel } from './clinical/DocumentsPanel';
import { DoctorFollowUpPanel } from './clinical/DoctorFollowUpPanel';
import { fetchExaminationTree } from './clinical/examCatalogService';
import { createEmptyPastHistory, extractCriticalSummaryBadges, fetchPastHistoryCatalog } from './clinical/pastHistoryService';
import { DATA_MODE } from '../../services/repositories/mode';
import { PrintLetterhead, PrintPatientMeta, PrintVitalsPanel, PrintRxTable, PrintDoctorSignatureBlock } from '../../components/shared/PrintTemplates';
import { BmiBadge, BmiReadOnlyField } from '../../components/shared/BmiBadge';
import { BMI_TOOLTIP_TEXT, formatBmiValue, resolveDisplayBmi } from '../../utils/bmi';

const tabs = ['Past History', 'Clinical Assessment', 'Prescription', 'Documents', 'Follow-up'] as const;
type Tab = typeof tabs[number];
const tabOptions = tabs.map((label) => ({ id: label, label }));
const doctorNames: Record<Department, string> = { orthopaedics: 'Dr. M. John' };
function blankVisit(patientId: string, department: Department, visitId?: string): Consultation {
  return { id: visitId ?? `DRAFT-${patientId}-${department}-${Date.now().toString(36)}`, patientId, department, visitedAt: new Date().toISOString(), vitals: { bloodPressure: '', pulse: '', temperature: '', height: '', weight: '', oxygenSaturation: '' }, symptoms: '', medicalHistory: '', allergies: '', examination: '', assessment: '', diagnosis: '', investigation: '', treatmentPlan: '', prescription: [], prescriptionImages: [], documents: [], procedures: [], painLocation: '', side: 'Not applicable', status: 'Draft' };
}

export function ClinicalWorkspace({ department }: { department: Department }) {
  const { patientId: routePatientId } = useParams<{ patientId: string }>();
  if (!routePatientId) {
    return <ConsultationQueueView department={department} />;
  }
  return <PatientConsultationWorkspace department={department} routePatientId={routePatientId} />;
}

function PatientConsultationWorkspace({ department, routePatientId }: { department: Department; routePatientId: string }) {
  const [searchParams] = useSearchParams();
  const explicitVisitId = searchParams.get('visit') || searchParams.get('visitId');

  const { state, repository } = useHospitalData();
  const toast = useToast();
  const navigate = useNavigate();
  const role = 'ortho';
  const patients = state.patients.filter((patient) => patient.departments.includes(department));
  const selectedPatientId = routePatientId;
  const patient = state.patients.find((entry) => entry.id === selectedPatientId);

  const todayIst = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  // Today's active uncompleted queue entry (Waiting / Consulting)
  const activeQueue = state.queue.find((entry) => {
    if (entry.patientId !== selectedPatientId || entry.department !== department || entry.status === 'Completed') return false;
    const d = new Date(entry.arrivalAt);
    return !Number.isNaN(d.getTime()) && d.toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }) === todayIst;
  });

  // If doctor specifically clicked "Open visit" with a visitId in query string
  const explicitVisit = explicitVisitId
    ? state.consultations.find((v) => v.id === explicitVisitId && v.patientId === selectedPatientId && v.department === department)
    : undefined;

  // In-progress draft for this patient in this department (if any)
  const existingDraft = activeQueue?.visitId
    ? state.consultations.find((v) => v.id === activeQueue.visitId && v.department === department && v.status === 'Draft')
    : state.consultations.find((c) => c.patientId === selectedPatientId && c.department === department && c.status === 'Draft');

  // Visit link integrity check
  const visitLinkMismatch = Boolean(explicitVisitId && !explicitVisit && state.consultations.some((v) => v.id === explicitVisitId && (v.patientId !== selectedPatientId || v.department !== department)));

  // Resolved active consultation:
  // - If explicit historical visit requested: open it
  // - If active queue entry exists:
  //     - if draft already in state, use it
  //     - otherwise, create clean new visit with queue visitId and reception-entered vitals
  // - If an active draft already exists: continue that draft
  // - If returning patient with finalized visits: DO NOT prefill old details! Start clean!
  const savedVisit = useMemo(() => {
    if (!patient) return undefined;
    if (explicitVisit) return explicitVisit;
    if (activeQueue) {
      if (existingDraft) return existingDraft;
      const fresh = blankVisit(patient.id, department, activeQueue.visitId);
      if (activeQueue.vitals) {
        fresh.vitals = {
          bloodPressure: activeQueue.vitals.bloodPressure || '',
          pulse: activeQueue.vitals.pulse || '',
          temperature: activeQueue.vitals.temperature || '',
          height: activeQueue.vitals.height || '',
          weight: activeQueue.vitals.weight || '',
          oxygenSaturation: activeQueue.vitals.oxygenSaturation || '',
        };
      }
      return fresh;
    }
    if (existingDraft) return existingDraft;
    // Returning patient with past finalized visits or new patient: start fresh!
    return blankVisit(patient.id, department);
  }, [patient?.id, explicitVisit?.id, activeQueue?.id, activeQueue?.visitId, existingDraft?.id, department]);

  const [clinical, setClinical] = useState<Consultation>(() => savedVisit ?? (patient ? blankVisit(patient.id, department) : blankVisit('', department)));
  const [tab, setTab] = useState<Tab>('Past History');
  const [editingVitals, setEditingVitals] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [conflictError, setConflictError] = useState(false);
  const [isLocked, setIsLocked] = useState(clinical.status === 'Finalized');
  const [highlightedOrderId, setHighlightedOrderId] = useState<string | null>(null);
  const [finalizePendingModalOpen, setFinalizePendingModalOpen] = useState(false);

  // Past History state (patient-level + catalog + autosave)
  const [phResp, setPhResp] = useState<PatientPastHistoryResponse>(() => ({
    patientId: patient?.id || '',
    data: createEmptyPastHistory(),
    version: 1,
    updatedAt: null,
    updatedByName: null,
  }));
  const [phCatalog, setPhCatalog] = useState<PastHistoryCatalogResponse | null>(null);
  const [examRegions, setExamRegions] = useState<ExamRegionNode[]>([]);
  const [phSaveStatus, setPhSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [phConflictError, setPhConflictError] = useState(false);
  const [phDirty, setPhDirty] = useState(false);

  useEffect(() => {
    if (!patient?.id || DATA_MODE !== 'api') return;
    let active = true;
    hospitalApi
      .getPatientPastHistory(patient.id, true)
      .then((res) => {
        if (active) {
          setPhResp(res);
          setPhConflictError(false);
          setPhDirty(false);
        }
      })
      .catch(() => {});
    fetchPastHistoryCatalog()
      .then((cat) => {
        if (active) setPhCatalog(cat);
      })
      .catch(() => {});
    fetchExaminationTree()
      .then((tree) => {
        if (active && tree?.regions) setExamRegions(tree.regions);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [patient?.id]);

  // Debounced autosave of patient past history
  useEffect(() => {
    if (!phDirty || !patient?.id || DATA_MODE !== 'api' || isLocked || phConflictError) return;
    const timer = window.setTimeout(async () => {
      setPhSaveStatus('saving');
      try {
        const saved = await hospitalApi.savePatientPastHistory(patient.id, phResp.version, phResp.data);
        setPhResp(saved);
        setPhDirty(false);
        setPhSaveStatus('saved');
      } catch (err: any) {
        if (err?.status === 409) {
          setPhConflictError(true);
          setPhSaveStatus('error');
          toast.push('Past history was modified in another session. Reload latest.', 'error');
        } else {
          setPhSaveStatus('error');
        }
      }
    }, 700);
    return () => window.clearTimeout(timer);
  }, [phDirty, phResp.data, phResp.version, patient?.id, isLocked, phConflictError]);

  const reloadPastHistory = async () => {
    if (!patient?.id || DATA_MODE !== 'api') return;
    try {
      const latest = await hospitalApi.getPatientPastHistory(patient.id, false);
      setPhResp(latest);
      setPhConflictError(false);
      setPhDirty(false);
      setPhSaveStatus('idle');
      toast.push('Past history reloaded.', 'success');
    } catch (err: any) {
      toast.push(err?.message || 'Could not reload past history.', 'error');
    }
  };

  const handleMarkPastHistoryReviewed = async () => {
    if (!patient?.id || !clinical.id || clinical.id.startsWith('DRAFT-')) {
      toast.push('Save the consultation draft first.', 'info');
      return;
    }
    try {
      if (phDirty && DATA_MODE === 'api' && !phConflictError) {
        setPhSaveStatus('saving');
        const savedPh = await hospitalApi.savePatientPastHistory(patient.id, phResp.version, phResp.data);
        setPhResp(savedPh);
        setPhDirty(false);
        setPhSaveStatus('saved');
      }
      const updatedVisit = await hospitalApi.reviewVisitPastHistory(clinical.id);
      setClinical(updatedVisit);
      toast.push('Past history marked as reviewed for this visit.', 'success');
    } catch (err: any) {
      if (err?.status === 409 && err?.code === 'CONFLICT') {
        setPhConflictError(true);
      }
      toast.push(err?.message || 'Could not mark past history as reviewed.', 'error');
    }
  };

  const activeSummaryData = isLocked && clinical.pastHistorySnapshot ? clinical.pastHistorySnapshot : phResp.data;
  const criticalBadges = useMemo(() => extractCriticalSummaryBadges(activeSummaryData), [activeSummaryData]);
  const liveVitalsBmi = useMemo(
    () => resolveDisplayBmi(clinical.vitals, { birthDate: patient?.dateOfBirth, atDate: clinical.visitedAt, scheme: state.bmiScheme }),
    [clinical.vitals, patient?.dateOfBirth, clinical.visitedAt, state.bmiScheme],
  );

  const pendingReportsCount = useMemo(() => {
    const orders = clinical.investigationOrders ?? [];
    const docs = clinical.documents ?? [];
    return orders.filter((o) => {
      const hasDoc = docs.some((d) => d.investigationOrderId === o.id);
      return !hasDoc && !o.skipped;
    }).length;
  }, [clinical.investigationOrders, clinical.documents]);

  const dynamicTabOptions = useMemo(
    () =>
      tabOptions.map((item) =>
        item.id === 'Documents' && pendingReportsCount > 0
          ? { ...item, label: `Documents (${pendingReportsCount})` }
          : item
      ),
    [pendingReportsCount]
  );

  // All previous finalized visits for this patient in this doctor department
  const previousVisits = useMemo(() => {
    if (!patient) return [];
    return state.consultations
      .filter((v) => v.patientId === patient.id && v.department === department && v.id !== clinical.id && v.status === 'Finalized')
      .sort((a, b) => b.visitedAt.localeCompare(a.visitedAt));
  }, [state.consultations, patient?.id, clinical.id, department]);

  useEffect(() => {
    if (patient && savedVisit) {
      setClinical(savedVisit);
      setIsLocked(savedVisit.status === 'Finalized');
      setDirty(false);
      setConflictError(false);
      setTab('Past History');

      const targetVisitId = savedVisit.id;
      if (targetVisitId && !targetVisitId.startsWith('DRAFT-') && repository.getConsultation) {
        repository
          .getConsultation(targetVisitId)
          .then((fetched: Consultation) => {
            if (fetched) {
              setClinical(fetched);
              setIsLocked(fetched.status === 'Finalized');
            }
          })
          .catch((err: unknown) => {
            console.warn('Could not load consultation from repository:', err);
          });
      }
    }
  }, [selectedPatientId, savedVisit?.id, explicitVisitId]);

  // Synchronize documents and prescription images whenever state.consultations updates
  useEffect(() => {
    if (!clinical.id || clinical.id.startsWith('DRAFT-')) return;
    const currentInState = state.consultations.find((c) => c.id === clinical.id);
    if (currentInState) {
      setClinical((prev) => {
        const docsDiffer = JSON.stringify(prev.documents || []) !== JSON.stringify(currentInState.documents || []);
        const rxImagesDiffer = JSON.stringify(prev.prescriptionImages || []) !== JSON.stringify(currentInState.prescriptionImages || []);
        if (docsDiffer || rxImagesDiffer) {
          return {
            ...prev,
            documents: currentInState.documents || [],
            prescriptionImages: currentInState.prescriptionImages || [],
          };
        }
        return prev;
      });
    }
  }, [state.consultations, clinical.id]);

  if (visitLinkMismatch) return <><PageHeading eyebrow={`${departmentLabel(department)} · Visit integrity`} title="Visit link needs review" description="No consultation from another patient or department was opened." actions={<Button variant="secondary" size="small" onClick={() => navigate(`/${role}/consultation`)} icon={<ArrowLeft size={14} />}>Back to queue</Button>} /><Card><EmptyState title="Visit ID does not match this patient" message="The queue entry has an invalid visit ID or points to a consultation assigned to a different patient or department." icon={<ClipboardList size={18} />} action={<Button onClick={() => navigate(`/${role}/consultation`)}>Back to queue</Button>} /></Card></>;
  if (!patient || !selectedPatientId) return <><PageHeading eyebrow={`${departmentLabel(department)} · Consultation`} title="Consultation workspace" description="Patient not found in this department." actions={<Button variant="secondary" size="small" onClick={() => navigate(`/${role}/consultation`)} icon={<ArrowLeft size={14} />}>Back to queue</Button>} /><Card><EmptyState title="Patient not found" message="Return to Today's Consultation Queue to select a patient." icon={<Stethoscope size={18} />} action={<Button onClick={() => navigate(`/${role}/consultation`)}>Back to queue</Button>} /></Card></>;
  if (!explicitVisit && !activeQueue) return <><PageHeading eyebrow={`${departmentLabel(department)} · Consultation`} title="Consultation workspace" description="No active queue entry for this patient today." actions={<Button variant="secondary" size="small" onClick={() => navigate(`/${role}/consultation`)} icon={<ArrowLeft size={14} />}>Back to queue</Button>} /><Card><EmptyState title="No active queue entry today" message="This patient does not have an active queue entry for today. Select a patient from Today's Consultation Queue or open a past visit from Visit History." icon={<Stethoscope size={18} />} action={<Button onClick={() => navigate(`/${role}/consultation`)}>Back to queue</Button>} /></Card></>;

  const patch = (update: Partial<Consultation>) => {
    const isDocOnlyUpdate = Boolean(
      (update.documents !== undefined || update.prescriptionImages !== undefined) &&
      update.symptoms === undefined &&
      update.examination === undefined &&
      update.examinationFindings === undefined &&
      update.diagnosis === undefined &&
      update.investigation === undefined &&
      update.investigationOrders === undefined &&
      update.prescription === undefined &&
      update.treatmentPlan === undefined
    );
    if (isLocked && !isDocOnlyUpdate) {
      toast.push('This consultation is finalized and locked. Click "Reopen consultation" above to make changes.', 'info');
      return;
    }
    setClinical((current) => ({ ...current, ...update }));
    if (!isLocked && !isDocOnlyUpdate) setDirty(true);
  };

  const save = async (status: Consultation['status'] = clinical.status) => {
    if (isLocked && status !== 'Draft') {
      toast.push('This consultation is finalized and locked. Click "Reopen consultation" to edit.', 'info');
      return;
    }
    try {
      const saved = await repository.saveConsultation(patient.id, department, { ...clinical, status });
      const nextStatus = saved?.status || status;
      setClinical((current) => ({ ...current, ...(saved || {}), status: nextStatus }));
      setIsLocked(nextStatus === 'Finalized');
      setDirty(false);
      setConflictError(false);
      toast.push(status === 'Finalized' ? 'Consultation finalized.' : 'Consultation draft saved.', 'success');
      if (status === 'Finalized') {
        navigate(`/${role}/consultation`);
      }
    } catch (error: any) {
      if (error?.status === 409) {
        if (error?.code === 'VISIT_LOCKED') {
          setIsLocked(true);
          toast.push('This visit is finalized and locked. Click Reopen to edit.', 'error');
          if (clinical.id) {
            repository.getConsultation(clinical.id).then((latest: Consultation) => {
              if (latest) setClinical(latest);
            }).catch(() => {});
          }
        } else if (error?.code === 'CONFLICT') {
          setConflictError(true);
          toast.push('Someone else modified this consultation record. Please reload.', 'error');
        } else {
          toast.push(error?.message || 'Conflict saving consultation.', 'error');
        }
      } else {
        toast.push(error instanceof Error ? error.message : 'Could not save consultation.', 'error');
      }
    }
  };

  const reopen = async () => {
    try {
      const saved = await repository.saveConsultation(patient.id, department, { ...clinical, status: 'Draft' });
      setClinical((current) => ({ ...current, ...(saved || {}), status: 'Draft' }));
      setIsLocked(false);
      setDirty(false);
      toast.push('Consultation reopened as Draft. You can now edit.', 'success');
    } catch (error: any) {
      toast.push(error?.message || 'Could not reopen consultation.', 'error');
    }
  };

  const reloadLatest = async () => {
    try {
      if (clinical.id) {
        const latest = await repository.getConsultation(clinical.id);
        if (latest) {
          setClinical(latest);
          setIsLocked(latest.status === 'Finalized');
          setConflictError(false);
          setDirty(false);
          toast.push('Consultation reloaded with latest version.', 'success');
        }
      }
    } catch (error: any) {
      toast.push(error?.message || 'Could not reload consultation.', 'error');
    }
  };

  const handleCopyPrescription = (items: PrescriptionItem[]) => {
    if (!items || items.length === 0) return;
    const newItems: PrescriptionItem[] = items.map((item, idx) => ({
      ...item,
      id: `RX-${Date.now()}-${idx + 1}`,
    }));
    patch({
      prescription: [...(clinical.prescription || []), ...newItems],
    });
    toast.push(`Copied ${newItems.length} medication(s) to current prescription. View in Prescription tab.`, 'success');
  };

  const changePatient = (id: string) => {
    if (!id) return;
    if (dirty && !window.confirm('Discard unsaved consultation changes and open another patient?')) return;
    navigate(`/${role}/consultation/${id}`);
  };
  const print = (kind: 'clinical' | 'prescription') => {
    document.body.classList.add(kind === 'clinical' ? 'print-clinical' : 'print-prescription');
    window.setTimeout(() => { window.print(); document.body.classList.remove('print-clinical', 'print-prescription'); }, 60);
  };

  return <>
    <PageHeading eyebrow={`${departmentLabel(department)} · Clinical workspace`} title="Consultation" description="Document what the clinician observes and decides; every clinical statement and prescription stays doctor-entered." actions={<><Button variant="ghost" size="small" onClick={() => navigate(`/${role}/consultation`)} icon={<ArrowLeft size={14} />}>Back to queue</Button><Button variant="secondary" size="small" onClick={() => print('clinical')} icon={<Printer size={14} />}>Print summary</Button><Button variant="secondary" size="small" onClick={() => save('Draft')} disabled={isLocked} icon={<Save size={14} />}>Save draft</Button><Button size="small" onClick={() => { if (window.confirm('Finalize this consultation?')) save('Finalized'); }} disabled={isLocked} icon={<CheckCheck size={14} />}>Finalize</Button></>} />
    <div className="doctor-workspace">
      <aside className="stack sticky-card">
        <Card>
          <SectionHeading title="Patient overview" action={<span className="clinical-summary-tag"><FileText size={14} /><Badge tone={clinical.status === 'Finalized' ? 'success' : 'warn'}>{clinical.status}</Badge></span>} />
          <div className="clinical-patient-name"><PatientAvatar name={patient.fullName} /><div><strong>{patient.fullName}</strong><span>{patient.id}</span></div></div>
          <div className="profile-grid compact-profile">
            <div className="profile-info"><span>Age / gender</span><strong>{getAge(patient.dateOfBirth) ?? '—'} years · {patient.gender}</strong></div>
            <div className="profile-info"><span>Phone</span><strong>{patient.phone}</strong></div>
            <div className="profile-info"><span>Area</span><strong>{patient.area || 'Not recorded'}</strong></div>
            <div className="profile-info"><span>Department</span><strong>{departmentLabel(department)}</strong></div>
            <div className="profile-info"><span>Latest visit</span><strong>{previousVisits[0]?.visitedAt ? formatDistanceToNow(new Date(previousVisits[0].visitedAt), { addSuffix: true }) : 'First visit'}</strong></div>
          </div>

          {previousVisits.length > 0 && (
            <div style={{ marginTop: 10, padding: '7px 10px', background: '#F0FDF4', border: '1px solid #BBF7D0', borderRadius: 6, fontSize: '11px', color: '#166534', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span><strong>Returning patient:</strong> {previousVisits.length} previous visit{previousVisits.length === 1 ? '' : 's'} on record</span>
            </div>
          )}

          {explicitVisitId && (
            <div style={{ marginTop: 8, padding: '7px 10px', background: '#FEF3C7', border: '1px solid #FDE68A', borderRadius: 6, fontSize: '11px', color: '#92400E', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span>Viewing historical record ({explicitVisitId})</span>
              <button
                type="button"
                onClick={() => navigate(`/${role}/consultation/${patient.id}`)}
                style={{ background: 'none', border: 'none', color: '#B45309', fontWeight: 700, cursor: 'pointer', textDecoration: 'underline', padding: 0 }}
              >
                Start new visit
              </button>
            </div>
          )}

          <div className="field" style={{ marginTop: 13 }}><label htmlFor="consult-patient">Switch patient</label><select id="consult-patient" className="control" value={patient.id} onChange={(event) => changePatient(event.target.value)}>{patients.map((entry) => <option key={entry.id} value={entry.id}>{entry.fullName} · {entry.id}</option>)}</select></div>
        </Card>
        <Card>
          <SectionHeading
            title="Reception-entered vitals"
            subtitle="Recorded at reception; doctor can review & edit."
            action={
              <Button
                size="small"
                variant="ghost"
                type="button"
                onClick={() => setEditingVitals(!editingVitals)}
                icon={editingVitals ? <Check size={13} /> : <Edit2 size={13} />}
              >
                {editingVitals ? 'Done' : 'Edit'}
              </Button>
            }
          />
          {!editingVitals ? (
            <div
              className="vitals-grid"
              onClick={() => setEditingVitals(true)}
              title="Click to edit vitals"
              style={{ cursor: 'pointer' }}
            >
              {[
                ['BP', clinical.vitals.bloodPressure],
                ['Pulse', clinical.vitals.pulse],
                ['Temp', clinical.vitals.temperature],
                ['Height (cm)', clinical.vitals.height],
                ['Weight (kg)', clinical.vitals.weight],
                ['SpO₂', clinical.vitals.oxygenSaturation],
              ].map(([label, value]) => (
                <div className="vital-tile" key={label}>
                  <span>{label}</span>
                  <strong>{value || '—'}</strong>
                </div>
              ))}
              <div className="vital-tile" style={{ gridColumn: '1 / -1' }}>
                <span>BMI (kg/m²) · Auto-calculated</span>
                <BmiBadge
                  bmi={liveVitalsBmi.bmi}
                  category={liveVitalsBmi.category}
                  ageYears={liveVitalsBmi.ageYears}
                  compact
                />
              </div>
            </div>
          ) : (
            <div className="form-grid two" style={{ gap: '6px' }}>
              <div className="field">
                <label style={{ fontSize: '10px', color: 'var(--muted)', display: 'block', marginBottom: '2px' }}>Blood pressure</label>
                <input
                  id="workspace-vital-bp"
                  className="control"
                  style={{ padding: '3px 6px', fontSize: '11px', height: '28px' }}
                  placeholder="e.g. 118/76"
                  value={clinical.vitals.bloodPressure}
                  onChange={(e) => patch({ vitals: { ...clinical.vitals, bloodPressure: e.target.value } })}
                />
              </div>
              <div className="field">
                <label style={{ fontSize: '10px', color: 'var(--muted)', display: 'block', marginBottom: '2px' }}>Pulse</label>
                <input
                  id="workspace-vital-pulse"
                  className="control"
                  style={{ padding: '3px 6px', fontSize: '11px', height: '28px' }}
                  placeholder="e.g. 72 bpm"
                  value={clinical.vitals.pulse}
                  onChange={(e) => patch({ vitals: { ...clinical.vitals, pulse: e.target.value } })}
                />
              </div>
              <div className="field">
                <label style={{ fontSize: '10px', color: 'var(--muted)', display: 'block', marginBottom: '2px' }}>Temperature</label>
                <input
                  id="workspace-vital-temp"
                  className="control"
                  style={{ padding: '3px 6px', fontSize: '11px', height: '28px' }}
                  placeholder="e.g. 36.8 °C"
                  value={clinical.vitals.temperature}
                  onChange={(e) => patch({ vitals: { ...clinical.vitals, temperature: e.target.value } })}
                />
              </div>
              <div className="field">
                <label style={{ fontSize: '10px', color: 'var(--muted)', display: 'block', marginBottom: '2px' }}>SpO₂</label>
                <input
                  id="workspace-vital-spo2"
                  className="control"
                  style={{ padding: '3px 6px', fontSize: '11px', height: '28px' }}
                  placeholder="e.g. 98%"
                  value={clinical.vitals.oxygenSaturation}
                  onChange={(e) => patch({ vitals: { ...clinical.vitals, oxygenSaturation: e.target.value } })}
                />
              </div>
              <div className="field">
                <label style={{ fontSize: '10px', color: 'var(--muted)', display: 'block', marginBottom: '2px' }}>Height (cm)</label>
                <input
                  id="workspace-vital-height"
                  className="control"
                  style={{ padding: '3px 6px', fontSize: '11px', height: '28px' }}
                  placeholder="e.g. 168"
                  value={clinical.vitals.height}
                  onChange={(e) => patch({ vitals: { ...clinical.vitals, height: e.target.value } })}
                />
              </div>
              <div className="field">
                <label style={{ fontSize: '10px', color: 'var(--muted)', display: 'block', marginBottom: '2px' }}>Weight (kg)</label>
                <input
                  id="workspace-vital-weight"
                  className="control"
                  style={{ padding: '3px 6px', fontSize: '11px', height: '28px' }}
                  placeholder="e.g. 64"
                  value={clinical.vitals.weight}
                  onChange={(e) => patch({ vitals: { ...clinical.vitals, weight: e.target.value } })}
                />
              </div>
              <div className="span-2" style={{ gridColumn: '1 / -1' }}>
                <BmiReadOnlyField
                  id="workspace-vital-bmi"
                  bmi={liveVitalsBmi.bmi}
                  category={liveVitalsBmi.category}
                  ageYears={liveVitalsBmi.ageYears}
                  compact
                />
              </div>
            </div>
          )}
        </Card>
        <Card><SectionHeading title="Visit context" /><div className="metric-list"><div className="metric-line"><span>Allergies</span><strong>{clinical.allergies || 'Not recorded'}</strong></div><div className="metric-line"><span>Follow-up</span><strong>{clinical.followUpDate ? dateLabel(`${clinical.followUpDate}T00:00:00`) : 'Not set'}</strong></div></div></Card>
      </aside>
      <section className="clinical-main">
        {/* Always-visible Past History Summary Strip */}
        <div
          data-testid="past-history-summary-strip"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            flexWrap: 'wrap',
            padding: '8px 12px',
            marginBottom: '10px',
            borderRadius: '8px',
            background: '#F8FAFC',
            border: '1px solid var(--line)',
          }}
        >
          <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--navy)' }}>Background:</span>
          {!clinical.pastHistoryReviewedAt && (
            <button
              type="button"
              onClick={() => setTab('Past History')}
              style={{ background: 'transparent', border: 0, padding: 0, cursor: 'pointer' }}
            >
              <Badge tone="warn">Past history not reviewed</Badge>
            </button>
          )}
          {criticalBadges.map((b) => (
            <button
              key={b.key}
              type="button"
              onClick={() => setTab('Past History')}
              style={{ background: 'transparent', border: 0, padding: 0, cursor: 'pointer' }}
            >
              <Badge tone={b.tone}>{b.label}</Badge>
            </button>
          ))}
          {clinical.pastHistoryReviewedAt && criticalBadges.length === 0 && (
            <span style={{ fontSize: '12px', color: 'var(--muted)' }}>Reviewed · no critical flags</span>
          )}
          {liveVitalsBmi.bmi !== null && (
            <span
              title={BMI_TOOLTIP_TEXT}
              style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
              aria-label={liveVitalsBmi.category ? `BMI ${formatBmiValue(liveVitalsBmi.bmi)}, ${liveVitalsBmi.category.label}` : `BMI ${formatBmiValue(liveVitalsBmi.bmi)}`}
            >
              <Badge tone={liveVitalsBmi.category?.tone ?? 'neutral'}>
                BMI {formatBmiValue(liveVitalsBmi.bmi)}{liveVitalsBmi.category ? ` · ${liveVitalsBmi.category.label}` : ''}
              </Badge>
            </span>
          )}
        </div>
        <Tabs idPrefix="clinical" ariaLabel="Consultation sections" items={dynamicTabOptions} selected={tab} onChange={setTab} className="clinical-tabs" />
        {isLocked && (
          <div className="status-strip" role="alert" style={{ background: '#FEF3C7', color: '#92400E', padding: '10px 14px', borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
            <span>This consultation is Finalized and locked against modifications.</span>
            <Button size="small" variant="secondary" onClick={reopen}>Reopen consultation</Button>
          </div>
        )}
        {conflictError && (
          <div className="status-strip" role="alert" style={{ background: '#FEE2E2', color: '#991B1B', padding: '10px 14px', borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
            <span>Someone else changed this consultation record since you opened it.</span>
            <Button size="small" variant="secondary" onClick={reloadLatest}>Reload latest version</Button>
          </div>
        )}
        {dirty && !isLocked && !conflictError && <div className="status-strip" role="status"><ClipboardList size={14} /> You have unsaved changes. Save draft to keep them in the record.</div>}
        <TabPanel idPrefix="clinical" selected={tab} className="clinical-tab-content">
          {tab === 'Past History' && (
            <PastHistoryPanel
              patient={patient}
              data={isLocked && clinical.pastHistorySnapshot ? clinical.pastHistorySnapshot : phResp.data}
              version={phResp.version}
              updatedAt={phResp.updatedAt}
              updatedByName={phResp.updatedByName}
              catalog={phCatalog}
              examRegions={examRegions}
              visitId={clinical.id}
              isVisitFinalized={isLocked}
              reviewedAt={clinical.pastHistoryReviewedAt}
              reviewedByName={clinical.pastHistoryReviewedByName}
              conflictError={phConflictError}
              saveStatus={phSaveStatus}
              onChangeData={(nextData: PastHistoryData) => {
                setPhResp((prev) => ({ ...prev, data: nextData }));
                setPhDirty(true);
              }}
              onReloadLatest={reloadPastHistory}
              onMarkReviewed={handleMarkPastHistoryReviewed}
            />
          )}
          {tab === 'Clinical Assessment' && (
            <ClinicalNotesPanel
              department={department}
              consultation={clinical}
              onChange={patch}
              previousVisits={previousVisits}
              onCopyPrescription={handleCopyPrescription}
              onOpenDocumentsTab={() => {
                setHighlightedOrderId(null);
                setTab('Documents');
              }}
              onJumpToOrder={(orderId) => {
                setHighlightedOrderId(orderId);
                setTab('Documents');
              }}
              patient={patient}
              bmiScheme={state.bmiScheme}
            />
          )}
          {tab === 'Prescription' && (
            <PrescriptionPanel
              consultation={clinical}
              onChange={patch}
              onPrint={() => print('prescription')}
              department={department}
              pastHistoryData={activeSummaryData}
              allergySynonyms={phCatalog?.allergySynonyms}
            />
          )}
          {tab === 'Documents' && (
            <DocumentsPanel
              patientId={patient.id}
              department={department}
              documents={clinical.documents}
              onChange={(documents) => {
                const rxDocs = documents.filter((d) => (d.category || '').toLowerCase() === 'prescription');
                patch({
                  documents,
                  prescriptionImages: rxDocs.map((d) => ({
                    id: d.id,
                    name: d.name,
                    mimeType: d.mimeType,
                    size: d.size,
                    uploadedAt: d.uploadedAt,
                    url: d.url,
                    dataUrl: d.dataUrl,
                  })),
                });
              }}
              visitId={clinical.id}
              orders={clinical.investigationOrders ?? []}
              isVisitFinalized={isLocked}
              highlightedOrderId={highlightedOrderId}
              onEnsureVisitSaved={async () => {
                try {
                  const saved = await repository.saveConsultation(patient.id, department, { ...clinical, status: clinical.status || 'Draft' });
                  if (saved) {
                    setClinical((current) => ({ ...current, ...saved }));
                    setDirty(false);
                    return { visitId: saved.id, orders: saved.investigationOrders ?? [] };
                  }
                } catch (err: any) {
                  toast.push(err?.message || 'Could not save draft.', 'error');
                }
                return null;
              }}
              onSkipOrder={async (targetVisitId, orderId, skipped, reason) => {
                const updated = await hospitalApi.updateInvestigationOrderSkip(targetVisitId, orderId, skipped, reason);
                if (targetVisitId === clinical.id) {
                  setClinical(updated);
                }
                toast.push(skipped ? 'Requested report skipped.' : 'Requested report restored.');
              }}
              onRefreshVisit={async () => {
                if (clinical.id && !clinical.id.startsWith('DRAFT-') && repository.getConsultation) {
                  const latest = await repository.getConsultation(clinical.id);
                  if (latest) setClinical(latest);
                }
              }}
            />
          )}
          {tab === 'Follow-up' && <DoctorFollowUpPanel patientId={patient.id} department={department} doctor={doctorNames[department]} consultation={clinical} onChange={patch} />}
        </TabPanel>
        <div className="clinical-bottom-actions"><span className="field-hint">Saved in clinic database · consultation records locked once finalized.</span><div className="button-row"><Button variant="secondary" onClick={() => save('Draft')} disabled={isLocked} icon={<Save size={14} />}>Save draft</Button><Button onClick={() => {
          if (!clinical.pastHistoryReviewedAt || pendingReportsCount > 0) {
            setFinalizePendingModalOpen(true);
            return;
          }
          if (window.confirm('Finalize this consultation?')) save('Finalized');
        }} disabled={isLocked} icon={<CheckCheck size={14} />}>Save as finalized</Button></div></div>
        <Modal
          open={finalizePendingModalOpen}
          onClose={() => setFinalizePendingModalOpen(false)}
          title="Before finalizing consultation"
        >
          <div className="stack" style={{ gap: '12px' }}>
            {!clinical.pastHistoryReviewedAt && (
              <p style={{ margin: 0, fontSize: '13.5px', color: '#92400E' }}>
                Past history has not been reviewed for this visit.
              </p>
            )}
            {pendingReportsCount > 0 && (
              <p style={{ margin: 0, fontSize: '13.5px', color: '#334155' }}>
                {pendingReportsCount} requested report{pendingReportsCount === 1 ? ' is' : 's are'} still pending. You can upload them later.
              </p>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', flexWrap: 'wrap' }}>
              {!clinical.pastHistoryReviewedAt && (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    setFinalizePendingModalOpen(false);
                    setTab('Past History');
                  }}
                >
                  Go to Past History
                </Button>
              )}
              {pendingReportsCount > 0 && (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    setFinalizePendingModalOpen(false);
                    setTab('Documents');
                  }}
                >
                  Go to Documents
                </Button>
              )}
              <Button
                type="button"
                onClick={() => {
                  setFinalizePendingModalOpen(false);
                  save('Finalized');
                }}
              >
                Continue &amp; Finalize
              </Button>
            </div>
          </div>
        </Modal>
      </section>
    </div>
    {/* Printable Consultation Summary Sheet */}
    <section className="print-sheet clinical-print-sheet" aria-label="Printable consultation summary">
      <PrintLetterhead
        department={department}
        documentTitle="OUTPATIENT CONSULTATION CASE STUDY & CLINICAL RECORD"
        documentSubTitle="Official Clinical Consultation & Case Record · OrthoNova Clinic"
      />
      <PrintPatientMeta
        patient={patient}
        visitedAt={clinical.visitedAt}
        doctorName={doctorNames[department]}
        tokenOrVisitLabel={`Visit ${clinical.id}${activeQueue?.token ? ` · Token ${activeQueue.token}` : ''} · ${clinical.status}`}
      />

      {clinical.diagnosis && (
        <div className="print-diagnosis-banner">
          <span className="print-diag-label">Clinical Diagnosis:</span>
          <strong className="print-diag-value">{clinical.diagnosis}</strong>
        </div>
      )}

      <PrintVitalsPanel
        vitals={clinical.vitals}
        patientDob={patient.dateOfBirth}
        visitedAt={clinical.visitedAt}
        bmiScheme={state.bmiScheme}
      />

      <div className="print-notes-section">
        {clinical.symptoms && (
          <div className="print-block">
            <div className="print-block-heading">Chief Complaints & Presenting Symptoms</div>
            <p className="print-block-content">{clinical.symptoms}</p>
          </div>
        )}

        {(() => {
          const snap = clinical.pastHistorySnapshot || (phResp.updatedAt ? phResp.data : null);
          if (!snap) {
            return (
              <>
                {clinical.medicalHistory && (
                  <div className="print-block">
                    <div className="print-block-heading">Relevant Medical / Surgical History</div>
                    <p className="print-block-content">{clinical.medicalHistory}</p>
                  </div>
                )}
                <div className="print-block">
                  <div className="print-block-heading">Allergies &amp; Drug Reactions</div>
                  <p className={`print-block-content${clinical.allergies ? ' print-allergy-alert' : ''}`}>
                    {clinical.allergies ? clinical.allergies : 'No known drug allergies (NKDA)'}
                  </p>
                </div>
              </>
            );
          }
          return (
            <div className="print-block">
              <div className="print-block-heading">Past History</div>
              {(snap.allergies.noKnownAllergies || snap.allergies.items.length > 0) && (
                <p className={`print-block-content${snap.allergies.items.length ? ' print-allergy-alert' : ''}`}>
                  <strong>Allergies:</strong>{' '}
                  {snap.allergies.noKnownAllergies
                    ? 'No known allergies'
                    : snap.allergies.items
                        .map((a) => `${a.substance}${a.reaction ? ` (${a.reaction})` : ''}${a.severity ? ` [${a.severity}]` : ''}`)
                        .join('; ')}
                </p>
              )}
              {snap.medical.status === 'has_entries' && snap.medical.items.length > 0 && (
                <p className="print-block-content">
                  <strong>Medical:</strong>{' '}
                  {snap.medical.items.map((m) => `${m.otherText || m.label}${m.since ? ` (since ${m.since})` : ''}`).join(', ')}
                </p>
              )}
              {snap.surgical.status === 'has_entries' && snap.surgical.items.length > 0 && (
                <p className="print-block-content">
                  <strong>Surgical:</strong>{' '}
                  {snap.surgical.items.map((s) => `${s.operationLabel}${s.site ? ` (${s.side} ${s.site})` : ''}${s.year ? ` [${s.year}]` : ''}${s.implantPresent ? ' [Implant]' : ''}`).join('; ')}
                </p>
              )}
              {snap.injuries.status === 'has_entries' && snap.injuries.items.length > 0 && (
                <p className="print-block-content">
                  <strong>Previous injuries:</strong>{' '}
                  {snap.injuries.items.map((i) => `${i.injuryTypeLabel} (${i.side} ${i.site})`).join('; ')}
                </p>
              )}
              {snap.drugs.status === 'has_entries' && (snap.drugs.items.length > 0 || snap.drugs.medicines.length > 0) && (
                <p className="print-block-content">
                  <strong>Current medications:</strong>{' '}
                  {[...snap.drugs.items.map((d) => d.label), ...snap.drugs.medicines.map((m) => `${m.name} ${m.dose || ''}`.trim())].join(', ')}
                </p>
              )}
              {snap.family.status === 'has_entries' && snap.family.items.length > 0 && (
                <p className="print-block-content">
                  <strong>Family history:</strong>{' '}
                  {snap.family.items.map((f) => `${f.otherText || f.label}${f.who ? ` (${f.who})` : ''}`).join(', ')}
                </p>
              )}
            </div>
          );
        })()}

        {(clinical.examinationFindings?.length || clinical.examination) && (
          <div className="print-block">
            <div className="print-block-heading">Physical Examination &amp; Clinical Observations</div>
            {clinical.examinationFindings?.length ? (
              <ul style={{ margin: 0, paddingLeft: '18px' }}>
                {clinical.examinationFindings.map((f) => (
                  <li key={f.id}>
                    {f.pathLabels?.summary || f.regionCode}
                    {f.redFlag ? ' [Urgent attention]' : ''}
                    {f.notes ? ` — ${f.notes}` : ''}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="print-block-content">{clinical.examination}</p>
            )}
          </div>
        )}

        {department === 'orthopaedics' && (clinical.painLocation || clinical.side) && (
          <div className="print-block">
            <div className="print-block-heading">Orthopaedic Body Region Assessment</div>
            <p className="print-block-content">
              <strong>Region:</strong> {clinical.painLocation || 'General musculoskeletal'} · <strong>Side:</strong> {clinical.side || 'Not specified'}
            </p>
          </div>
        )}

        {clinical.assessment && (
          <div className="print-block">
            <div className="print-block-heading">Clinical Assessment & Doctor Notes</div>
            <p className="print-block-content">{clinical.assessment}</p>
          </div>
        )}

        {(clinical.investigationOrders?.length || clinical.investigation) && (
          <div className="print-block">
            <div className="print-block-heading">Investigations &amp; Diagnostic Tests Advised</div>
            {clinical.investigationOrders?.length ? (
              <ul style={{ margin: 0, paddingLeft: '18px' }}>
                {clinical.investigationOrders.map((ord) => {
                  const part = [ord.side, ord.bodyPart].filter(Boolean).join(' ');
                  const hasDoc = (clinical.documents ?? []).some((d) => d.investigationOrderId === ord.id);
                  const ordStatus = hasDoc ? 'Received' : ord.skipped ? 'Skipped' : 'Pending';
                  return (
                    <li key={ord.id}>
                      {ord.name}{part ? ` (${part})` : ''} — [{ordStatus}]{ord.skipped && ord.skippedReason ? ` (${ord.skippedReason})` : ''}{ord.note ? ` · ${ord.note}` : ''}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="print-block-content">{clinical.investigation}</p>
            )}
          </div>
        )}

        {clinical.treatmentPlan && (
          <div className="print-block">
            <div className="print-block-heading">Treatment Plan & Medical Advice</div>
            <p className="print-block-content">{clinical.treatmentPlan}</p>
          </div>
        )}
      </div>



      {clinical.documents && clinical.documents.length > 0 && (
        <div className="print-block print-no-break" style={{ marginTop: 14 }}>
          <div className="print-block-heading">Attached Diagnostic Documents & Medical Imaging ({clinical.documents.length})</div>
          <div className="print-documents-grid">
            {clinical.documents.map((doc, idx) => (
              <div key={doc.id || idx} className="print-document-tile">
                <strong>{doc.name}</strong>
                <span>Category: {doc.category || 'Diagnostic'} · {doc.uploadedAt ? dateLabel(doc.uploadedAt, 'd MMM yyyy') : ''}</span>
                {doc.size ? <span>Size: {(doc.size / 1024).toFixed(0)} KB</span> : null}
              </div>
            ))}
          </div>
        </div>
      )}

      {clinical.followUpDate && (
        <div className="print-followup-banner print-no-break" style={{ marginTop: 14 }}>
          <span className="print-followup-label">Next Follow-Up / Review:</span>
          <strong className="print-followup-value">{dateLabel(clinical.followUpDate, 'EEEE, d MMMM yyyy')}</strong>
        </div>
      )}

      <PrintDoctorSignatureBlock
        doctorName={doctorNames[department]}
        department={department}
        date={clinical.visitedAt}
      />
    </section>

    {/* Printable Prescription Sheet */}
    <section className="print-sheet prescription-print-sheet" aria-label="Printable prescription">
      <PrintLetterhead
        department={department}
        documentTitle="PRESCRIPTION / MEDICAL ORDER"
        documentSubTitle="Outpatient Pharmacy Dispensation & Administration Record"
      />
      <PrintPatientMeta
        patient={patient}
        visitedAt={clinical.visitedAt}
        doctorName={doctorNames[department]}
        tokenOrVisitLabel={`Visit ${clinical.id}${activeQueue?.token ? ` · Token ${activeQueue.token}` : ''} · Medical Prescription (Rx)`}
      />

      {clinical.diagnosis && (
        <div className="print-diagnosis-banner">
          <span className="print-diag-label">Clinical Indication / Diagnosis:</span>
          <strong className="print-diag-value">{clinical.diagnosis}</strong>
        </div>
      )}

      <PrintRxTable items={clinical.prescription} />

      {clinical.prescriptionImages && clinical.prescriptionImages.length > 0 && (
        <div className="print-prescription-images-wrap">
          <div className="print-block-heading">Prescription Attachments / Scanned Pages</div>
          <div className="print-prescription-images-grid">
            {clinical.prescriptionImages.map((img, i) => {
              const isPdf = img.mimeType === 'application/pdf' || img.name.toLowerCase().endsWith('.pdf');
              return (
                <div key={img.id} className="print-prescription-img-tile">
                  {isPdf ? (
                    <div style={{ padding: '20px 10px', textAlign: 'center', background: '#F8FAFC', borderRadius: 4, border: '1px solid #CBD5E1' }}>
                      <span style={{ fontWeight: 700, color: '#DC2626', fontSize: 13, display: 'block' }}>[PDF Attachment]</span>
                      <p style={{ margin: '6px 0 0', fontSize: 11, color: '#334155' }}>{img.name}</p>
                    </div>
                  ) : (
                    <AuthImage doc={img} alt={img.name} />
                  )}
                  <span>Attachment {i + 1}: {img.name}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {(clinical.investigationOrders?.length || clinical.investigation) && (
        <div className="print-block print-no-break" style={{ marginTop: 12 }}>
          <div className="print-block-heading">Investigations &amp; Diagnostic Tests Advised</div>
          {clinical.investigationOrders?.length ? (
            <ul style={{ margin: 0, paddingLeft: '18px' }}>
              {clinical.investigationOrders.map((ord) => {
                const part = [ord.side, ord.bodyPart].filter(Boolean).join(' ');
                return (
                  <li key={ord.id}>
                    {ord.name}{part ? ` (${part})` : ''}{ord.note ? ` — ${ord.note}` : ''}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="print-block-content">{clinical.investigation}</p>
          )}
        </div>
      )}

      {clinical.treatmentPlan && (
        <div className="print-block print-no-break" style={{ marginTop: 12 }}>
          <div className="print-block-heading">Advice & Instructions</div>
          <p className="print-block-content">{clinical.treatmentPlan}</p>
        </div>
      )}

      <PrintDoctorSignatureBlock
        doctorName={doctorNames[department]}
        department={department}
        date={clinical.visitedAt}
      />
    </section>
  </>;
}
