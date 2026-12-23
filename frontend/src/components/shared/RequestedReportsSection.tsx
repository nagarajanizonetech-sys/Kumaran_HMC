import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react';
import {
  Camera,
  ChevronDown,
  ChevronRight,
  Download,
  Edit2,
  Eye,
  FileText,
  Loader2,
  RotateCcw,
  SkipForward,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import type { InvestigationOrder, PatientDocument, PendingInvestigationItem } from '../../types/domain';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import { useToast } from '../ui/Toast';
import { CaptureDocumentModal } from './CaptureDocumentModal';
import { hospitalApi } from '../../services/api/hospitalApi';
import { DATA_MODE } from '../../services/repositories/mode';
import { dateLabel, downloadFile, resolveDocumentUrl } from '../../utils/format';

export function defaultCategoryForModality(modality?: string): string {
  const m = (modality || '').trim().toLowerCase();
  if (m === 'x-ray' || m === 'mri' || m === 'ct' || m === 'ultrasound' || m === 'dexa') {
    return 'Imaging';
  }
  if (m === 'blood test') {
    return 'Lab report';
  }
  return 'Other';
}

function formatOrderTitle(order: { name: string; side?: string | null; bodyPart?: string | null }): string {
  const part = [order.side, order.bodyPart].filter(Boolean).join(' ').trim();
  return part ? `${order.name} (${part})` : order.name;
}

function todayYmd(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export interface RequestedReportsSectionProps {
  patientId: string;
  visitId?: string;
  orders: InvestigationOrder[];
  documents: PatientDocument[];
  isDoctor: boolean;
  isVisitFinalized: boolean;
  categories: string[];
  highlightedOrderId?: string | null;
  refreshTrigger?: number;
  onEnsureVisitSaved?: () => Promise<{ visitId: string; orders: InvestigationOrder[] } | null>;
  onUploadToOrder: (orderId: string, files: File[], category: string, customName?: string, targetVisitId?: string) => Promise<void>;
  onPreviewDoc: (doc: PatientDocument) => void;
  onRenameDoc?: (doc: PatientDocument) => void;
  onDeleteDoc?: (doc: PatientDocument) => void;
  onSkipOrder?: (visitId: string, orderId: string, skipped: boolean, reason?: string) => Promise<void>;
}

export function RequestedReportsSection({
  patientId,
  visitId,
  orders,
  documents,
  isDoctor,
  isVisitFinalized,
  categories,
  highlightedOrderId,
  refreshTrigger = 0,
  onEnsureVisitSaved,
  onUploadToOrder,
  onPreviewDoc,
  onRenameDoc,
  onDeleteDoc,
  onSkipOrder,
}: RequestedReportsSectionProps) {
  const toast = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [busyPhase, setBusyPhase] = useState<string>('');
  const [dragOverOrderId, setDragOverOrderId] = useState<string | null>(null);

  // Upload target (via hidden file input)
  const [pendingUploadTarget, setPendingUploadTarget] = useState<{
    orderId: string;
    name: string;
    modality: string;
    targetVisitId?: string;
    needsSave: boolean;
  } | null>(null);

  // Capture target
  const [captureTarget, setCaptureTarget] = useState<{
    orderId: string;
    name: string;
    category: string;
    defaultFileName: string;
    targetVisitId?: string;
    needsSave: boolean;
  } | null>(null);

  // Skip modal
  const [skipTarget, setSkipTarget] = useState<{
    visitId: string;
    orderId: string;
    name: string;
  } | null>(null);
  const [skipReason, setSkipReason] = useState('');
  const [skipping, setSkipping] = useState(false);

  // Earlier visits pending investigations
  const [earlierOpen, setEarlierOpen] = useState(false);
  const [earlierPending, setEarlierPending] = useState<PendingInvestigationItem[]>([]);
  const [loadingEarlier, setLoadingEarlier] = useState(false);

  useEffect(() => {
    if (DATA_MODE !== 'api' || !patientId) {
      setEarlierPending([]);
      return;
    }
    let active = true;
    setLoadingEarlier(true);
    hospitalApi
      .listPendingInvestigations(patientId, { page: 1, pageSize: 50 })
      .then((res) => {
        if (!active) return;
        const filtered = (res.items || []).filter((item) => item.visitId !== visitId);
        setEarlierPending(filtered);
      })
      .catch(() => {
        if (active) setEarlierPending([]);
      })
      .finally(() => {
        if (active) setLoadingEarlier(false);
      });
    return () => {
      active = false;
    };
  }, [patientId, visitId, refreshTrigger, documents.length, orders.length]);

  const activeOrderIds = useMemo(() => new Set(orders.map((o) => o.id)), [orders]);

  const docsByOrder = useMemo(() => {
    const map = new Map<string, PatientDocument[]>();
    for (const d of documents) {
      if (d.investigationOrderId) {
        const arr = map.get(d.investigationOrderId) ?? [];
        arr.push(d);
        map.set(d.investigationOrderId, arr);
      }
    }
    return map;
  }, [documents]);

  // Orphaned/removed orders that still have linked documents on this visit
  const removedOrderGroups = useMemo(() => {
    const groups = new Map<string, { label: string; docs: PatientDocument[] }>();
    for (const d of documents) {
      if (d.investigationOrderId && !activeOrderIds.has(d.investigationOrderId)) {
        const g = groups.get(d.investigationOrderId) ?? {
          label: d.requestedLabel || 'Requested report',
          docs: [],
        };
        g.docs.push(d);
        groups.set(d.investigationOrderId, g);
      }
    }
    return Array.from(groups.entries());
  }, [documents, activeOrderIds]);

  const stats = useMemo(() => {
    let received = 0;
    let skipped = 0;
    for (const o of orders) {
      const linked = docsByOrder.get(o.id) ?? [];
      if (linked.length > 0) received += 1;
      else if (o.skipped) skipped += 1;
    }
    return { total: orders.length, received, skipped };
  }, [orders, docsByOrder]);

  const resolveOrderIdBeforeUpload = async (
    orderId: string,
    orderName: string,
    needsSave: boolean,
    explicitVisitId?: string,
  ): Promise<{ orderId: string; visitId?: string } | null> => {
    if (!needsSave) return { orderId, visitId: explicitVisitId };
    if (!onEnsureVisitSaved) return { orderId, visitId: explicitVisitId };
    setBusyOrderId(orderId);
    setBusyPhase('Saving...');
    const saved = await onEnsureVisitSaved();
    if (!saved) {
      return null;
    }
    const matched = saved.orders.find((o) => o.id === orderId) || saved.orders.find((o) => o.name === orderName);
    return {
      orderId: matched?.id || orderId,
      visitId: saved.visitId,
    };
  };

  const handleFilesForTarget = async (
    target: {
      orderId: string;
      name: string;
      modality: string;
      targetVisitId?: string;
      needsSave: boolean;
    },
    files: File[],
  ) => {
    if (!files.length) return;
    setBusyOrderId(target.orderId);
    try {
      const resolved = await resolveOrderIdBeforeUpload(
        target.orderId,
        target.name,
        target.needsSave,
        target.targetVisitId,
      );
      if (!resolved) {
        toast.push('Could not save draft before uploading.', 'error');
        return;
      }
      setBusyPhase('Uploading...');
      const cat = defaultCategoryForModality(target.modality);
      await onUploadToOrder(resolved.orderId, files, cat, undefined, resolved.visitId);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Upload failed.', 'error');
    } finally {
      setBusyOrderId(null);
      setBusyPhase('');
    }
  };

  const handleDropOnOrder = async (
    e: DragEvent<HTMLDivElement>,
    target: {
      orderId: string;
      name: string;
      modality: string;
      targetVisitId?: string;
      needsSave: boolean;
    },
  ) => {
    e.preventDefault();
    setDragOverOrderId(null);
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length) {
      await handleFilesForTarget(target, files);
    }
  };

  const submitSkip = async () => {
    if (!skipTarget || !onSkipOrder) return;
    setSkipping(true);
    try {
      let targetVisitId = skipTarget.visitId;
      let targetOrderId = skipTarget.orderId;
      if ((!targetVisitId || targetVisitId.startsWith('DRAFT-')) && onEnsureVisitSaved) {
        const saved = await onEnsureVisitSaved();
        if (!saved) return;
        targetVisitId = saved.visitId;
        const matched = saved.orders.find((o) => o.id === skipTarget.orderId) || saved.orders.find((o) => o.name === skipTarget.name);
        if (matched) targetOrderId = matched.id;
      }
      await onSkipOrder(targetVisitId, targetOrderId, true, skipReason.trim() || undefined);
      setSkipTarget(null);
      setSkipReason('');
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Could not skip report.', 'error');
    } finally {
      setSkipping(false);
    }
  };

  const handleUndoSkip = async (targetVisitId: string, orderId: string) => {
    if (!onSkipOrder) return;
    setBusyOrderId(orderId);
    try {
      await onSkipOrder(targetVisitId, orderId, false);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Could not restore report.', 'error');
    } finally {
      setBusyOrderId(null);
    }
  };

  if (orders.length === 0 && earlierPending.length === 0 && removedOrderGroups.length === 0) {
    return null;
  }

  const progressText =
    stats.skipped > 0
      ? `${stats.received} of ${stats.total} received, ${stats.skipped} skipped`
      : `${stats.received} of ${stats.total} received`;

  return (
    <div className="stack" style={{ gap: '14px', marginBottom: '16px' }}>
      <input
        ref={fileInputRef}
        type="file"
        multiple
        accept=".pdf,.jpg,.jpeg,.png,.webp,.gif,.bmp,.tiff,.tif,.ico,.heic,.heif,.svg,image/*,application/pdf"
        style={{ display: 'none' }}
        onChange={async (e) => {
          const files = Array.from(e.target.files || []);
          e.target.value = '';
          if (pendingUploadTarget && files.length) {
            await handleFilesForTarget(pendingUploadTarget, files);
          }
          setPendingUploadTarget(null);
        }}
      />

      {orders.length > 0 && (
        <div
          style={{
            border: '1px solid var(--line)',
            borderRadius: '10px',
            padding: '14px',
            background: '#FFFFFF',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '10px' }}>
            <div>
              <strong style={{ fontSize: '14px', color: 'var(--navy)', display: 'block' }}>
                Requested reports
              </strong>
              <span style={{ fontSize: '12px', color: 'var(--muted)' }}>{progressText}</span>
            </div>
            {!isDoctor && (
              <span
                title="Only doctors can skip or undo skip on requested reports."
                style={{ fontSize: '11.5px', color: 'var(--muted)' }}
              >
                Skipping reports is doctor-only
              </span>
            )}
          </div>

          <div className="stack" style={{ gap: '10px' }}>
            {orders.map((order) => {
              const linkedDocs = docsByOrder.get(order.id) ?? [];
              const derivedStatus =
                linkedDocs.length > 0 ? 'Received' : order.skipped ? 'Skipped' : 'Pending';
              const title = formatOrderTitle(order);
              const isBusy = busyOrderId === order.id;
              const isDragging = dragOverOrderId === order.id;
              const isHighlighted = highlightedOrderId === order.id;
              const needsSave = !visitId || visitId.startsWith('DRAFT-') || !order.id || order.id.startsWith('TMP-');
              const tone =
                derivedStatus === 'Received' ? 'success' : derivedStatus === 'Skipped' ? 'neutral' : 'warn';

              return (
                <div
                  key={order.id}
                  id={`requested-report-${order.id}`}
                  data-testid={`requested-report-${order.id}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOverOrderId(order.id);
                  }}
                  onDragLeave={() => setDragOverOrderId(null)}
                  onDrop={(e) =>
                    handleDropOnOrder(e, {
                      orderId: order.id,
                      name: title,
                      modality: order.modality,
                      targetVisitId: visitId,
                      needsSave,
                    })
                  }
                  style={{
                    border: isHighlighted
                      ? '2px solid #0EA5B0'
                      : isDragging
                      ? '2px dashed #0EA5B0'
                      : '1px solid #E2E8F0',
                    borderRadius: '8px',
                    padding: '12px',
                    background: isDragging ? '#F0FDFA' : '#F8FAFC',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '8px', flexWrap: 'wrap' }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '13.5px', color: 'var(--navy)' }}>{title}</strong>
                        <Badge tone="neutral">{order.modality}</Badge>
                        <Badge tone={tone}>
                          {derivedStatus === 'Received' ? `Received (${linkedDocs.length})` : derivedStatus}
                        </Badge>
                      </div>
                      {order.reason && (
                        <div style={{ fontSize: '12px', color: 'var(--muted)', marginTop: '3px' }}>
                          {order.reason}
                        </div>
                      )}
                      {derivedStatus === 'Skipped' && (
                        <div style={{ fontSize: '12px', color: '#475569', marginTop: '4px' }}>
                          Skipped{order.skippedReason ? `: ${order.skippedReason}` : ''}
                        </div>
                      )}
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                      {isBusy ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#0F766E' }}>
                          <Loader2 size={14} className="spin" />
                          {busyPhase || 'Working...'}
                        </span>
                      ) : (
                        <>
                          <Button
                            type="button"
                            size="small"
                            variant="secondary"
                            onClick={() => {
                              setPendingUploadTarget({
                                orderId: order.id,
                                name: title,
                                modality: order.modality,
                                targetVisitId: visitId,
                                needsSave,
                              });
                              fileInputRef.current?.click();
                            }}
                            icon={<UploadCloud size={13} />}
                          >
                            {derivedStatus === 'Received' ? 'Add another file' : 'Upload file'}
                          </Button>
                          <Button
                            type="button"
                            size="small"
                            variant="secondary"
                            onClick={() =>
                              setCaptureTarget({
                                orderId: order.id,
                                name: title,
                                category: defaultCategoryForModality(order.modality),
                                defaultFileName: `${title} ${todayYmd()}`,
                                targetVisitId: visitId,
                                needsSave,
                              })
                            }
                            icon={<Camera size={13} />}
                          >
                            Capture
                          </Button>
                          {isDoctor && onSkipOrder && derivedStatus !== 'Received' && (
                            derivedStatus === 'Skipped' ? (
                              <Button
                                type="button"
                                size="small"
                                variant="ghost"
                                disabled={isVisitFinalized}
                                title={isVisitFinalized ? 'Reopen visit to undo skip' : 'Undo skip'}
                                onClick={() => visitId && handleUndoSkip(visitId, order.id)}
                                icon={<RotateCcw size={13} />}
                              >
                                Undo skip
                              </Button>
                            ) : (
                              <Button
                                type="button"
                                size="small"
                                variant="ghost"
                                disabled={isVisitFinalized}
                                title={isVisitFinalized ? 'Reopen visit to skip reports' : 'Skip this report'}
                                onClick={() =>
                                  setSkipTarget({
                                    visitId: visitId || '',
                                    orderId: order.id,
                                    name: title,
                                  })
                                }
                                icon={<SkipForward size={13} />}
                              >
                                Skip
                              </Button>
                            )
                          )}
                        </>
                      )}
                    </div>
                  </div>

                  {/* Linked files inline */}
                  {linkedDocs.length > 0 && (
                    <div className="stack" style={{ gap: '6px', marginTop: '10px', paddingTop: '8px', borderTop: '1px solid #E2E8F0' }}>
                      {linkedDocs.map((doc) => (
                        <div
                          key={doc.id}
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            gap: '8px',
                            flexWrap: 'wrap',
                            padding: '6px 10px',
                            borderRadius: '6px',
                            background: '#FFFFFF',
                            border: '1px solid #E2E8F0',
                          }}
                        >
                          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0, flex: 1 }}>
                            <FileText size={14} color="#0D9488" />
                            <div style={{ minWidth: 0 }}>
                              <div style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--navy)', wordBreak: 'break-word' }}>
                                {doc.name}
                              </div>
                              <div style={{ fontSize: '11px', color: 'var(--muted)' }}>
                                {doc.category} · {(doc.size / 1024).toFixed(0)} KB · {dateLabel(doc.uploadedAt)}
                              </div>
                            </div>
                          </div>
                          <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
                            <Button type="button" size="small" variant="ghost" onClick={() => onPreviewDoc(doc)} icon={<Eye size={13} />}>
                              Preview
                            </Button>
                            <Button
                              type="button"
                              size="small"
                              variant="ghost"
                              onClick={() => downloadFile(resolveDocumentUrl(doc), doc.name).catch((err) => toast.push(err instanceof Error ? err.message : 'Download failed.', 'error'))}
                              icon={<Download size={13} />}
                            >
                              Download
                            </Button>
                            {onRenameDoc && (
                              <Button type="button" size="small" variant="ghost" onClick={() => onRenameDoc(doc)} icon={<Edit2 size={13} />}>
                                Rename
                              </Button>
                            )}
                            {onDeleteDoc && (
                              <Button type="button" size="small" variant="ghost" onClick={() => onDeleteDoc(doc)} icon={<Trash2 size={13} />}>
                                Delete
                              </Button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Removed orders that still have linked documents */}
      {removedOrderGroups.length > 0 && (
        <div
          style={{
            border: '1px solid #E2E8F0',
            borderRadius: '10px',
            padding: '12px 14px',
            background: '#FFFBEB',
          }}
        >
          <strong style={{ fontSize: '13px', color: '#92400E', display: 'block', marginBottom: '8px' }}>
            Requested reports (removed from the list)
          </strong>
          <div className="stack" style={{ gap: '8px' }}>
            {removedOrderGroups.map(([oid, grp]) => (
              <div key={oid} className="stack" style={{ gap: '6px' }}>
                <div style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--navy)' }}>
                  {grp.label} <Badge tone="warn">Removed from list</Badge>
                </div>
                {grp.docs.map((doc) => (
                  <div
                    key={doc.id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: '8px',
                      flexWrap: 'wrap',
                      padding: '6px 10px',
                      borderRadius: '6px',
                      background: '#FFFFFF',
                      border: '1px solid #E2E8F0',
                    }}
                  >
                    <span style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--navy)' }}>{doc.name}</span>
                    <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
                      <Button type="button" size="small" variant="ghost" onClick={() => onPreviewDoc(doc)} icon={<Eye size={13} />}>
                        Preview
                      </Button>
                      <Button
                        type="button"
                        size="small"
                        variant="ghost"
                        onClick={() => downloadFile(resolveDocumentUrl(doc), doc.name).catch((err) => toast.push(err instanceof Error ? err.message : 'Download failed.', 'error'))}
                        icon={<Download size={13} />}
                      >
                        Download
                      </Button>
                      {onRenameDoc && (
                        <Button type="button" size="small" variant="ghost" onClick={() => onRenameDoc(doc)} icon={<Edit2 size={13} />}>
                          Rename
                        </Button>
                      )}
                      {onDeleteDoc && (
                        <Button type="button" size="small" variant="ghost" onClick={() => onDeleteDoc(doc)} icon={<Trash2 size={13} />}>
                          Delete
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Pending reports from earlier visits (collapsed) */}
      {(earlierPending.length > 0 || loadingEarlier) && (
        <div
          style={{
            border: '1px solid var(--line)',
            borderRadius: '10px',
            padding: '12px 14px',
            background: '#FFFFFF',
          }}
        >
          <button
            type="button"
            onClick={() => setEarlierOpen((v) => !v)}
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              width: '100%',
              background: 'transparent',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              textAlign: 'left',
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13.5px', fontWeight: 700, color: 'var(--navy)' }}>
              {earlierOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              Pending reports from earlier visits
              <Badge tone="warn">{earlierPending.length}</Badge>
            </span>
            <span style={{ fontSize: '12px', color: 'var(--muted)' }}>{earlierOpen ? 'Hide' : 'Show'}</span>
          </button>

          {earlierOpen && (
            <div className="stack" style={{ gap: '8px', marginTop: '10px' }}>
              {earlierPending.map((item) => {
                const title = formatOrderTitle(item);
                const isBusy = busyOrderId === item.orderId;
                return (
                  <div
                    key={`${item.visitId}-${item.orderId}`}
                    style={{
                      border: '1px solid #E2E8F0',
                      borderRadius: '8px',
                      padding: '10px 12px',
                      background: '#F8FAFC',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: '8px',
                      flexWrap: 'wrap',
                    }}
                  >
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>{title}</strong>
                        <Badge tone="neutral">{item.modality}</Badge>
                      </div>
                      <div style={{ fontSize: '11.5px', color: 'var(--muted)', marginTop: '2px' }}>
                        Visit {dateLabel(item.visitedAt)} ({item.visitId})
                        {item.visitStatus === 'Finalized' ? ' · Finalized visit (upload only)' : ''}
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                      {isBusy ? (
                        <span style={{ fontSize: '12px', color: '#0F766E' }}>Uploading...</span>
                      ) : (
                        <>
                          <Button
                            type="button"
                            size="small"
                            variant="secondary"
                            onClick={() => {
                              setPendingUploadTarget({
                                orderId: item.orderId,
                                name: title,
                                modality: item.modality,
                                targetVisitId: item.visitId,
                                needsSave: false,
                              });
                              fileInputRef.current?.click();
                            }}
                            icon={<UploadCloud size={13} />}
                          >
                            Upload file
                          </Button>
                          <Button
                            type="button"
                            size="small"
                            variant="secondary"
                            onClick={() =>
                              setCaptureTarget({
                                orderId: item.orderId,
                                name: title,
                                category: defaultCategoryForModality(item.modality),
                                defaultFileName: `${title} ${todayYmd()}`,
                                targetVisitId: item.visitId,
                                needsSave: false,
                              })
                            }
                            icon={<Camera size={13} />}
                          >
                            Capture
                          </Button>
                          {isDoctor && onSkipOrder && item.visitStatus === 'Draft' && (
                            <Button
                              type="button"
                              size="small"
                              variant="ghost"
                              onClick={() =>
                                setSkipTarget({
                                  visitId: item.visitId,
                                  orderId: item.orderId,
                                  name: title,
                                })
                              }
                              icon={<SkipForward size={13} />}
                            >
                              Skip
                            </Button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Capture modal for a specific requested report slot */}
      <CaptureDocumentModal
        open={Boolean(captureTarget)}
        onClose={() => setCaptureTarget(null)}
        defaultCategory={captureTarget?.category || 'Other'}
        defaultFileName={captureTarget?.defaultFileName}
        categories={categories}
        onUploadFiles={async (files, cat) => {
          if (!captureTarget) return;
          const resolved = await resolveOrderIdBeforeUpload(
            captureTarget.orderId,
            captureTarget.name,
            captureTarget.needsSave,
            captureTarget.targetVisitId,
          );
          if (!resolved) {
            throw new Error('Could not save consultation draft before uploading.');
          }
          await onUploadToOrder(resolved.orderId, files, cat, undefined, resolved.visitId);
        }}
      />

      {/* Skip reason modal */}
      <Modal
        open={Boolean(skipTarget)}
        onClose={() => {
          setSkipTarget(null);
          setSkipReason('');
        }}
        title="Skip requested report"
      >
        <div className="stack" style={{ gap: '12px' }}>
          <p style={{ margin: 0, fontSize: '13px', color: '#334155' }}>
            Mark <strong>{skipTarget?.name}</strong> as skipped for this visit? You can undo this later while the visit is Draft.
          </p>
          <div className="field">
            <label htmlFor="skip-report-reason">Reason (optional, max 200 chars)</label>
            <input
              id="skip-report-reason"
              className="control"
              maxLength={200}
              placeholder="e.g. Patient already brought outside film, Deferred to next visit"
              value={skipReason}
              onChange={(e) => setSkipReason(e.target.value)}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                setSkipTarget(null);
                setSkipReason('');
              }}
            >
              Cancel
            </Button>
            <Button type="button" onClick={submitSkip} disabled={skipping}>
              {skipping ? 'Skipping...' : 'Skip report'}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
