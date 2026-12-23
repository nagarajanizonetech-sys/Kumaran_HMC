import { Fragment, useEffect, useMemo, useState } from 'react';
import { format, isSameDay, startOfDay } from 'date-fns';
import { ArrowLeft, ArrowRight, CalendarDays, Check, Clock3, Edit2, FileUp, Plus, Search, UserRoundPlus } from 'lucide-react';
import { EditQueueModal } from './EditQueueModal';
import { useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { patientSchema } from '../../schemas/forms';
import type { Department, Gender, QueueEntry, VisitType, Vitals } from '../../types/domain';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { useToast } from '../../components/ui/Toast';
import { dateLabel } from '../../utils/format';
import { matchesPatient } from '../../utils/patientSearch';
import { PageHeading, PatientAvatar } from '../../components/shared/Primitives';
import { Badge, statusTone } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, SectionHeading } from '../../components/ui/Card';
import { PatientDocumentsModal } from '../../components/shared/PatientDocumentsModal';
import { EmptyState } from '../../components/ui/EmptyState';
import { Field, TextAreaField } from '../../components/ui/Field';
import { TablePagination, usePagination } from '../../components/ui/Pagination';
import { BmiReadOnlyField } from '../../components/shared/BmiBadge';
import { resolveDisplayBmi } from '../../utils/bmi';
import { fetchDoctors, getDoctorsByDepartment } from '../../services/doctors/doctorService';
import { requestJson } from '../../services/api/httpClient';
import type { Patient } from '../../types/domain';
const defaults = { fullName: '', dateOfBirth: '', gender: 'Male' as Gender, phone: '', email: '', address: '', area: '', emergencyContact: '' };
const blankVitals = (): Vitals => ({ bloodPressure: '', pulse: '', temperature: '', height: '', weight: '', oxygenSaturation: '' });
type EditableVitalKey = 'bloodPressure' | 'pulse' | 'temperature' | 'height' | 'weight' | 'oxygenSaturation';
const vitalFields: { key: EditableVitalKey; label: string; placeholder: string }[] = [
  { key: 'bloodPressure', label: 'Blood pressure', placeholder: 'e.g. 118/76' },
  { key: 'pulse', label: 'Pulse', placeholder: 'e.g. 72 bpm' },
  { key: 'temperature', label: 'Temperature', placeholder: 'e.g. 36.8 °C' },
  { key: 'height', label: 'Height (cm)', placeholder: 'e.g. 168' },
  { key: 'weight', label: 'Weight (kg)', placeholder: 'e.g. 64' },
  { key: 'oxygenSaturation', label: 'Oxygen saturation', placeholder: 'e.g. 98%' },
];

export function QueuePage() {
  const { state, repository } = useHospitalData();
  const toast = useToast();
  const navigate = useNavigate();
  const [orthoDoctors, setOrthoDoctors] = useState<string[]>(() => getDoctorsByDepartment('orthopaedics'));
  const [areaSuggestions, setAreaSuggestions] = useState<{ area: string; count: number }[]>([]);
  const doctors: Record<Department, string[]> = useMemo(() => ({
    orthopaedics: orthoDoctors,
  }), [orthoDoctors]);

  useEffect(() => {
    const repo = repository as any;
    if (repo?.listPatientAreas) {
      repo.listPatientAreas().then((items: { area: string; count: number }[]) => setAreaSuggestions(items || [])).catch(() => {});
    }
  }, [repository, state.patients.length]);

  const [flow, setFlow] = useState<'existing' | 'new' | null>(null);
  const [search, setSearch] = useState('');
  const [patientSearch, setPatientSearch] = useState('');
  const [selectedPatient, setSelectedPatient] = useState('');
  const [department] = useState<Department>('orthopaedics');
  const [doctor, setDoctor] = useState(() => getDoctorsByDepartment('orthopaedics')[0]);
  const [visitType, setVisitType] = useState<VisitType>('Follow-up');
  const [note, setNote] = useState('');
  const [vitals, setVitals] = useState<Vitals>(blankVitals);

  useEffect(() => {
    fetchDoctors().then(() => {
      setOrthoDoctors(getDoctorsByDepartment('orthopaedics'));
      setDoctor(getDoctorsByDepartment('orthopaedics')[0]);
    });
  }, []);
  const [doctorFilter, setDoctorFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [dateFilter, setDateFilter] = useState(format(new Date(), 'yyyy-MM-dd'));
  const [documentQueueEntry, setDocumentQueueEntry] = useState<QueueEntry | null>(null);
  const [editingQueueEntry, setEditingQueueEntry] = useState<QueueEntry | null>(null);
  const { register, handleSubmit, setError, watch, formState: { errors, isSubmitting }, reset } = useForm({ resolver: zodResolver(patientSchema), defaultValues: defaults });
  const newPatientDob = watch('dateOfBirth');
  const activeVitalDob = flow === 'new'
    ? newPatientDob
    : state.patients.find((p) => p.id === selectedPatient)?.dateOfBirth;
  const queueLiveBmi = useMemo(
    () => resolveDisplayBmi(vitals, { birthDate: activeVitalDob, scheme: state.bmiScheme }),
    [vitals, activeVitalDob, state.bmiScheme],
  );
  const possiblePatients = useMemo(() => state.patients.filter((patient) => matchesPatient(patient, patientSearch)), [state.patients, patientSearch]);
  const filtered = useMemo(() => state.queue.filter((item) => {
    const patient = state.patients.find((person) => person.id === item.patientId);
    const matchesQuery = !search || (patient ? matchesPatient(patient, search) : false) || item.token.toLowerCase().includes(search.toLowerCase());
    const matchesDoctor = doctorFilter === 'all' || item.doctor === doctorFilter;
    const matchesStatus = statusFilter === 'all' || item.status === statusFilter;
    const matchesDate = !dateFilter || isSameDay(new Date(item.arrivalAt), startOfDay(new Date(`${dateFilter}T00:00:00`)));
    return matchesQuery && matchesDoctor && matchesStatus && matchesDate;
  }), [dateFilter, doctorFilter, search, state.patients, state.queue, statusFilter]);
  const { page, setPage, pageSize, setPageSize, pagedItems, total } = usePagination(filtered, 6);
  const allDoctors = [...new Set(state.queue.map((item) => item.doctor))];

  const phoneRegister = register('phone');

  const handlePhoneChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const digitsOnly = e.target.value.replace(/\D/g, '').slice(0, 10);
    e.target.value = digitsOnly;
    phoneRegister.onChange(e);
  };

  const handlePhonePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 10);
    const input = e.currentTarget;
    const currentVal = input.value || '';
    const start = input.selectionStart ?? currentVal.length;
    const end = input.selectionEnd ?? currentVal.length;
    const nextVal = (currentVal.slice(0, start) + pasted + currentVal.slice(end)).replace(/\D/g, '').slice(0, 10);
    input.value = nextVal;
    phoneRegister.onChange({
      target: { name: 'phone', value: nextVal },
    } as unknown as React.ChangeEvent<HTMLInputElement>);
  };

  const emergencyRegister = register('emergencyContact');

  const handleEmergencyChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const digitsOnly = e.target.value.replace(/\D/g, '').slice(0, 10);
    e.target.value = digitsOnly;
    emergencyRegister.onChange(e);
  };

  const handleEmergencyPaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 10);
    const input = e.currentTarget;
    const currentVal = input.value || '';
    const start = input.selectionStart ?? currentVal.length;
    const end = input.selectionEnd ?? currentVal.length;
    const nextVal = (currentVal.slice(0, start) + pasted + currentVal.slice(end)).replace(/\D/g, '').slice(0, 10);
    input.value = nextVal;
    emergencyRegister.onChange({
      target: { name: 'emergencyContact', value: nextVal },
    } as unknown as React.ChangeEvent<HTMLInputElement>);
  };

  const addExisting = async () => {
    if (!selectedPatient) { toast.push('Choose an existing patient before adding to the queue.', 'error'); return; }
    try {
      const effectiveDoctor = doctor || doctors[department]?.[0] || getDoctorsByDepartment(department)[0];
      await repository.addQueueEntry({ patientId: selectedPatient, department, doctor: effectiveDoctor, visitType, note, vitals });
      toast.push('Patient added to the queue.', 'success');
      setFlow(null); setSelectedPatient(''); setPatientSearch(''); setNote(''); setVitals(blankVitals());
    } catch (error) { toast.push(error instanceof Error ? error.message : 'Could not add patient.', 'error'); }
  };
  const applyServerFieldErrors = (err: any): boolean => {
    const fields = err?.details?.fields as Record<string, string[] | string> | undefined;
    if (!fields || typeof fields !== 'object') return false;
    let applied = false;
    for (const [field, messages] of Object.entries(fields)) {
      const msg = Array.isArray(messages) ? messages[0] : String(messages);
      if (msg) {
        setError(field as any, { type: 'server', message: msg });
        applied = true;
      }
    }
    return applied;
  };

  const addNew = handleSubmit(async (values) => {
    try {
      const effectiveDoctor = doctor || doctors[department]?.[0] || getDoctorsByDepartment(department)[0];
      await repository.addPatientAndQueue({
        ...values,
        email: values.email || undefined,
        emergencyContact: values.emergencyContact || undefined,
        department,
        doctor: effectiveDoctor,
        visitType,
        note,
        vitals,
      });
      toast.push(`Patient registered and added to the queue.`, 'success');
      reset(defaults); setFlow(null); setNote(''); setVitals(blankVitals());
    } catch (error: any) {
      if (error?.status === 409 && error?.code === 'POSSIBLE_DUPLICATE') {
        const confirmForce = window.confirm(
          `A patient with this phone or similar details already exists (${error.details?.existingPatient?.id || 'Existing patient'}). Register anyway?`
        );
        if (confirmForce) {
          try {
            const effectiveDoctor = doctor || doctors[department]?.[0] || getDoctorsByDepartment(department)[0];
            const patient = await requestJson<Patient>('/patients?force=true', {
              method: 'POST',
              body: JSON.stringify({
                fullName: values.fullName,
                dateOfBirth: values.dateOfBirth,
                gender: values.gender,
                phone: values.phone,
                email: values.email || undefined,
                address: values.address,
                area: values.area,
                emergencyContact: values.emergencyContact || undefined,
                department,
              }),
            });
            await repository.addQueueEntry({
              patientId: patient.id,
              department,
              doctor: effectiveDoctor,
              visitType,
              note,
              vitals,
            });
            toast.push(`Patient ${patient.id} registered and added to queue.`, 'success');
            reset(defaults); setFlow(null); setNote(''); setVitals(blankVitals());
            return;
          } catch (retryErr: any) {
            applyServerFieldErrors(retryErr);
            toast.push(retryErr?.message || 'Could not register patient.', 'error');
            return;
          }
        }
      } else {
        applyServerFieldErrors(error);
        toast.push(error instanceof Error ? error.message : 'Could not register patient.', 'error');
      }
    }
  });
  const handleSaveEditQueue = async (updatedData: {
    id: string;
    department: Department;
    doctor: string;
    visitType: VisitType;
    status: QueueEntry['status'];
    note?: string;
    vitals?: Vitals;
    patientPhone?: string;
    patientAddress?: string;
  }) => {
    try {
      await repository.updateQueueEntry(updatedData.id, {
        department: updatedData.department,
        doctor: updatedData.doctor,
        visitType: updatedData.visitType,
        status: updatedData.status,
        note: updatedData.note,
        vitals: updatedData.vitals,
        patientPhone: updatedData.patientPhone,
        patientAddress: updatedData.patientAddress,
      });
      toast.push('Queue entry updated successfully.', 'success');
      setEditingQueueEntry(null);
    } catch (err: any) {
      toast.push(err?.message || 'Could not update queue entry.', 'error');
    }
  };

  const setStatus = async (id: string, status: 'Waiting' | 'Consulting' | 'Completed') => {
    try {
      await repository.updateQueueEntry(id, status);
      toast.push(`Queue status updated to ${status.toLowerCase()}.`, 'success');
    } catch (error: any) {
      if (error?.status === 409 || error?.code === 'INVALID_TRANSITION') {
        toast.push('Cannot transition queue entry: this status change is not allowed.', 'error');
      } else {
        toast.push(error instanceof Error ? error.message : 'Could not update queue.', 'error');
      }
    }
  };
  const dateMove = (days: number) => { const date = new Date(`${dateFilter}T00:00:00`); date.setDate(date.getDate() + days); setDateFilter(format(date, 'yyyy-MM-dd')); };

  return <>
    <PageHeading eyebrow="Reception · Patient flow" title="Manage the queue" description="Check in an existing patient or register a new visitor, then keep the care team in sync." />
    <div className="queue-actions"><button className={`queue-action${flow === 'existing' ? ' selected' : ''}`} onClick={() => setFlow(flow === 'existing' ? null : 'existing')} type="button"><span className="queue-action-icon"><Search size={18} /></span><span><strong>Existing patient</strong><small>Search by ID, name, or phone</small></span><ArrowRight size={16} /></button><button className={`queue-action${flow === 'new' ? ' selected' : ''}`} onClick={() => setFlow(flow === 'new' ? null : 'new')} type="button"><span className="queue-action-icon"><UserRoundPlus size={18} /></span><span><strong>New patient</strong><small>Register and add a queue entry</small></span><Plus size={17} /></button></div>
    {flow && <Card className="queue-flow mb-4"><SectionHeading title={flow === 'existing' ? 'Add an existing patient' : 'Register a new patient'} subtitle={flow === 'existing' ? 'The selected patient will be added to the shared department queue.' : 'Register patient and create visit in clinic queue.'} action={<button className="icon-button" aria-label="Close patient flow" type="button" onClick={() => setFlow(null)}>×</button>} />
      {flow === 'existing' ? <div className="form-grid">
        <div className="field span-2"><label htmlFor="patient-search">Search patients by ID, name, or phone</label><div className="search-field"><Search size={15} /><input id="patient-search" value={patientSearch} onChange={(event) => { setPatientSearch(event.target.value); setSelectedPatient(''); }} placeholder="Start typing a patient name, ID, or phone" /></div></div>
        <div className="patient-choice-list span-2">{possiblePatients.slice(0, 4).map((patient) => <button type="button" key={patient.id} className={`patient-choice${selectedPatient === patient.id ? ' active' : ''}`} onClick={() => setSelectedPatient(patient.id)}><PatientAvatar name={patient.fullName} /><span><strong>{patient.fullName}</strong><small>{patient.id} · {patient.phone}</small></span>{selectedPatient === patient.id && <Check size={17} />}</button>)}{!possiblePatients.length && <p className="field-hint">No matching patients found. Choose “New patient” to register a new record.</p>}</div>
      </div> : <div className="form-grid three">
        <Field id="fullName" label="Full name" required maxLength={60} placeholder="Patient's full name" error={errors.fullName?.message as string} {...register('fullName')} />
        <Field id="dateOfBirth" label="Date of birth" type="date" required max={format(new Date(), 'yyyy-MM-dd')} min="1900-01-01" error={errors.dateOfBirth?.message as string} {...register('dateOfBirth')} />
        <div className="field">
          <label htmlFor="gender">Gender</label>
          <select id="gender" className="control" {...register('gender')}>
            <option value="Male">Male</option>
            <option value="Female">Female</option>
            <option value="Other">Other</option>
          </select>
          {errors.gender && <span className="field-error">{errors.gender.message as string}</span>}
        </div>
        <Field
          id="phone"
          label="Mobile number"
          required
          type="tel"
          inputMode="numeric"
          maxLength={10}
          placeholder="10-digit mobile number"
          error={errors.phone?.message as string}
          {...phoneRegister}
          onChange={handlePhoneChange}
          onPaste={handlePhonePaste}
        />
        <Field id="email" label="Email (optional)" type="email" maxLength={80} placeholder="name@example.com" error={errors.email?.message as string} {...register('email')} />
        <Field
          id="emergencyContact"
          label="Emergency contact (optional)"
          type="tel"
          inputMode="numeric"
          maxLength={10}
          placeholder="10-digit emergency number"
          error={errors.emergencyContact?.message as string}
          {...emergencyRegister}
          onChange={handleEmergencyChange}
          onPaste={handleEmergencyPaste}
        />
        <Field id="address" label="Address" required maxLength={150} placeholder="Street address, locality, city" error={errors.address?.message as string} className="span-2" {...register('address')} />
        <Field id="area" label="Area" required maxLength={80} list="patient-area-suggestions" placeholder="e.g. Thillai Nagar" error={errors.area?.message as string} {...register('area')} />
        <datalist id="patient-area-suggestions">
          {areaSuggestions.map((item) => <option key={item.area} value={item.area} />)}
        </datalist>
      </div>}
      <hr className="divider" /><div className="form-grid two">
        <div className="field"><label htmlFor="queue-visit-type">Visit type</label><select id="queue-visit-type" className="control" value={visitType} onChange={(event) => setVisitType(event.target.value as VisitType)}><option>New</option><option>Follow-up</option><option>Walk-in</option></select></div>
        <TextAreaField id="queue-description" label="Description" placeholder="Enter description" maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} className="span-2" />
        <div className="field span-2"><label>Reception-entered vitals (optional)</label><div className="vitals-entry-grid">{vitalFields.map(({ key, label, placeholder }) => (<Fragment key={key}>{key === 'oxygenSaturation' && <BmiReadOnlyField id="queue-vital-bmi" bmi={queueLiveBmi.bmi} category={queueLiveBmi.category} ageYears={queueLiveBmi.ageYears} />}<div className="field"><label htmlFor={`queue-vital-${key}`}>{label}</label><input id={`queue-vital-${key}`} className="control" value={vitals[key] || ''} placeholder={placeholder} onChange={(event) => setVitals((current) => ({ ...current, [key]: event.target.value }))} /></div></Fragment>))}</div></div>
      </div>
      <div className="button-row" style={{ marginTop: 16 }}><Button onClick={flow === 'existing' ? addExisting : addNew} disabled={isSubmitting} icon={<Plus size={15} />}>{isSubmitting ? 'Saving…' : 'Add to queue'}</Button><Button variant="secondary" onClick={() => setFlow(null)}>Cancel</Button></div>
    </Card>}
    <Card padded={false}>
      <div style={{ padding: '19px 20px 0' }}><SectionHeading title="Queue overview" subtitle={`${filtered.length} ${filtered.length === 1 ? 'patient' : 'patients'} · UHID = permanent patient ID · Token = daily visit number`} /></div>
      <div className="schedule-date-toolbar"><div className="date-navigation"><Button variant="secondary" size="small" aria-label="Previous day" onClick={() => dateMove(-1)} icon={<ArrowLeft size={14} />}>Previous</Button><label className="date-display"><CalendarDays size={15} /><input aria-label="Choose queue date" type="date" value={dateFilter} onChange={(event) => setDateFilter(event.target.value)} /><Clock3 size={14} /><strong>{dateLabel(`${dateFilter}T00:00:00`)}</strong></label><Button variant="secondary" size="small" aria-label="Next day" onClick={() => dateMove(1)} icon={<ArrowRight size={14} />}>Next</Button><Button variant="ghost" size="small" onClick={() => setDateFilter(format(new Date(), 'yyyy-MM-dd'))}>Today</Button></div>
        <div className="toolbar"><div className="search-field"><Search size={15} /><input aria-label="Search queue" placeholder="Search patient, phone, UHID, or token" value={search} onChange={(event) => setSearch(event.target.value)} /></div><select aria-label="Filter by doctor" className="select-field" value={doctorFilter} onChange={(event) => setDoctorFilter(event.target.value)}><option value="all">All doctors</option>{allDoctors.map((name) => <option key={name}>{name}</option>)}</select><select aria-label="Filter by status" className="select-field" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">All statuses</option><option>Waiting</option><option>Consulting</option><option>Completed</option></select><span className="result-count">{filtered.length} {filtered.length === 1 ? 'patient' : 'patients'}</span></div></div>
      {filtered.length ? <><div className="table-wrap responsive-cards"><table className="data-table"><thead><tr><th className="serial-col">S.No</th><th>Token / patient</th><th>Department & doctor</th><th>Arrival</th><th style={{ textAlign: 'center', width: 110 }}>Status</th><th style={{ textAlign: 'center', width: 110 }}>Payment</th><th className="actions-col" style={{ textAlign: 'right', width: 330, paddingRight: 20 }}>Actions</th></tr></thead><tbody>{pagedItems.map((entry, index) => { const patient = state.patients.find((person) => person.id === entry.patientId); const serialNo = (page - 1) * pageSize + index + 1; const entryVisit = entry.visitId ? state.consultations.find((v) => v.id === entry.visitId) : state.consultations.find((v) => v.patientId === entry.patientId && v.department === entry.department); const docCount = entryVisit?.documents.length ?? 0; return <tr key={entry.id}><td className="serial-cell">{serialNo}</td><td><div className="patient-cell"><span className="queue-token">{entry.token}</span><div><strong>{patient?.fullName ?? 'Patient'}</strong><span>{patient?.id ?? entry.patientId} · {patient?.phone ?? ''}{patient?.area ? ` · ${patient.area}` : ''}</span></div></div></td><td>Orthopaedics<span className="table-subtext">{entry.doctor}</span></td><td>{new Date(entry.arrivalAt).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}</td><td style={{ textAlign: 'center' }}><Badge tone={statusTone(entry.status)}>{entry.status}</Badge></td><td style={{ textAlign: 'center' }}><Badge tone={statusTone(entry.paymentStatus)}>{entry.paymentStatus}</Badge></td><td className="actions-cell" style={{ textAlign: 'right', paddingRight: 20 }}><div className="table-actions" style={{ justifyContent: 'flex-end', gap: 6 }}>{entry.status === 'Waiting' && <Button variant="secondary" size="small" style={{ minWidth: 76, justifyContent: 'center' }} onClick={() => setStatus(entry.id, 'Consulting')}>Call in</Button>}{entry.status === 'Consulting' && <Button variant="secondary" size="small" style={{ minWidth: 76, justifyContent: 'center' }} onClick={() => setStatus(entry.id, 'Completed')}>Complete</Button>}<Button variant="ghost" size="small" style={{ minWidth: 64, justifyContent: 'center' }} onClick={() => setEditingQueueEntry(entry)} icon={<Edit2 size={13} />}>Edit</Button><Button variant={docCount > 0 ? 'secondary' : 'ghost'} size="small" style={{ minWidth: 88, justifyContent: 'center' }} onClick={() => setDocumentQueueEntry(entry)} icon={<FileUp size={14} />} title="Upload prescription or patient documents">{docCount > 0 ? `Docs (${docCount})` : 'Upload'}</Button><Button variant="ghost" size="small" style={{ minWidth: 68, justifyContent: 'center' }} onClick={() => navigate('/reception/billing')}>Billing</Button></div></td></tr>; })}</tbody></table></div>
        <div className="patient-card-list queue-card-list">{pagedItems.map((entry, index) => { const patient = state.patients.find((person) => person.id === entry.patientId); const serialNo = (page - 1) * pageSize + index + 1; const entryVisit = entry.visitId ? state.consultations.find((v) => v.id === entry.visitId) : state.consultations.find((v) => v.patientId === entry.patientId && v.department === entry.department); const docCount = entryVisit?.documents.length ?? 0; return <article className="patient-card" key={entry.id}><div className="patient-card-head"><div className="patient-card-name"><span className="serial-cell" style={{ marginRight: 6 }}>#{serialNo}</span><PatientAvatar name={patient?.fullName ?? 'Patient'} /><div><strong>{patient?.fullName ?? 'Patient'}</strong><span>{entry.token} · {patient?.id}</span></div></div><Badge tone={statusTone(entry.status)}>{entry.status}</Badge></div><div className="patient-card-meta"><div><small>Department / Doctor</small><strong>Orthopaedics · {entry.doctor}</strong></div><div><small>Arrival / Payment</small><strong>{new Date(entry.arrivalAt).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })} · {entry.paymentStatus}</strong></div></div><div className="button-row" style={{ marginTop: 12 }}>{entry.status === 'Waiting' && <Button variant="secondary" size="small" onClick={() => setStatus(entry.id, 'Consulting')}>Call in</Button>}{entry.status === 'Consulting' && <Button variant="secondary" size="small" onClick={() => setStatus(entry.id, 'Completed')}>Complete</Button>}<Button variant="secondary" size="small" onClick={() => setEditingQueueEntry(entry)} icon={<Edit2 size={13} />}>Edit</Button><Button variant={docCount > 0 ? 'secondary' : 'ghost'} size="small" onClick={() => setDocumentQueueEntry(entry)} icon={<FileUp size={14} />}>{docCount > 0 ? `Docs (${docCount})` : 'Upload docs'}</Button><Button variant="ghost" size="small" onClick={() => navigate('/reception/billing')}>Billing</Button></div></article>; })}</div>
        <TablePagination page={page} pageSize={pageSize} total={total} onPageChange={setPage} onPageSizeChange={setPageSize} />
      </> : <EmptyState title="No queue entries match" message="Change a filter or add a patient to the queue to get started." icon={<Clock3 size={18} />} action={<Button size="small" onClick={() => setFlow('existing')}>Add existing patient</Button>} />}
    </Card>
    <PatientDocumentsModal
      open={Boolean(documentQueueEntry)}
      onClose={() => setDocumentQueueEntry(null)}
      patient={state.patients.find((p) => p.id === documentQueueEntry?.patientId) ?? null}
      queueEntry={documentQueueEntry}
      department={documentQueueEntry?.department}
    />
    <EditQueueModal
      open={Boolean(editingQueueEntry)}
      onClose={() => setEditingQueueEntry(null)}
      entry={editingQueueEntry}
      patient={state.patients.find((p) => p.id === editingQueueEntry?.patientId) ?? null}
      doctors={doctors}
      onSave={handleSaveEditQueue}
    />
  </>;
}
