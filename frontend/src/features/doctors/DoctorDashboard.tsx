import { startOfDay, addDays } from 'date-fns';
import { Activity, ArrowRight, CalendarDays, CheckCheck, Clock3, Users } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import type { Department } from '../../types/domain';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { useAuth } from '../../services/auth/AuthContext';
import { timeLabel } from '../../utils/format';
import { Badge, statusTone } from '../../components/ui/Badge';
import { Card, SectionHeading, StatCard } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { TablePagination, usePagination } from '../../components/ui/Pagination';
import { PatientCell } from '../../components/shared/Primitives';

export function DoctorDashboard({ department }: { department: Department }) {
  const { state } = useHospitalData();
  const { user } = useAuth();
  const navigate = useNavigate();
  const today = startOfDay(new Date());
  const todayIst = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  const queue = state.queue.filter((item) => {
    if (item.department !== department) return false;
    const d = new Date(item.arrivalAt);
    return !Number.isNaN(d.getTime()) && d.toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }) === todayIst;
  });
  const waiting = queue.filter((item) => item.status === 'Waiting').length;
  const consulting = queue.filter((item) => item.status === 'Consulting').length;
  const completed = queue.filter((item) => item.status === 'Completed').length;
  const due = state.followUps.filter((item) => item.department === department && item.status === 'Upcoming' && new Date(`${item.date}T00:00:00`) <= addDays(today, 2)).length;
  const deptTitle = 'Orthopaedics';
  const doctorName = user?.displayName || 'Dr. John';
  const rows = [...queue].sort((a, b) => {
    const numA = Number.parseInt(a.token.replace(/^\D+/, ''), 10) || 0;
    const numB = Number.parseInt(b.token.replace(/^\D+/, ''), 10) || 0;
    if (numA !== numB) return numA - numB;
    return a.arrivalAt.localeCompare(b.arrivalAt);
  });
  const { page, setPage, pageSize, setPageSize, pagedItems: pagedRows, total } = usePagination(rows, 5);
  const cards = [
    { label: 'Waiting patients', value: waiting, hint: 'Ready for your review', icon: <Clock3 size={16} />, tone: 'purple' as const },
    { label: 'In consultation', value: consulting, hint: 'Currently with a clinician', icon: <Activity size={16} />, tone: 'peach' as const },
    { label: 'Completed visits', value: completed, hint: 'Visits completed today', icon: <CheckCheck size={16} />, tone: 'blue' as const },
  ];
  const heroQuote = 'Every step toward recovery is a step toward a better life.';
  const heroImage = '/images/ortho-hero.webp';

  return <>
    <div className={`clinical-hero-banner dept-${department}`}>
      <div className="clinical-hero-main">
        <div className="clinical-hero-eyebrow">{deptTitle.toUpperCase()} · CLINICAL WORKSPACE</div>
        <h1 className="clinical-hero-title">Welcome back, {doctorName}</h1>
        <p className="clinical-hero-desc">Your consultation queue and patient work, in one place.</p>
        <div className="clinical-hero-action">
          <Button
            className="clinical-hero-btn"
            onClick={() => navigate('/ortho/consultation')}
            icon={<Users size={15} />}
          >
            Open consultation
          </Button>
        </div>
      </div>

      <div className={`clinical-hero-quote dept-${department}`}>
        <span className="clinical-quote-mark" aria-hidden="true">“</span>
        <p className="clinical-quote-text">{heroQuote}</p>
      </div>

      <div className={`clinical-hero-media dept-${department}`} aria-hidden="true">
        <img src={heroImage} alt="" className={`clinical-hero-img dept-${department}`} />
        <div className="clinical-hero-fade" />
      </div>
    </div>
    <div className="stats-grid">
      {cards.map((item) => <StatCard key={item.label} {...item} />)}
      <StatCard label="Follow-ups due" value={due} hint="Due today or in two days" icon={<Users size={16} />} tone="teal" />
    </div>

    <div className="content-grid doctor-dashboard-grid">
      {/* Primary Left Column: Today's Consultation Queue */}
      <Card padded={false} className="dashboard-main-card">
        <div style={{ padding: '19px 20px 0' }}>
          <SectionHeading
            title="Today's consultation queue"
            subtitle="Patients checked into Orthopaedics today"
            action={<Button variant="ghost" size="small" onClick={() => navigate('/ortho/consultation')} icon={<ArrowRight size={14} />}>Open queue</Button>}
          />
        </div>
        {rows.length ? (
          <>
            <div className="table-wrap responsive-cards">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Token</th>
                    <th>Patient</th>
                    <th>Arrival</th>
                    <th>Visit</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {pagedRows.map((item) => {
                    const patient = state.patients.find((person) => person.id === item.patientId);
                    return (
                      <tr key={item.id}>
                        <td><span className="queue-token-pill">{item.token}</span></td>
                        <td><PatientCell name={patient?.fullName ?? 'Patient'} id={patient?.id ?? item.patientId} /></td>
                        <td><span className="appointment-time">{timeLabel(item.arrivalAt)}</span></td>
                        <td>{item.visitType}</td>
                        <td><Badge tone={statusTone(item.status)}>{item.status}</Badge></td>
                        <td>
                          <Button variant="ghost" size="small" onClick={() => navigate('/ortho/consultation')}>Open queue</Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <TablePagination
              page={page}
              pageSize={pageSize}
              total={total}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
            />
          </>
        ) : (
          <div className="empty-state">
            <h3>No patients in the queue today</h3>
            <p>New patients checked in by reception will appear here.</p>
          </div>
        )}
      </Card>

      {/* Aligned Right Sidebar Stack: Waiting Room & Follow-up Reminders */}
      <div className="dashboard-sidebar-stack">
        {/* Box 1: Waiting Room */}
        <Card className="dashboard-waiting-card">
          <SectionHeading
            title="Waiting room"
            subtitle={`${waiting} waiting · ${consulting} in progress`}
            action={<Button variant="ghost" size="small" onClick={() => navigate('/ortho/consultation')} icon={<Users size={13} />}>Live queue</Button>}
          />
          {queue.filter((item) => item.status !== 'Completed').length > 0 ? (
            <div className="dashboard-card-list">
              {queue.filter((item) => item.status !== 'Completed').slice(0, 5).map((entry) => {
                const patient = state.patients.find((person) => person.id === entry.patientId);
                return (
                  <div className="dashboard-queue-card" key={entry.id}>
                    <div className="dashboard-tile-left">
                      <span className="queue-token-pill">{entry.token}</span>
                      <div className="dashboard-tile-info">
                        <strong>{patient?.fullName ?? 'Patient'}</strong>
                        <span><Clock3 size={11} /> {timeLabel(entry.arrivalAt)} · {entry.visitType}</span>
                      </div>
                    </div>
                    <div className="dashboard-tile-right">
                      <Badge tone={statusTone(entry.status)}>{entry.status}</Badge>
                      <Button variant="ghost" size="small" onClick={() => navigate('/ortho/consultation')} icon={<ArrowRight size={13} />}>Review</Button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="dashboard-empty-tile">
              <Users size={18} color="#94A3B8" />
              <span>No patients currently waiting in queue.</span>
            </div>
          )}
        </Card>

        {/* Box 2: Follow-up Reminders (Aligned width, generous 20px vertical gap) */}
        <Card className="dashboard-followup-card-box">
          <SectionHeading
            title="Follow-up reminders"
            subtitle="Upcoming clinical review dates"
            action={<Button variant="ghost" size="small" onClick={() => navigate('/ortho/follow-ups')} icon={<ArrowRight size={13} />}>View all</Button>}
          />
          {state.followUps.filter((item) => item.department === department && item.status !== 'Completed' && item.status !== 'Cancelled').length > 0 ? (
            <div className="dashboard-card-list">
              {state.followUps
                .filter((item) => item.department === department && item.status !== 'Completed' && item.status !== 'Cancelled')
                .sort((a, b) => a.date.localeCompare(b.date))
                .slice(0, 5)
                .map((item) => {
                  const patient = state.patients.find((person) => person.id === item.patientId);
                  return (
                    <div className="dashboard-followup-card" key={item.id}>
                      <div className="dashboard-tile-left">
                        <span className="followup-date-pill"><CalendarDays size={11} /> {item.date}</span>
                        <div className="dashboard-tile-info">
                          <strong>{patient?.fullName ?? 'Patient'}</strong>
                          <span>{item.doctor} · {item.note || 'Clinical follow-up'}</span>
                        </div>
                      </div>
                      <div className="dashboard-tile-right">
                        <Badge tone={statusTone(item.status)}>{item.status}</Badge>
                        <Button variant="ghost" size="small" onClick={() => navigate(`/ortho/consultation/${item.patientId}`)}>Review</Button>
                      </div>
                    </div>
                  );
                })}
            </div>
          ) : (
            <div className="dashboard-empty-tile">
              <CalendarDays size={18} color="#94A3B8" />
              <span>No pending follow-ups for this department.</span>
            </div>
          )}
        </Card>
      </div>
    </div>
  </>;
}
