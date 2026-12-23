import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { AlertTriangle, Pencil, Trash2 } from 'lucide-react';
import type { FollowUp } from '../../types/domain';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { useToast } from '../ui/Toast';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import { Field, TextAreaField } from '../ui/Field';
import { dateLabel } from '../../utils/format';

export function todayIstDateString(): string {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
}

const editFollowUpSchema = z.object({
  date: z.string().min(1, 'Follow-up date is required.'),
  note: z.string().max(240, 'Note cannot exceed 240 characters.').optional(),
  status: z.enum(['Upcoming', 'Completed', 'Overdue', 'Rescheduled', 'Cancelled']),
});

type EditFollowUpValues = z.infer<typeof editFollowUpSchema>;

interface UseFollowUpActionsOptions {
  onUpdated?: (previous: FollowUp, updated: FollowUp) => void;
  onDeleted?: (deleted: FollowUp) => void;
}

export function useFollowUpActions(options: UseFollowUpActionsOptions = {}) {
  const { repository } = useHospitalData();
  const toast = useToast();
  const [editingItem, setEditingItem] = useState<FollowUp | null>(null);
  const [deletingItem, setDeletingItem] = useState<FollowUp | null>(null);
  const [submittingEdit, setSubmittingEdit] = useState(false);
  const [submittingDelete, setSubmittingDelete] = useState(false);

  const form = useForm<EditFollowUpValues>({
    resolver: zodResolver(editFollowUpSchema),
    defaultValues: {
      date: '',
      note: '',
      status: 'Upcoming',
    },
  });

  useEffect(() => {
    if (editingItem) {
      form.reset({
        date: editingItem.date,
        note: editingItem.note ?? '',
        status: editingItem.status,
      });
    }
  }, [editingItem, form]);

  const handleSaveEdit = form.handleSubmit(async (values) => {
    if (!editingItem || submittingEdit) return;
    const isCompleted = editingItem.status === 'Completed';
    const nextDate = isCompleted ? editingItem.date : values.date;
    const dateChanged = !isCompleted && nextDate !== editingItem.date;

    if (!isCompleted && nextDate < todayIstDateString()) {
      form.setError('date', { message: 'Follow-up date cannot be in the past (IST).' });
      return;
    }

    setSubmittingEdit(true);
    try {
      const nextStatus: FollowUp['status'] = isCompleted
        ? editingItem.status
        : dateChanged
        ? 'Rescheduled'
        : values.status;

      const patch: Record<string, unknown> = {
        note: (values.note ?? '').trim(),
      };
      if (!isCompleted) {
        patch.date = nextDate;
        patch.status = nextStatus;
        if (dateChanged) {
          patch.reminderStatus = 'Not sent';
        }
      }

      const updated = (await repository.updateFollowUp(editingItem.id, patch)) as FollowUp | void;
      const merged: FollowUp = updated ?? {
        ...editingItem,
        date: nextDate,
        note: (values.note ?? '').trim() || undefined,
        status: nextStatus,
        reminderStatus: dateChanged ? 'Not sent' : editingItem.reminderStatus,
      };
      toast.push(
        dateChanged ? 'Follow-up rescheduled and updated.' : 'Follow-up updated.',
        'success'
      );
      options.onUpdated?.(editingItem, merged);
      setEditingItem(null);
    } catch (error) {
      toast.push(error instanceof Error ? error.message : 'Could not update follow-up.', 'error');
    } finally {
      setSubmittingEdit(false);
    }
  });

  const handleConfirmDelete = async () => {
    if (!deletingItem || submittingDelete) return;
    setSubmittingDelete(true);
    try {
      if (!repository.deleteFollowUp) {
        throw new Error('Delete follow-up is not supported in this mode.');
      }
      await repository.deleteFollowUp(deletingItem.id);
      toast.push('Follow-up deleted.', 'success');
      options.onDeleted?.(deletingItem);
      setDeletingItem(null);
    } catch (error) {
      toast.push(error instanceof Error ? error.message : 'Could not delete follow-up.', 'error');
    } finally {
      setSubmittingDelete(false);
    }
  };

  const modals = (
    <>
      <Modal
        open={Boolean(editingItem)}
        title="Edit follow-up"
        subtitle={
          editingItem?.status === 'Completed'
            ? 'Completed follow-ups can only update clinical Assessment.'
            : 'Update the follow-up date, note, or status. Changing the date marks it Rescheduled.'
        }
        onClose={() => !submittingEdit && setEditingItem(null)}
        footer={
          <>
            <Button
              type="button"
              variant="secondary"
              disabled={submittingEdit}
              onClick={() => setEditingItem(null)}
            >
              Cancel
            </Button>
            <Button type="submit" form="edit-followup-form" disabled={submittingEdit}>
              {submittingEdit ? 'Saving…' : 'Save changes'}
            </Button>
          </>
        }
      >
        <form id="edit-followup-form" className="form-grid" onSubmit={handleSaveEdit} noValidate>
          <Field
            id="edit-followup-date"
            label="Follow-up date (IST)"
            type="date"
            min={editingItem?.status === 'Completed' ? undefined : todayIstDateString()}
            disabled={editingItem?.status === 'Completed' || submittingEdit}
            error={form.formState.errors.date?.message}
            {...form.register('date')}
          />
          <div className="field">
            <label htmlFor="edit-followup-status">Status</label>
            <select
              id="edit-followup-status"
              className="control"
              disabled={editingItem?.status === 'Completed' || submittingEdit}
              {...form.register('status')}
            >
              <option value="Upcoming">Upcoming</option>
              <option value="Rescheduled">Rescheduled</option>
              <option value="Completed">Completed</option>
              <option value="Cancelled">Cancelled</option>
              <option value="Overdue">Overdue</option>
            </select>
          </div>
          <TextAreaField
            id="edit-followup-note"
            label="Follow-up note (max 240 chars)"
            maxLength={240}
            className="span-2"
            disabled={submittingEdit}
            error={form.formState.errors.note?.message}
            placeholder="Doctor-entered follow-up instructions"
            {...form.register('note')}
          />
        </form>
      </Modal>

      <Modal
        open={Boolean(deletingItem)}
        title="Delete follow-up"
        subtitle={
          deletingItem
            ? `Scheduled for ${dateLabel(`${deletingItem.date}T00:00:00`)}`
            : undefined
        }
        onClose={() => !submittingDelete && setDeletingItem(null)}
        footer={
          <>
            <Button
              type="button"
              variant="secondary"
              disabled={submittingDelete}
              onClick={() => setDeletingItem(null)}
            >
              Keep follow-up
            </Button>
            <Button
              type="button"
              variant="danger"
              disabled={submittingDelete}
              onClick={handleConfirmDelete}
              icon={<Trash2 size={14} />}
            >
              {submittingDelete ? 'Deleting…' : 'Delete follow-up'}
            </Button>
          </>
        }
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {deletingItem?.status === 'Completed' && (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '10px 12px',
                borderRadius: 8,
                background: '#FEF3C7',
                border: '1px solid #F59E0B',
                color: '#92400E',
                fontSize: 13,
              }}
            >
              <AlertTriangle size={16} />
              <span>Warning: this follow-up was already marked Completed.</span>
            </div>
          )}
          <p style={{ margin: 0, color: 'var(--ink)', fontSize: 14 }}>
            Delete this follow-up? This cannot be undone.
          </p>
        </div>
      </Modal>
    </>
  );

  return {
    openEdit: (item: FollowUp) => setEditingItem(item),
    openDelete: (item: FollowUp) => setDeletingItem(item),
    modals,
  };
}

export function FollowUpRowEditDeleteButtons({
  item,
  onEdit,
  onDelete,
}: {
  item: FollowUp;
  onEdit: (item: FollowUp) => void;
  onDelete: (item: FollowUp) => void;
}) {
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      <Button
        type="button"
        variant="ghost"
        size="small"
        aria-label={`Edit follow-up ${item.id}`}
        onClick={() => onEdit(item)}
        icon={<Pencil size={13} />}
      >
        Edit
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="small"
        aria-label={`Delete follow-up ${item.id}`}
        onClick={() => onDelete(item)}
        icon={<Trash2 size={13} />}
        style={{ color: '#DC2626' }}
      >
        Delete
      </Button>
    </div>
  );
}
