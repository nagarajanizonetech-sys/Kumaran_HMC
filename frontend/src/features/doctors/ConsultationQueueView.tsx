import { useEffect, useMemo, useState } from 'react';
import { Play, Search, Stethoscope } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import type { Department, QueueEntry } from '../../types/domain';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { useToast } from '../../components/ui/Toast';
import { departmentLabel, getAge, timeLabel } from '../../utils/format';
import { PageHeading } from '../../components/shared/Primitives';
import { Badge, statusTone } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { EmptyState } from '../../components/ui/EmptyState';

type QueueFilter = 'Active' | 'Waiting' | 'Consulting' | 'Completed' | 'All';

function todayIstYmd(): string {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
}

function toIstYmd(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return '';
  return parsed.toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
}

function parseTokenNumber(token: string): number {
  const digits = token.replace(/^\D+/, '');
  const parsed = Number.parseInt(digits, 10);
  return Number.isNaN(parsed) ? 0 : parsed;
}

function formatWaitingDuration(arrivalAt: string, nowMs: number, status: QueueEntry['status']): string {
  if (status === 'Completed') return '—';
  const arrivalMs = new Date(arrivalAt).getTime();
  if (Number.isNaN(arrivalMs)) return '—';
  const mins = Math.max(0, Math.floor((nowMs - arrivalMs) / 60_000));
  if (mins < 60) return `${mins} min`;
  const hours = Math.floor(mins / 60);
  const rem = mins % 60;
  return `${hours}h ${rem}m`;
}

function hasRecordedVitals(vitals?: QueueEntry['vitals']): boolean {
  if (!vitals) return false;
  return Boolean(
    vitals.bloodPressure ||
      vitals.pulse ||
      vitals.temperature ||
      vitals.height ||
      vitals.weight ||
      vitals.oxygenSaturation,
  );
}

export function ConsultationQueueView({ department }: { department: Department }) {
  const { state, repository } = useHospitalData();
  const toast = useToast();
  const navigate = useNavigate();
  const role = department === 'orthopaedics' ? 'ortho' : department;

  const [filter, setFilter] = useState<QueueFilter>('Active');
  const [search, setSearch] = useState('');
  const [startingId, setStartingId] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const todayIst = todayIstYmd();

  const todaysQueue = useMemo(() => {
    return state.queue
      .filter((entry) => entry.department === department && toIstYmd(entry.arrivalAt) === todayIst)
      .slice()
      .sort((a, b) => {
        const tokenDiff = parseTokenNumber(a.token) - parseTokenNumber(b.token);
        if (tokenDiff !== 0) return tokenDiff;
        return a.arrivalAt.localeCompare(b.arrivalAt);
      });
  }, [state.queue, department, todayIst]);

  const counts = useMemo(() => {
    let waiting = 0;
    let consulting = 0;
    let completed = 0;
    for (const entry of todaysQueue) {
      if (entry.status === 'Waiting') waiting += 1;
      else if (entry.status === 'Consulting') consulting += 1;
      else if (entry.status === 'Completed') completed += 1;
    }
    return {
      Active: waiting + consulting,
      Waiting: waiting,
      Consulting: consulting,
      Completed: completed,
      All: todaysQueue.length,
    };
  }, [todaysQueue]);

  const filteredQueue = useMemo(() => {
    const query = search.trim().toLowerCase();
    return todaysQueue.filter((entry) => {
      if (filter === 'Active' && entry.status !== 'Waiting' && entry.status !== 'Consulting') return false;
      if (filter === 'Waiting' && entry.status !== 'Waiting') return false;
      if (filter === 'Consulting' && entry.status !== 'Consulting') return false;
      if (filter === 'Completed' && entry.status !== 'Completed') return false;

      if (!query) return true;
      const patient = state.patients.find((p) => p.id === entry.patientId);
      const haystack = [
        entry.token,
        entry.patientId,
        patient?.fullName ?? '',
        patient?.phone ?? '',
        patient?.area ?? '',
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [todaysQueue, filter, search, state.patients]);

  const openConsultation = (entry: QueueEntry) => {
    const visitQuery = entry.visitId ? `?visit=${encodeURIComponent(entry.visitId)}` : '';
    navigate(`/${role}/consultation/${entry.patientId}${visitQuery}`);
  };

  const handleStartConsultation = async (entry: QueueEntry) => {
    if (startingId) return;
    setStartingId(entry.id);
    try {
      await repository.updateQueueEntry(entry.id, { status: 'Consulting' });
      openConsultation(entry);
    } catch (error: unknown) {
      const errObj = error as { status?: number; code?: string; message?: string };
      if (errObj?.status === 409 && errObj?.code === 'INVALID_TRANSITION') {
        openConsultation(entry);
        return;
      }
      toast.push(
        error instanceof Error ? error.message : 'Could not start consultation.',
        'error',
      );
    } finally {
      setStartingId(null);
    }
  };

  const filterTabs: { id: QueueFilter; label: string; count: number }[] = [
    { id: 'Active', label: 'Waiting + Consulting', count: counts.Active },
    { id: 'Waiting', label: 'Waiting', count: counts.Waiting },
    { id: 'Consulting', label: 'Consulting', count: counts.Consulting },
    { id: 'Completed', label: 'Completed', count: counts.Completed },
    { id: 'All', label: 'All', count: counts.All },
  ];

  return (
    <>
      <PageHeading
        eyebrow={`${departmentLabel(department)} · Consultation`}
        title="Today's Consultation Queue"
        description="Select a patient from today's queue to begin, continue, or view their consultation."
      />
      <Card>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            marginBottom: '16px',
          }}
        >
          <div className="tabs" role="tablist" aria-label="Queue status filter">
            {filterTabs.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={filter === item.id}
                className={`tab${filter === item.id ? ' active' : ''}`}
                onClick={() => setFilter(item.id)}
              >
                {item.label} ({item.count})
              </button>
            ))}
          </div>
          <div className="search-field" style={{ minWidth: '240px', flex: '0 1 320px' }}>
            <Search size={15} />
            <input
              type="search"
              placeholder="Search name, phone, UHID, area, or token..."
              aria-label="Search consultation queue"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
        </div>

        {todaysQueue.length === 0 ? (
          <EmptyState
            title="No patients in the queue today."
            message="Patients checked into Orthopaedics at Reception will appear here automatically."
            icon={<Stethoscope size={20} />}
          />
        ) : filteredQueue.length === 0 ? (
          <EmptyState
            title="No matching queue entries"
            message="Try switching the status tab or clearing your search query."
            icon={<Search size={20} />}
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>S.No</th>
                  <th>Token</th>
                  <th>Patient</th>
                  <th>Arrival time</th>
                  <th>Waiting time</th>
                  <th>Visit type</th>
                  <th>Vitals</th>
                  <th>Status</th>
                  <th style={{ textAlign: 'right' }}>Action</th>
                </tr>
              </thead>
              <tbody>
                {filteredQueue.map((entry, index) => {
                  const patient = state.patients.find((p) => p.id === entry.patientId);
                  const age = patient?.dateOfBirth ? getAge(patient.dateOfBirth) : undefined;
                  const vitalsRecorded = hasRecordedVitals(entry.vitals);
                  const isStarting = startingId === entry.id;

                  return (
                    <tr key={entry.id}>
                      <td>{index + 1}</td>
                      <td>
                        <strong>{entry.token}</strong>
                      </td>
                      <td>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                          <strong>{patient?.fullName || entry.patientId}</strong>
                          <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                            {entry.patientId}
                            {patient ? ` · ${age ?? '—'} yrs · ${patient.gender}` : ''}
                            {patient?.area ? ` · ${patient.area}` : ''}
                          </span>
                        </div>
                      </td>
                      <td>{timeLabel(entry.arrivalAt)}</td>
                      <td>{formatWaitingDuration(entry.arrivalAt, nowMs, entry.status)}</td>
                      <td>{entry.visitType}</td>
                      <td>
                        <Badge tone={vitalsRecorded ? 'info' : 'neutral'}>
                          {vitalsRecorded ? 'Recorded' : 'Not recorded'}
                        </Badge>
                      </td>
                      <td>
                        <Badge tone={statusTone(entry.status)}>{entry.status}</Badge>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        {entry.status === 'Waiting' ? (
                          <Button
                            size="small"
                            disabled={Boolean(startingId)}
                            onClick={() => handleStartConsultation(entry)}
                            icon={<Play size={13} />}
                          >
                            {isStarting ? 'Starting...' : 'Start consultation'}
                          </Button>
                        ) : entry.status === 'Consulting' ? (
                          <Button
                            size="small"
                            variant="secondary"
                            onClick={() => openConsultation(entry)}
                          >
                            Continue
                          </Button>
                        ) : (
                          <Button
                            size="small"
                            variant="ghost"
                            onClick={() => openConsultation(entry)}
                          >
                            View
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
