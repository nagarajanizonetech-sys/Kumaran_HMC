import { useCallback, useEffect, useMemo, useState } from 'react';
import { format, subDays } from 'date-fns';
import { AlertCircle, Eye, RefreshCw, ScrollText, Search } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import type { AuditLogDetail, AuditLogItem } from '../../services/api/contracts';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { useToast } from '../../components/ui/Toast';
import { PageHeading } from '../../components/shared/Primitives';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { EmptyState } from '../../components/ui/EmptyState';
import { Modal } from '../../components/ui/Modal';
import { TablePagination } from '../../components/ui/Pagination';

type DatePreset = 'today' | '7d' | '30d' | 'custom';

function todayIstYmd(): string {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
}

function formatIstDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  });
}

function actionTone(action: string): 'success' | 'warn' | 'danger' | 'info' | 'neutral' {
  const a = action.toUpperCase();
  if (a.includes('DELETE') || a.includes('VOID') || a.includes('FAILED') || a.includes('REFUND')) return 'danger';
  if (a.includes('CREATE') || a.includes('FINALIZE') || a.includes('PAYMENT') || a.includes('COMPLETE')) return 'success';
  if (a.includes('UPDATE') || a.includes('REOPEN') || a.includes('RENAME')) return 'warn';
  if (a.includes('LOGIN') || a.includes('VIEW') || a.includes('UPLOAD')) return 'info';
  return 'neutral';
}

export function AuditHistoryPage() {
  const { repository } = useHospitalData() as any;
  const toast = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const rolePrefix = location.pathname.startsWith('/ortho') ? '/ortho' : '/reception';

  const today = todayIstYmd();
  const [preset, setPreset] = useState<DatePreset>('7d');
  const [fromDate, setFromDate] = useState(() => format(subDays(new Date(), 6), 'yyyy-MM-dd'));
  const [toDate, setToDate] = useState(today);
  const [actionFilter, setActionFilter] = useState('');
  const [entityTypeFilter, setEntityTypeFilter] = useState('');
  const [userFilter, setUserFilter] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  const [items, setItems] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<AuditLogDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const applyPreset = (next: DatePreset) => {
    setPreset(next);
    const nowStr = todayIstYmd();
    if (next === 'today') {
      setFromDate(nowStr);
      setToDate(nowStr);
    } else if (next === '7d') {
      setFromDate(format(subDays(new Date(), 6), 'yyyy-MM-dd'));
      setToDate(nowStr);
    } else if (next === '30d') {
      setFromDate(format(subDays(new Date(), 29), 'yyyy-MM-dd'));
      setToDate(nowStr);
    }
    setPage(1);
  };

  const loadLogs = useCallback(async () => {
    if (!repository?.listAuditLogs) {
      setItems([]);
      setTotal(0);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await repository.listAuditLogs({
        from: fromDate || undefined,
        to: toDate || undefined,
        action: actionFilter || undefined,
        entityType: entityTypeFilter || undefined,
        userId: userFilter.trim() || undefined,
        q: search.trim() || undefined,
        page,
        pageSize,
      });
      setItems(res.items || []);
      setTotal(res.total || 0);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load activity history.';
      setError(msg);
      toast.push(msg, 'error');
    } finally {
      setLoading(false);
    }
  }, [repository, fromDate, toDate, actionFilter, entityTypeFilter, userFilter, search, page, pageSize]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  const openDetail = async (row: AuditLogItem) => {
    setSelectedId(row.id);
    setDetail(null);
    if (!repository?.getAuditLogDetail) return;
    setDetailLoading(true);
    try {
      const res = await repository.getAuditLogDetail(row.id);
      setDetail(res);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Could not load audit entry details.', 'error');
      setSelectedId(null);
    } finally {
      setDetailLoading(false);
    }
  };

  const entityOptions = useMemo(
    () => [
      { value: '', label: 'All types' },
      { value: 'patient', label: 'Patient' },
      { value: 'queue', label: 'Queue' },
      { value: 'visit', label: 'Consultation / Visit' },
      { value: 'document', label: 'Document' },
      { value: 'invoice', label: 'Invoice / Payment' },
      { value: 'follow_up', label: 'Follow-up' },
      { value: 'medicine', label: 'Medicine' },
      { value: 'auth', label: 'Auth' },
    ],
    [],
  );

  return (
    <>
      <PageHeading
        eyebrow="Audit Trail · Read-only"
        title="Activity History"
        description="Chronological, tamper-evident log of clinical and operational actions (IST)."
        actions={
          <Button variant="secondary" size="small" onClick={loadLogs} icon={<RefreshCw size={14} />}>
            Refresh
          </Button>
        }
      />

      <div style={{ marginBottom: '16px' }}>
      <Card>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'center', marginBottom: '12px' }}>
          <div className="tabs" role="tablist" aria-label="Date range presets">
            {([
              ['today', 'Today'],
              ['7d', '7 days'],
              ['30d', '30 days'],
              ['custom', 'Custom'],
            ] as [DatePreset, string][]).map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={preset === id}
                className={`tab${preset === id ? ' active' : ''}`}
                onClick={() => applyPreset(id)}
              >
                {label}
              </button>
            ))}
          </div>
          {preset === 'custom' && (
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              <input
                type="date"
                className="control"
                aria-label="From date"
                value={fromDate}
                onChange={(e) => {
                  setFromDate(e.target.value);
                  setPage(1);
                }}
              />
              <span style={{ color: 'var(--muted)', fontSize: '12px' }}>to</span>
              <input
                type="date"
                className="control"
                aria-label="To date"
                min={fromDate}
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value);
                  setPage(1);
                }}
              />
            </div>
          )}
        </div>

        <div className="form-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '10px' }}>
          <div className="field">
            <label htmlFor="audit-search">Search</label>
            <div className="search-field">
              <Search size={14} />
              <input
                id="audit-search"
                type="search"
                placeholder="Summary, entity ID, UHID..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="audit-entity-type">Entity type</label>
            <select
              id="audit-entity-type"
              className="control"
              value={entityTypeFilter}
              onChange={(e) => {
                setEntityTypeFilter(e.target.value);
                setPage(1);
              }}
            >
              {entityOptions.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor="audit-action">Action</label>
            <input
              id="audit-action"
              className="control"
              placeholder="e.g. FINALIZE_CONSULTATION"
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <div className="field">
            <label htmlFor="audit-user">User ID</label>
            <input
              id="audit-user"
              className="control"
              placeholder="e.g. USR-DOC-1"
              value={userFilter}
              onChange={(e) => {
                setUserFilter(e.target.value);
                setPage(1);
              }}
            />
          </div>
        </div>
      </Card>
      </div>

      <Card padded={false}>
        {loading ? (
          <div style={{ padding: '32px', textAlign: 'center', color: 'var(--muted)' }}>Loading activity history...</div>
        ) : error ? (
          <EmptyState
            title="Could not load activity history"
            message={error}
            icon={<AlertCircle size={20} />}
            action={<Button onClick={loadLogs}>Retry</Button>}
          />
        ) : items.length === 0 ? (
          <EmptyState
            title="No activity entries found"
            message="Try adjusting the date range or clearing your filters."
            icon={<ScrollText size={20} />}
          />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Date &amp; time (IST)</th>
                    <th>User &amp; role</th>
                    <th>Action</th>
                    <th>Summary</th>
                    <th>Patient</th>
                    <th>Entity ID</th>
                    <th style={{ textAlign: 'right' }}>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row) => (
                    <tr
                      key={row.id}
                      onClick={() => openDetail(row)}
                      style={{ cursor: 'pointer' }}
                    >
                      <td style={{ whiteSpace: 'nowrap', fontSize: '12px' }}>{formatIstDateTime(row.timestamp)}</td>
                      <td>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                          <strong>{row.userName || row.userId || 'System'}</strong>
                          <span style={{ fontSize: '11px', color: 'var(--muted)' }}>{row.role || '—'}</span>
                        </div>
                      </td>
                      <td>
                        <Badge tone={actionTone(row.action)}>{row.action}</Badge>
                      </td>
                      <td>{row.summary}</td>
                      <td onClick={(e) => e.stopPropagation()}>
                        {row.patientId ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-small"
                            onClick={() => navigate(`${rolePrefix}/patients?q=${encodeURIComponent(row.patientId!)}`)}
                          >
                            {row.patientName ? `${row.patientName} (${row.patientId})` : row.patientId}
                          </button>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td style={{ fontFamily: 'monospace', fontSize: '12px' }}>{row.entityId || '—'}</td>
                      <td style={{ textAlign: 'right' }}>
                        <Button
                          size="small"
                          variant="ghost"
                          onClick={(e) => {
                            e.stopPropagation();
                            openDetail(row);
                          }}
                          icon={<Eye size={13} />}
                        >
                          View
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <TablePagination
              page={page}
              pageSize={pageSize}
              total={total}
              onPageChange={setPage}
              onPageSizeChange={(next) => {
                setPageSize(next);
                setPage(1);
              }}
            />
          </>
        )}
      </Card>

      {selectedId !== null && (
        <Modal
          open
          title={detail ? `Audit #${detail.id} · ${detail.action}` : `Audit #${selectedId}`}
          subtitle={detail ? `${formatIstDateTime(detail.timestamp)} · ${detail.userName || 'System'}` : 'Loading details...'}
          onClose={() => {
            setSelectedId(null);
            setDetail(null);
          }}
          wide
        >
          {detailLoading ? (
            <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted)' }}>Loading audit payload...</div>
          ) : detail ? (
            <div className="stack">
              <div className="profile-grid">
                <div className="profile-info"><span>Summary</span><strong>{detail.summary}</strong></div>
                <div className="profile-info"><span>Entity</span><strong>{detail.entityType} {detail.entityId ? `(${detail.entityId})` : ''}</strong></div>
                <div className="profile-info"><span>Patient</span><strong>{detail.patientId ? `${detail.patientName || ''} (${detail.patientId})`.trim() : '—'}</strong></div>
                <div className="profile-info"><span>IP Address</span><strong>{detail.ip || '—'}</strong></div>
              </div>
              <div className="content-grid equal">
                <Card>
                  <strong style={{ display: 'block', marginBottom: '8px', fontSize: '12px' }}>Before</strong>
                  <pre style={{ margin: 0, fontSize: '11px', whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: 'var(--muted)' }}>
                    {detail.beforeData ? JSON.stringify(detail.beforeData, null, 2) : '—'}
                  </pre>
                </Card>
                <Card>
                  <strong style={{ display: 'block', marginBottom: '8px', fontSize: '12px' }}>After</strong>
                  <pre style={{ margin: 0, fontSize: '11px', whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: 'var(--navy)' }}>
                    {detail.afterData ? JSON.stringify(detail.afterData, null, 2) : '—'}
                  </pre>
                </Card>
              </div>
            </div>
          ) : null}
        </Modal>
      )}
    </>
  );
}
