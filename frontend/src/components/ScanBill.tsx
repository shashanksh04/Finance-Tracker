import { ReactNode, useId, useRef, useState } from 'react';
import { Receipt } from 'lucide-react';
import toast from 'react-hot-toast';
import { useSplit } from '../hooks/useSplit';
import { ocrApi, transactionsApi } from '../services/api';
import type { Account, Category } from '../types';
import { getErrorMessage, todayISO } from '../utils/format';
import { CategoryField } from './CategoryField';
import { Modal } from './ui/Modal';

const TYPES = ['.pdf', '.png', '.jpg', '.jpeg', '.bmp', '.tiff'];
const MAX_BYTES = 10 * 1024 * 1024;

interface Scan { amount: string; description: string; merchant: string; date: string; account_id: string; category_id: string }

interface ScanBillProps {
  accounts: Account[];
  categories: Category[];
  onSaved: () => void;
  /** Draws the button that starts a scan. */
  children: (start: () => void, scanning: boolean) => ReactNode;
}

/** Pick a photo or PDF of a bill, check what was read from it, and save it as an expense. */
export function ScanBill({ accounts, categories, onSaved, children }: ScanBillProps) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const split = useSplit();
  const [scan, setScan] = useState<Scan | null>(null);
  const [scanning, setScanning] = useState(false);
  const [saving, setSaving] = useState(false);
  const change = (values: Partial<Scan>) => setScan((s) => s && { ...s, ...values });

  const read = async (file: File) => {
    if (file.size > MAX_BYTES) { toast.error('That file is over 10 MB'); return; }
    if (!TYPES.some((t) => file.name.toLowerCase().endsWith(t))) { toast.error('Choose a photo or a PDF'); return; }
    setScanning(true);
    const note = toast.loading('Reading your bill');
    try {
      const { data } = await ocrApi.scan(file);
      if (!(data.confidence > 0)) { toast.error('No text could be read from that file'); return; }
      split.change(null);
      setScan({
        amount: data.extracted_amount ? String(data.extracted_amount) : '', description: data.extracted_merchant || 'Bill payment',
        merchant: data.extracted_merchant || '', date: data.extracted_due_date || todayISO(), account_id: accounts[0]?.id || '', category_id: '',
      });
    } catch (err) { toast.error(getErrorMessage(err, 'Could not read that file')); } finally { setScanning(false); toast.dismiss(note); }
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scan) return;
    const splits = split.resolve(Number(scan.amount));
    if (!splits) return;
    setSaving(true);
    try {
      await transactionsApi.create({
        ...scan, type: 'expense', amount: Number(scan.amount), splits, description: scan.description.trim(),
        category_id: splits.length ? null : scan.category_id || null, merchant: scan.merchant || null,
      });
      toast.success('Transaction added');
      setScan(null);
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, 'Could not save the transaction')); } finally { setSaving(false); }
  };

  const text = (name: 'amount' | 'date' | 'description' | 'merchant', label: string, props: React.InputHTMLAttributes<HTMLInputElement>) => (
    <div>
      <label htmlFor={`${id}-${name}`} className="input-label">{label}</label>
      <input id={`${id}-${name}`} value={scan?.[name] || ''} onChange={(e) => change({ [name]: e.target.value })} className="input-field" {...props} />
    </div>
  );

  return (
    <>
      <input ref={input} type="file" accept={TYPES.join(',')} hidden
        onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) read(file); }} />
      {children(() => (accounts.length ? input.current?.click() : toast.error('Add an account first')), scanning)}
      <Modal isOpen={!!scan} onClose={() => setScan(null)} title="Check your bill">
        {scan && (
          <form onSubmit={save} className="space-y-4">
            <p className="flex items-start gap-2.5 text-[15px] text-surface-600 dark:text-surface-400">
              <Receipt aria-hidden="true" className="w-5 h-5 flex-shrink-0 mt-0.5 text-primary-600 dark:text-primary-400" />
              This is what we read from the bill. Fix anything that's wrong, then add it.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {text('amount', 'Amount', { type: 'number', step: '0.01', min: '0.01', required: true })}
              {text('date', 'Date', { type: 'date', required: true })}
              {text('description', 'Description', { type: 'text', required: true })}
              {text('merchant', 'Store', { type: 'text' })}
            </div>
            <div>
              <label htmlFor={`${id}-account`} className="input-label">Account</label>
              <select id={`${id}-account`} value={scan.account_id} onChange={(e) => change({ account_id: e.target.value })} className="select-field" required>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            </div>
            <CategoryField split={split} total={Number(scan.amount)} currency={accounts.find((a) => a.id === scan.account_id)?.currency}
              categories={categories.filter((c) => c.type === 'expense')} value={scan.category_id} onChange={(c) => change({ category_id: c })} />
            <div className="flex justify-end gap-3 pt-2">
              <button type="button" onClick={() => setScan(null)} className="btn-secondary">Cancel</button>
              <button type="submit" disabled={saving} className="btn-primary">Add</button>
            </div>
          </form>
        )}
      </Modal>
    </>
  );
}
