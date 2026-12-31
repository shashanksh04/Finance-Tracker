import { useEffect, useId, useRef, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Check, Paperclip, Trash2, Undo2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { billsApi, ocrApi } from '../services/api';
import type { Bill, Category } from '../types';
import { formatDayInText, getErrorMessage, inputAmount, todayISO } from '../utils/format';
import { BillForm, billSchema } from '../utils/validation';
import { Modal } from './ui/Modal';

const TYPES = ['.pdf', '.png', '.jpg', '.jpeg', '.bmp', '.tiff'];
const MAX_BYTES = 10 * 1024 * 1024;

interface BillModalProps {
  /** A saved bill, "new", or null while closed. */
  bill: Bill | 'new' | null;
  categories: Category[];
  onClose: () => void;
  onSaved: () => void;
  onPay: (bill: Bill) => void;
}

/** Add, change, delete or undo paying a bill. */
export function BillModal({ bill, categories, onClose, onSaved, onPay }: BillModalProps) {
  const id = useId();
  const editing = bill && bill !== 'new' ? bill : null;
  const picker = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, setValue, getValues, formState: { errors } } = useForm<BillForm>({ resolver: zodResolver(billSchema) });

  useEffect(() => {
    if (!bill) return;
    setFile(null);
    reset(editing
      ? { name: editing.name, amount: inputAmount(editing.amount) as unknown as number, due_date: editing.due_date, category_id: editing.category_id || '', notes: editing.notes || '' }
      : { name: '', amount: '' as unknown as number, due_date: todayISO(), category_id: '', notes: '' });
  }, [bill]);

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, problem)); } finally { setBusy(false); }
  };

  const save = (form: BillForm) => run(async () => {
    const data = { ...form, category_id: form.category_id || null, notes: form.notes || null };
    const { data: saved } = editing ? await billsApi.update(editing.id, data) : await billsApi.create(data);
    if (file) {
      await billsApi.upload(saved.id, file).catch((err) => toast.error(`The bill is saved, but not its file. ${getErrorMessage(err, '')}`));
    }
  }, editing ? 'Changes saved' : 'Bill added', 'Could not save the bill');

  /** Fills in what can be read from a photo or PDF of the bill. */
  const attach = async (chosen: File) => {
    if (chosen.size > MAX_BYTES) { toast.error('That file is over 10 MB'); return; }
    if (!TYPES.some((t) => chosen.name.toLowerCase().endsWith(t))) { toast.error('Choose a photo or a PDF'); return; }
    setFile(chosen);
    setBusy(true);
    try {
      const { data } = await ocrApi.scan(chosen);
      const read = [data.extracted_amount && 'amount', data.extracted_due_date && 'due date'].filter(Boolean);
      if (data.extracted_amount) setValue('amount', data.extracted_amount, { shouldValidate: true });
      if (data.extracted_due_date) setValue('due_date', data.extracted_due_date, { shouldValidate: true });
      if (data.extracted_merchant && !getValues('name')) setValue('name', data.extracted_merchant, { shouldValidate: true });
      if (read.length) toast.success(`Filled in the ${read.join(' and ')} from your file. Check before you save.`);
    } catch { /* The file can still be attached. */ } finally { setBusy(false); }
  };

  const problem = (name: keyof BillForm) =>
    errors[name] && <p id={`${id}-${name}-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors[name]?.message}</p>;
  const field = (name: keyof BillForm) => ({
    id: `${id}-${name}`, 'aria-invalid': !!errors[name], 'aria-describedby': errors[name] ? `${id}-${name}-error` : undefined, ...register(name),
  });

  return (
    <Modal isOpen={!!bill} onClose={onClose} title={editing ? 'Edit bill' : 'Add bill'}>
      <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
        {editing && (
          <div className="flex flex-wrap items-center justify-between gap-3 p-3 pl-4 rounded-2xl bg-surface-100 dark:bg-surface-800">
            <span className="text-[15px]">{editing.is_paid
              ? `Paid${editing.paid_date ? ` ${formatDayInText(editing.paid_date)}` : ''}${editing.paid_from ? ` from ${editing.paid_from}` : ''}`
              : 'Not paid yet'}</span>
            {editing.is_paid ? (
              <button type="button" disabled={busy} className="btn-secondary"
                onClick={() => run(() => billsApi.unpay(editing.id), editing.paid_from ? `Payment removed from ${editing.paid_from}` : 'Marked as not paid', 'Could not undo it')}>
                <Undo2 aria-hidden="true" className="w-4 h-4" /> {editing.paid_from ? 'Undo payment' : 'Not paid'}
              </button>
            ) : <button type="button" disabled={busy} onClick={() => { onClose(); onPay(editing); }} className="btn-primary"><Check aria-hidden="true" className="w-4 h-4" /> Mark paid</button>}
          </div>
        )}
        <div>
          <label htmlFor={`${id}-name`} className="input-label">Name</label>
          <input type="text" {...field('name')} className="input-field" placeholder="Electric" />
          {problem('name')}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor={`${id}-amount`} className="input-label">Amount</label>
            <input type="number" inputMode="decimal" step="0.01" min="0" placeholder="0.00" {...field('amount')} className="input-field" />
            {problem('amount')}
          </div>
          <div>
            <label htmlFor={`${id}-due_date`} className="input-label">Due</label>
            <input type="date" {...field('due_date')} className="input-field" />
            {problem('due_date')}
          </div>
        </div>
        <div>
          <label htmlFor={`${id}-category_id`} className="input-label">Category</label>
          <select {...field('category_id')} className="select-field">
            <option value="">No category</option>
            {categories.filter((c) => c.type === 'expense').map((c) => <option key={c.id} value={c.id}>{c.icon || ''} {c.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={`${id}-notes`} className="input-label">Notes</label>
          <textarea {...field('notes')} rows={2} className="input-field" placeholder="Optional" />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <input ref={picker} type="file" accept={TYPES.join(',')} hidden onChange={(e) => { const chosen = e.target.files?.[0]; e.target.value = ''; if (chosen) attach(chosen); }} />
          <button type="button" disabled={busy} onClick={() => picker.current?.click()} className="btn-soft">
            <Paperclip aria-hidden="true" className="w-4 h-4" /> {file || editing?.file_path ? 'Change file' : 'Attach photo or PDF'}
          </button>
          <span className="min-w-0 break-words text-sm text-surface-500 dark:text-surface-400">{file ? file.name : editing?.file_path ? 'File attached' : 'We fill in what we can read.'}</span>
        </div>
        {!editing && <p className="text-sm text-surface-500 dark:text-surface-400">For something that comes back every month, add it under Repeating instead.</p>}
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          {editing && (
            <button type="button" disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"
              onClick={() => { if (confirm(`Delete ${editing.name}?${editing.paid_from ? ' Its payment stays in Transactions.' : ''}`)) run(() => billsApi.delete(editing.id), 'Bill deleted', 'Could not delete the bill'); }}>
              <Trash2 aria-hidden="true" className="w-4 h-4" /> Delete
            </button>
          )}
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" disabled={busy} className="btn-primary">{editing ? 'Save' : 'Add'}</button>
        </div>
      </form>
    </Modal>
  );
}
