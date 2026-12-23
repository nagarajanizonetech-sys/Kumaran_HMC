import { useEffect, useMemo, useState } from 'react';
import { FileText, Plus, Search, Trash2 } from 'lucide-react';
import type {
  ExamFinding,
  InvestigationCatalogItem,
  InvestigationOrder,
  InvestigationPriority,
  InvestigationSuggestion,
  PatientDocument,
} from '../../../types/domain';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Modal } from '../../../components/ui/Modal';
import { fetchInvestigationSuggestions, searchInvestigationsCatalog } from './examCatalogService';

interface InvestigationSectionProps {
  findings: ExamFinding[];
  orders: InvestigationOrder[];
  documents: PatientDocument[];
  disabled?: boolean;
  onChangeOrders: (nextOrders: InvestigationOrder[]) => void;
  onOpenDocumentsTab?: () => void;
  onJumpToOrder?: (orderId: string) => void;
}

const PRIORITY_META: Record<InvestigationPriority, { label: string; tone: 'info' | 'warn' | 'neutral' }> = {
  first_line: { label: 'First-line', tone: 'info' },
  if_needed: { label: 'If needed', tone: 'warn' },
  specialist: { label: 'Specialist', tone: 'neutral' },
};

const MODALITIES = ['All', 'X-ray', 'MRI', 'CT', 'Ultrasound', 'DEXA', 'NCV/EMG', 'Blood test', 'Other'] as const;

function suggestionKey(s: { investigationId?: string | null; bodyPart?: string | null; side?: string | null }): string {
  return `${s.investigationId || ''}::${(s.bodyPart || '').toLowerCase()}::${(s.side || '').toLowerCase()}`;
}

export function InvestigationSection({
  findings,
  orders,
  documents,
  disabled = false,
  onChangeOrders,
  onOpenDocumentsTab,
  onJumpToOrder,
}: InvestigationSectionProps) {
  const [suggestions, setSuggestions] = useState<InvestigationSuggestion[]>([]);
  const [disclaimer, setDisclaimer] = useState('Suggestions are a guide. The doctor decides what to advise.');
  const [loadingSuggestions, setLoadingSuggestions] = useState(false);

  // Add other investigation modal state
  const [otherModalOpen, setOtherModalOpen] = useState(false);
  const [catalogQuery, setCatalogQuery] = useState('');
  const [catalogModality, setCatalogModality] = useState<string>('All');
  const [catalogItems, setCatalogItems] = useState<InvestigationCatalogItem[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [selectedCatalogItem, setSelectedCatalogItem] = useState<InvestigationCatalogItem | null>(null);
  const [customName, setCustomName] = useState('');
  const [customModality, setCustomModality] = useState('Other');
  const [orderBodyPart, setOrderBodyPart] = useState('');
  const [orderSide, setOrderSide] = useState('');
  const [orderNote, setOrderNote] = useState('');

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(async () => {
      if (findings.length === 0) {
        if (active) setSuggestions([]);
        return;
      }
      setLoadingSuggestions(true);
      try {
        const res = await fetchInvestigationSuggestions(findings);
        if (active) {
          setSuggestions(res.suggestions || []);
          if (res.disclaimer) setDisclaimer(res.disclaimer);
        }
      } catch {
        if (active) setSuggestions([]);
      } finally {
        if (active) setLoadingSuggestions(false);
      }
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [findings]);

  useEffect(() => {
    if (!otherModalOpen) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      setCatalogLoading(true);
      try {
        const res = await searchInvestigationsCatalog({
          query: catalogQuery.trim() || undefined,
          modality: catalogModality === 'All' ? undefined : catalogModality,
          page: 1,
          pageSize: 50,
        });
        if (active) setCatalogItems(res.items || []);
      } catch {
        if (active) setCatalogItems([]);
      } finally {
        if (active) setCatalogLoading(false);
      }
    }, 150);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [otherModalOpen, catalogQuery, catalogModality]);

  const activeSuggestionKeys = useMemo(() => {
    const map = new Map<string, InvestigationSuggestion>();
    suggestions.forEach((s) => map.set(suggestionKey(s), s));
    return map;
  }, [suggestions]);

  const advisedKeySet = useMemo(() => {
    const set = new Set<string>();
    orders.forEach((o) => {
      if (o.investigationId) {
        set.add(suggestionKey(o));
      }
    });
    return set;
  }, [orders]);

  const groupedSuggestions = useMemo(() => {
    const order: InvestigationPriority[] = ['first_line', 'if_needed', 'specialist'];
    return order
      .map((prio) => ({
        priority: prio,
        items: suggestions.filter((s) => s.priority === prio),
      }))
      .filter((g) => g.items.length > 0);
  }, [suggestions]);

  const toggleSuggestion = (s: InvestigationSuggestion) => {
    if (disabled) return;
    const key = suggestionKey(s);
    if (advisedKeySet.has(key)) {
      onChangeOrders(orders.filter((o) => suggestionKey(o) !== key));
    } else {
      const next: InvestigationOrder = {
        id: `TMP-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
        investigationId: s.investigationId,
        name: s.displayName || s.name,
        modality: s.modality,
        defaultView: s.defaultView,
        bodyPart: s.bodyPart ?? null,
        side: s.side ?? null,
        note: '',
        reason: s.reason,
        priority: s.priority,
        advisedAt: new Date().toISOString(),
        isCustom: false,
      };
      onChangeOrders([...orders, next]);
    }
  };

  const openOtherModal = () => {
    setSelectedCatalogItem(null);
    setCustomName('');
    setCustomModality('Other');
    setOrderBodyPart('');
    setOrderSide('');
    setOrderNote('');
    setCatalogQuery('');
    setCatalogModality('All');
    setOtherModalOpen(true);
  };

  const handleAddOther = () => {
    const name = selectedCatalogItem
      ? selectedCatalogItem.defaultView &&
        !selectedCatalogItem.name.toLowerCase().includes(selectedCatalogItem.defaultView.toLowerCase())
        ? `${selectedCatalogItem.name} (${selectedCatalogItem.defaultView})`
        : selectedCatalogItem.name
      : customName.trim();
    if (!name) return;

    const next: InvestigationOrder = {
      id: `TMP-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
      investigationId: selectedCatalogItem?.id ?? null,
      name,
      modality: selectedCatalogItem?.modality ?? customModality,
      defaultView: selectedCatalogItem?.defaultView ?? '',
      bodyPart: orderBodyPart.trim() || null,
      side: orderSide.trim() || null,
      note: orderNote.trim(),
      reason: '',
      priority: null,
      advisedAt: new Date().toISOString(),
      isCustom: !selectedCatalogItem,
    };
    onChangeOrders([...orders, next]);
    setOtherModalOpen(false);
  };

  const invDocs = useMemo(
    () => documents.filter((d) => d.category === 'Imaging' || d.category === 'Lab report'),
    [documents],
  );

  return (
    <div className="stack" style={{ gap: '14px' }}>
      <div
        style={{
          padding: '8px 12px',
          borderRadius: '8px',
          background: '#F0F9FF',
          border: '1px solid #BAE6FD',
          color: '#0369A1',
          fontSize: '12px',
          fontWeight: 500,
        }}
      >
        {disclaimer}
      </div>

      {/* Suggested for these findings */}
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '8px' }}>
          <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>
            Suggested for these findings
          </strong>
          {!disabled && (
            <Button type="button" variant="secondary" size="small" onClick={openOtherModal} icon={<Plus size={14} />}>
              Add other investigation
            </Button>
          )}
        </div>

        {findings.length === 0 ? (
          <p style={{ margin: 0, fontSize: '12.5px', color: 'var(--muted)' }}>
            Add an examination finding above to see rule-based investigation suggestions, or click &ldquo;Add other investigation&rdquo;.
          </p>
        ) : loadingSuggestions ? (
          <p style={{ margin: 0, fontSize: '12.5px', color: 'var(--muted)' }}>Loading suggestions...</p>
        ) : groupedSuggestions.length === 0 ? (
          <p style={{ margin: 0, fontSize: '12.5px', color: 'var(--muted)' }}>
            No specific rule-based suggestions for the current findings. Use &ldquo;Add other investigation&rdquo; if needed.
          </p>
        ) : (
          <div className="stack" style={{ gap: '10px' }}>
            {groupedSuggestions.map((group) => {
              const meta = PRIORITY_META[group.priority];
              return (
                <div key={group.priority} className="stack" style={{ gap: '6px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Badge tone={meta.tone}>{meta.label}</Badge>
                  </div>
                  <div className="stack" style={{ gap: '6px' }}>
                    {group.items.map((s) => {
                      const key = suggestionKey(s);
                      const checked = advisedKeySet.has(key);
                      const targetLabel = [s.side, s.bodyPart].filter(Boolean).join(' ');
                      return (
                        <label
                          key={key}
                          style={{
                            display: 'flex',
                            alignItems: 'flex-start',
                            gap: '10px',
                            padding: '10px 12px',
                            borderRadius: '8px',
                            border: checked ? '1.5px solid #0EA5B0' : '1px solid var(--line)',
                            background: checked ? '#F0FDFA' : '#FFFFFF',
                            cursor: disabled ? 'default' : 'pointer',
                          }}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={disabled}
                            onChange={() => toggleSuggestion(s)}
                            style={{ marginTop: '3px' }}
                          />
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--navy)' }}>
                              {s.displayName}
                              {targetLabel ? ` — ${targetLabel}` : ''}
                            </div>
                            <div style={{ fontSize: '12px', color: 'var(--muted)', marginTop: '2px' }}>
                              Reason: {s.reasons.join(' · ')}
                            </div>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Advised investigations list */}
      <div style={{ borderTop: '1px solid var(--line)', paddingTop: '12px' }}>
        <strong style={{ fontSize: '13px', color: 'var(--navy)', display: 'block', marginBottom: '8px' }}>
          Advised investigations ({orders.length})
        </strong>
        {orders.length === 0 ? (
          <p style={{ margin: 0, fontSize: '12.5px', color: 'var(--muted)' }}>
            No investigations advised yet. Tick suggestions above or add another investigation.
          </p>
        ) : (
          <div className="stack" style={{ gap: '8px' }}>
            {orders.map((order) => {
              const noLongerSuggested =
                Boolean(order.investigationId) &&
                !order.isCustom &&
                !activeSuggestionKeys.has(suggestionKey(order));
              const part = [order.side, order.bodyPart].filter(Boolean).join(' ');
              const linkedCount = documents.filter((d) => d.investigationOrderId === order.id).length;
              const derivedStatus = linkedCount > 0 ? 'Received' : order.skipped ? 'Skipped' : 'Pending';
              const statusTone = derivedStatus === 'Received' ? 'success' : derivedStatus === 'Skipped' ? 'neutral' : 'warn';
              return (
                <div
                  key={order.id}
                  style={{
                    border: '1px solid var(--line)',
                    borderRadius: '8px',
                    padding: '10px 12px',
                    background: '#FFFFFF',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>
                        {order.name}
                        {part ? ` (${part})` : ''}
                      </strong>
                      <Badge tone="neutral">{order.modality}</Badge>
                      <button
                        type="button"
                        onClick={() => (onJumpToOrder ? onJumpToOrder(order.id) : onOpenDocumentsTab?.())}
                        title="Open in Documents tab"
                        style={{ background: 'transparent', border: 0, padding: 0, cursor: 'pointer' }}
                      >
                        <Badge tone={statusTone}>
                          {derivedStatus === 'Received' ? `Received (${linkedCount})` : derivedStatus}
                        </Badge>
                      </button>
                      {noLongerSuggested && (
                        <Badge tone="warn">No longer suggested</Badge>
                      )}
                    </div>
                    {!disabled && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="small"
                        onClick={() => onChangeOrders(orders.filter((o) => o.id !== order.id))}
                        icon={<Trash2 size={13} />}
                      >
                        Remove
                      </Button>
                    )}
                  </div>
                  {order.reason && (
                    <div style={{ fontSize: '11.5px', color: 'var(--muted)', marginTop: '2px' }}>
                      {order.reason}
                    </div>
                  )}
                  <input
                    className="control"
                    disabled={disabled}
                    placeholder="Optional note / instructions for lab or radiology..."
                    value={order.note ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      onChangeOrders(orders.map((o) => (o.id === order.id ? { ...o, note: val } : o)));
                    }}
                    style={{ marginTop: '8px', width: '100%' }}
                  />
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Uploaded Imaging & Lab Report link/count */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '8px',
          padding: '10px 12px',
          borderRadius: '8px',
          background: '#F8FAFC',
          border: '1px solid var(--line)',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', color: '#334155' }}>
          <FileText size={14} color="#0D9488" />
          Uploaded Imaging &amp; Lab reports for this visit: <strong>{invDocs.length}</strong>
        </span>
        {onOpenDocumentsTab && (
          <Button type="button" variant="ghost" size="small" onClick={onOpenDocumentsTab}>
            Open Documents tab
          </Button>
        )}
      </div>

      <Modal open={otherModalOpen} onClose={() => setOtherModalOpen(false)} title="Add Investigation" wide>
        <div className="stack" style={{ gap: '12px' }}>
          <div className="search-field">
            <Search size={15} />
            <input
              type="search"
              aria-label="Search investigations"
              placeholder="Search X-ray, MRI, CT, Ultrasound, DEXA, NCV, ESR, CRP..."
              value={catalogQuery}
              onChange={(e) => setCatalogQuery(e.target.value)}
              autoFocus
            />
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
            {MODALITIES.map((mod) => (
              <Button
                key={mod}
                type="button"
                size="small"
                variant={catalogModality === mod ? 'primary' : 'secondary'}
                onClick={() => setCatalogModality(mod)}
              >
                {mod}
              </Button>
            ))}
          </div>

          <div
            style={{
              maxHeight: '210px',
              overflowY: 'auto',
              border: '1px solid var(--line)',
              borderRadius: '8px',
              padding: '6px',
            }}
          >
            {catalogLoading ? (
              <p style={{ margin: 8, fontSize: '12.5px', color: 'var(--muted)' }}>Searching catalog...</p>
            ) : catalogItems.length === 0 ? (
              <p style={{ margin: 8, fontSize: '12.5px', color: 'var(--muted)' }}>No matching catalog tests. Enter custom below.</p>
            ) : (
              <div className="stack" style={{ gap: '4px' }}>
                {catalogItems.map((item) => {
                  const selected = selectedCatalogItem?.id === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setSelectedCatalogItem(selected ? null : item);
                        if (!selected) setCustomName('');
                      }}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '8px 10px',
                        borderRadius: '6px',
                        border: selected ? '1.5px solid #0EA5B0' : '1px solid transparent',
                        background: selected ? '#F0FDFA' : 'transparent',
                        textAlign: 'left',
                        cursor: 'pointer',
                        width: '100%',
                      }}
                    >
                      <span>
                        <strong style={{ fontSize: '13px', color: 'var(--navy)' }}>{item.name}</strong>
                        {item.defaultView && (
                          <span style={{ fontSize: '12px', color: 'var(--muted)', marginLeft: '6px' }}>
                            ({item.defaultView})
                          </span>
                        )}
                      </span>
                      <Badge tone="neutral">{item.modality}</Badge>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {!selectedCatalogItem && (
            <div className="form-grid two">
              <div className="field">
                <label htmlFor="custom-inv-name">Or enter custom investigation</label>
                <input
                  id="custom-inv-name"
                  className="control"
                  placeholder="e.g. HLA-B27, Nerve Ultrasound..."
                  value={customName}
                  onChange={(e) => setCustomName(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="custom-inv-modality">Modality</label>
                <select
                  id="custom-inv-modality"
                  className="control"
                  value={customModality}
                  onChange={(e) => setCustomModality(e.target.value)}
                >
                  {MODALITIES.filter((m) => m !== 'All').map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          <div className="form-grid two">
            <div className="field">
              <label htmlFor="other-inv-part">Body part (optional)</label>
              <input
                id="other-inv-part"
                className="control"
                placeholder="e.g. Knee, Spine"
                value={orderBodyPart}
                onChange={(e) => setOrderBodyPart(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="other-inv-side">Side (optional)</label>
              <select
                id="other-inv-side"
                className="control"
                value={orderSide}
                onChange={(e) => setOrderSide(e.target.value)}
              >
                <option value="">Not specified</option>
                <option value="Left">Left</option>
                <option value="Right">Right</option>
                <option value="Both">Both</option>
              </select>
            </div>
          </div>

          <div className="field">
            <label htmlFor="other-inv-note">Note (optional)</label>
            <input
              id="other-inv-note"
              className="control"
              placeholder="Clinical note or special view..."
              value={orderNote}
              onChange={(e) => setOrderNote(e.target.value)}
            />
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            <Button type="button" variant="ghost" onClick={() => setOtherModalOpen(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              onClick={handleAddOther}
              disabled={!selectedCatalogItem && !customName.trim()}
            >
              Add to advised list
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
