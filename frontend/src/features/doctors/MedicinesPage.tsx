import { useCallback, useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Pencil, Pill, Plus, Search, Trash2 } from 'lucide-react';
import type { MedicineCatalogItem, MedicineForm } from '../../types/domain';
import { useAuth } from '../../services/auth/AuthContext';
import { hospitalApi } from '../../services/api/hospitalApi';
import { DATA_MODE } from '../../services/repositories/mode';
import { useToast } from '../../components/ui/Toast';
import { PageHeading } from '../../components/shared/Primitives';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, SectionHeading } from '../../components/ui/Card';
import { EmptyState } from '../../components/ui/EmptyState';
import { Modal } from '../../components/ui/Modal';
import { Field, TextAreaField } from '../../components/ui/Field';
import { TablePagination } from '../../components/ui/Pagination';

const MEDICINE_FORMS: MedicineForm[] = [
  'Tablet',
  'Capsule',
  'Syrup',
  'Injection',
  'Ointment/Gel',
  'Drops',
  'Other',
];

const medicineFormSchema = z.object({
  name: z.string().trim().min(1, 'Medicine name is required.').max(200, 'Max 200 characters.'),
  strength: z.string().trim().max(100, 'Max 100 characters.'),
  form: z.enum(['Tablet', 'Capsule', 'Syrup', 'Injection', 'Ointment/Gel', 'Drops', 'Other']),
  defaultDosage: z.string().trim().max(100, 'Max 100 characters.'),
  defaultRoute: z.string().trim().max(64, 'Max 64 characters.'),
  defaultFrequency: z.string().trim().max(100, 'Max 100 characters.'),
  defaultDuration: z.string().trim().max(100, 'Max 100 characters.'),
  defaultInstructions: z.string().trim().max(500, 'Max 500 characters.'),
  isActive: z.boolean(),
});

type MedicineFormValues = z.infer<typeof medicineFormSchema>;

const BLANK_VALUES: MedicineFormValues = {
  name: '',
  strength: '',
  form: 'Tablet',
  defaultDosage: '1 Tab',
  defaultRoute: 'Oral',
  defaultFrequency: 'Twice daily (BD)',
  defaultDuration: '5 Days',
  defaultInstructions: '',
  isActive: true,
};

export function MedicinesPage() {
  const { user } = useAuth();
  const toast = useToast();

  const [items, setItems] = useState<MedicineCatalogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<MedicineCatalogItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState<MedicineCatalogItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const form = useForm<MedicineFormValues>({
    resolver: zodResolver(medicineFormSchema),
    defaultValues: BLANK_VALUES,
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedQuery(query);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [query]);

  const load = useCallback(async () => {
    if (DATA_MODE !== 'api') {
      setItems([]);
      setTotal(0);
      setLoading(false);
      return;
    }
    setLoading(true);
    setLoadError(null);
    try {
      const res = await hospitalApi.listMedicines({
        query: debouncedQuery.trim() || undefined,
        page,
        pageSize,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not load medicines catalog.';
      setLoadError(msg);
    } finally {
      setLoading(false);
    }
  }, [debouncedQuery, page, pageSize]);

  useEffect(() => {
    load();
  }, [load]);

  if (user?.role === 'reception') {
    return <Navigate to="/reception/dashboard" replace />;
  }

  const openAdd = () => {
    setEditing(null);
    form.reset(BLANK_VALUES);
    setModalOpen(true);
  };

  const openEdit = (item: MedicineCatalogItem) => {
    setEditing(item);
    form.reset({
      name: item.name,
      strength: item.strength,
      form: item.form,
      defaultDosage: item.defaultDosage,
      defaultRoute: item.defaultRoute,
      defaultFrequency: item.defaultFrequency,
      defaultDuration: item.defaultDuration,
      defaultInstructions: item.defaultInstructions,
      isActive: item.isActive,
    });
    setModalOpen(true);
  };

  const onSubmit = form.handleSubmit(async (values) => {
    if (saving) return;
    setSaving(true);
    try {
      if (editing) {
        await hospitalApi.updateMedicine(editing.id, values);
        toast.push(`Updated "${values.name}".`, 'success');
      } else {
        await hospitalApi.createMedicine(values);
        toast.push(`Added "${values.name}" to Medicines catalog.`, 'success');
      }
      setModalOpen(false);
      await load();
    } catch (err: any) {
      if (err?.code === 'DUPLICATE_MEDICINE' || err?.status === 409) {
        const msg = 'A medicine with this name and strength already exists in the catalog.';
        form.setError('name', { message: msg });
        toast.push(msg, 'error');
      } else {
        toast.push(err instanceof Error ? err.message : 'Could not save medicine.', 'error');
      }
    } finally {
      setSaving(false);
    }
  });

  const confirmDelete = async () => {
    if (!deleting || isDeleting) return;
    setIsDeleting(true);
    try {
      await hospitalApi.deleteMedicine(deleting.id);
      toast.push(`Deleted "${deleting.name}" from catalog. Existing prescriptions remain unchanged.`, 'success');
      setDeleting(null);
      await load();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Could not delete medicine.', 'error');
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <>
      <PageHeading
        eyebrow="Orthopaedics · Formulary"
        title="Medicines"
        description="Manage standard orthopaedic medicines and defaults used for fast prescription entry."
        actions={
          <Button onClick={openAdd} icon={<Plus size={15} />}>
            Add medicine
          </Button>
        }
      />

      <Card padded={false}>
        <div style={{ padding: '20px 24px 0' }}>
          <SectionHeading
            title="Medicine catalog"
            subtitle="Changes only affect future prescriptions; past saved prescriptions keep their original snapshot."
          />
        </div>

        <div className="toolbar" style={{ padding: '0 24px' }}>
          <div className="search-field">
            <Search size={15} />
            <input
              aria-label="Search medicines"
              placeholder="Search by medicine name or strength..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <span className="result-count">{total} {total === 1 ? 'medicine' : 'medicines'}</span>
        </div>

        {loadError ? (
          <EmptyState
            title="Could not load medicines"
            message={loadError}
            icon={<Pill size={18} />}
            action={<Button size="small" onClick={load}>Retry</Button>}
          />
        ) : loading && items.length === 0 ? (
          <div style={{ padding: 24, color: 'var(--muted)', fontSize: 13 }}>Loading medicines…</div>
        ) : items.length > 0 ? (
          <>
            <div className="table-wrap responsive-cards">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="serial-col">S.No</th>
                    <th>Name</th>
                    <th>Strength</th>
                    <th>Form</th>
                    <th>Default dosage / frequency / duration</th>
                    <th style={{ textAlign: 'center', width: 100 }}>Status</th>
                    <th className="actions-col" style={{ textAlign: 'right', width: 170 }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item, idx) => {
                    const sno = (page - 1) * pageSize + idx + 1;
                    return (
                      <tr key={item.id}>
                        <td className="serial-cell">{sno}</td>
                        <td>
                          <strong>{item.name}</strong>
                          {item.defaultInstructions && (
                            <span className="table-subtext">{item.defaultInstructions}</span>
                          )}
                        </td>
                        <td>{item.strength || '—'}</td>
                        <td>{item.form}</td>
                        <td>
                          {[item.defaultDosage, item.defaultFrequency, item.defaultDuration]
                            .filter(Boolean)
                            .join(' · ') || '—'}
                        </td>
                        <td style={{ textAlign: 'center' }}>
                          <Badge tone={item.isActive ? 'success' : 'neutral'}>
                            {item.isActive ? 'Active' : 'Inactive'}
                          </Badge>
                        </td>
                        <td className="actions-cell" style={{ textAlign: 'right' }}>
                          <div style={{ display: 'inline-flex', gap: 4 }}>
                            <Button
                              variant="ghost"
                              size="small"
                              aria-label={`Edit ${item.name}`}
                              onClick={() => openEdit(item)}
                              icon={<Pencil size={13} />}
                            >
                              Edit
                            </Button>
                            <Button
                              variant="ghost"
                              size="small"
                              aria-label={`Delete ${item.name}`}
                              onClick={() => setDeleting(item)}
                              icon={<Trash2 size={13} />}
                              style={{ color: '#DC2626' }}
                            >
                              Delete
                            </Button>
                          </div>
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
              onPageSizeChange={(next) => {
                setPageSize(next);
                setPage(1);
              }}
            />
          </>
        ) : (
          <EmptyState
            title="No medicines found"
            message={debouncedQuery ? 'No medicines matched your search.' : 'Add your first medicine to build the clinic formulary.'}
            icon={<Pill size={18} />}
            action={
              !debouncedQuery ? (
                <Button size="small" onClick={openAdd} icon={<Plus size={14} />}>
                  Add your first medicine
                </Button>
              ) : undefined
            }
          />
        )}
      </Card>

      <Modal
        open={modalOpen}
        title={editing ? 'Edit medicine' : 'Add medicine'}
        subtitle="Configure default prescription fields for this medicine."
        onClose={() => !saving && setModalOpen(false)}
        footer={
          <>
            <Button type="button" variant="secondary" disabled={saving} onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="medicine-catalog-form" disabled={saving}>
              {saving ? 'Saving…' : editing ? 'Save changes' : 'Add medicine'}
            </Button>
          </>
        }
      >
        <form id="medicine-catalog-form" className="form-grid two" onSubmit={onSubmit} noValidate>
          <Field
            id="med-name"
            label="Medicine name"
            required
            maxLength={200}
            disabled={saving}
            placeholder="e.g. Tab. Aceclofenac + Paracetamol"
            error={form.formState.errors.name?.message}
            {...form.register('name')}
          />
          <Field
            id="med-strength"
            label="Strength"
            maxLength={100}
            disabled={saving}
            placeholder="e.g. 100mg / 325mg"
            error={form.formState.errors.strength?.message}
            {...form.register('strength')}
          />
          <div className="field">
            <label htmlFor="med-form">Form</label>
            <select id="med-form" className="control" disabled={saving} {...form.register('form')}>
              {MEDICINE_FORMS.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          </div>
          <Field
            id="med-route"
            label="Default route"
            maxLength={64}
            disabled={saving}
            placeholder="Oral, Topical..."
            error={form.formState.errors.defaultRoute?.message}
            {...form.register('defaultRoute')}
          />
          <Field
            id="med-dosage"
            label="Default dosage"
            maxLength={100}
            disabled={saving}
            placeholder="e.g. 1 Tab"
            error={form.formState.errors.defaultDosage?.message}
            {...form.register('defaultDosage')}
          />
          <Field
            id="med-frequency"
            label="Default frequency"
            maxLength={100}
            disabled={saving}
            placeholder="e.g. Twice daily (BD)"
            error={form.formState.errors.defaultFrequency?.message}
            {...form.register('defaultFrequency')}
          />
          <Field
            id="med-duration"
            label="Default duration"
            maxLength={100}
            disabled={saving}
            placeholder="e.g. 5 Days"
            error={form.formState.errors.defaultDuration?.message}
            {...form.register('defaultDuration')}
          />
          <div className="field" style={{ justifyContent: 'center' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', marginTop: 18 }}>
              <input type="checkbox" disabled={saving} {...form.register('isActive')} />
              <span>Active in prescription picker</span>
            </label>
          </div>
          <TextAreaField
            id="med-instructions"
            label="Default instructions"
            maxLength={500}
            className="span-2"
            disabled={saving}
            placeholder="e.g. Take after meals"
            error={form.formState.errors.defaultInstructions?.message}
            {...form.register('defaultInstructions')}
          />
        </form>
      </Modal>

      <Modal
        open={Boolean(deleting)}
        title="Delete medicine"
        subtitle={deleting ? `${deleting.name}${deleting.strength ? ` (${deleting.strength})` : ''}` : undefined}
        onClose={() => !isDeleting && setDeleting(null)}
        footer={
          <>
            <Button type="button" variant="secondary" disabled={isDeleting} onClick={() => setDeleting(null)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              disabled={isDeleting}
              onClick={confirmDelete}
              icon={<Trash2 size={14} />}
            >
              {isDeleting ? 'Deleting…' : 'Delete medicine'}
            </Button>
          </>
        }
      >
        <p style={{ margin: 0, fontSize: 14, color: 'var(--ink)' }}>
          Remove this medicine from the catalog? Existing saved prescriptions will not be affected.
        </p>
      </Modal>
    </>
  );
}
