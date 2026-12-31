import { useEffect, useId, useRef, useState } from 'react';
import { AlertCircle, Check, Upload } from 'lucide-react';
import { accountsApi, importApi, toList } from '../../services/api';
import type { Account } from '../../types';
import { cn, formatCurrency, formatDay, getErrorMessage } from '../../utils/format';
import { Modal } from '../ui/Modal';

const FIELDS = [
  ['date', 'Date'], ['amount', 'Amount'], ['description', 'Description'], ['type', 'Money in or out'],
  ['category', 'Category'], ['account', 'Account'], ['merchant', 'Store'],
] as const;
type Mapping = Partial<Record<(typeof FIELDS)[number][0] | 'forced_type', string | null>>;

interface Row {
  row_number: number;
  date?: string | null;
  amount?: number | null;
  description?: string | null;
  type?: string | null;
  category?: string | null;
  account?: string | null;
  merchant?: string | null;
  errors: string[];
}
interface Preview { total_rows: number; error_rows: number; columns: string[]; rows: Row[]; detected_mapping?: Mapping | null; positive_amounts: 'income' | 'expense' }
interface Result { imported: number; skipped: number; errors: string[] }

type Step = 'file' | 'columns' | 'check' | 'done';
const TITLES: Record<Step, string> = { file: 'Import transactions', columns: 'Match the columns', check: 'Check before importing', done: 'Import finished' };
const STEPS: Step[] = ['file', 'columns', 'check'];
const HINT = 'text-[15px] text-surface-600 dark:text-surface-400';
const rows = (n: number) => `${n.toLocaleString()} ${n === 1 ? 'row' : 'rows'}`;
/** The server starts each problem with its row number, which the list already shows. */
const problem = (text: string) => text.replace(/^Row \d+: /, '');

/** Bring in a bank's CSV or Excel file: pick it, match its columns, check the rows, import. */
export function ImportModal({ onClose }: { onClose: () => void }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [step, setStep] = useState<Step>('file');
  const [file, setFile] = useState<File | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState('');
  const [mapping, setMapping] = useState<Mapping>({});
  const [positive, setPositive] = useState<'income' | 'expense'>('expense');
  const [preview, setPreview] = useState<Preview | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [over, setOver] = useState(false);

  useEffect(() => {
    accountsApi.getAll().then(({ data }) => {
      const list: Account[] = toList(data);
      setAccounts(list);
      setAccountId((list.find((a) => a.type === 'checking') || list[0])?.id || '');
    }).catch((err) => setError(getErrorMessage(err, 'Could not load your accounts')));
  }, []);

  const run = async (work: () => Promise<void>, fallback: string) => {
    setBusy(true);
    setError('');
    try { await work(); } catch (err) { setError(getErrorMessage(err, fallback)); } finally { setBusy(false); }
  };
  const options = {
    column_mapping: mapping, positive_amounts: positive, default_account_id: accountId || null, skip_first_row: true,
    create_missing_accounts: true, create_missing_categories: true,
  };

  const open = (picked: File) => {
    if (!/\.(csv|txt|xlsx)$/i.test(picked.name)) { setError('Choose a CSV or Excel (.xlsx) file'); return; }
    run(async () => {
      const { data } = await importApi.preview(picked, { skip_first_row: true });
      if (!data.total_rows) { setError('That file has no rows to import'); return; }
      setFile(picked);
      setPreview(data);
      setMapping(data.detected_mapping || {});
      setPositive(data.positive_amounts);
      setStep('columns');
    }, 'Could not read that file');
  };

  const check = (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    run(async () => {
      const { data } = await importApi.preview(file, options);
      setPreview(data);
      setStep('check');
    }, 'Could not read that file');
  };

  const importAll = () => file && run(async () => {
    const { data } = await importApi.execute(file, options);
    setResult(data);
    setStep('done');
  }, 'Could not import the file');

  const back = (to: Step) => { setError(''); setStep(to); };
  const account = accounts.find((a) => a.id === accountId);
  // Only the signs tell which way the money went.
  const signs = !mapping.forced_type && (!mapping.type || mapping.type === mapping.amount);
  const shown = preview?.rows.length || 0;
  const everyRowShown = shown === preview?.total_rows;
  const ready = (preview?.total_rows || 0) - (preview?.error_rows || 0);

  return (
    <Modal isOpen onClose={onClose} title={TITLES[step]}>
      {step !== 'done' && <p className="mb-3 text-sm font-semibold text-surface-500 dark:text-surface-400">Step {STEPS.indexOf(step) + 1} of {STEPS.length}</p>}

      {step === 'file' && (
        <>
          <input ref={input} type="file" accept=".csv,.txt,.xlsx" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) open(f); }} />
          <button type="button" disabled={busy} onClick={() => input.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) open(f); }}
            className={cn('w-full flex flex-col items-center gap-2 px-5 py-10 rounded-2xl border-2 border-dashed text-center transition-colors',
              over ? 'border-primary-500 bg-primary-50 dark:bg-primary-900/30' : 'border-surface-300 dark:border-surface-600 bg-surface-50 dark:bg-surface-800/50 hover:border-primary-500')}>
            <Upload aria-hidden="true" className="w-8 h-8 text-primary-600 dark:text-primary-400" />
            <span className="font-semibold">{busy ? 'Reading your file' : 'Choose a file, or drop it here'}</span>
            <span className="text-sm text-surface-500 dark:text-surface-400">CSV or Excel (.xlsx), up to 10 MB. Download it from your bank's website.</span>
          </button>
        </>
      )}

      {step === 'columns' && preview && (
        <form onSubmit={check} className="space-y-4">
          <p className={HINT}>We matched what we could in {file?.name}. Fix anything that's wrong.</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {FIELDS.map(([field, label]) => {
              const required = field === 'date' || field === 'amount';
              return (
                <div key={field}>
                  <label htmlFor={`${id}-${field}`} className="input-label">{label}{!required && ' (optional)'}</label>
                  <select id={`${id}-${field}`} value={mapping[field] || ''} required={required} className="select-field"
                    onChange={(e) => setMapping((m) => ({ ...m, [field]: e.target.value || null, ...(field === 'type' && { forced_type: null }) }))}>
                    <option value="">{required ? 'Choose a column' : 'Not in this file'}</option>
                    {preview.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
              );
            })}
          </div>
          {signs && (
            <div>
              <label htmlFor={`${id}-signs`} className="input-label">Amounts without a minus are</label>
              <select id={`${id}-signs`} value={positive} onChange={(e) => setPositive(e.target.value as typeof positive)} className="select-field">
                <option value="income">Money in, such as pay or a refund</option>
                <option value="expense">Money out, such as a purchase</option>
              </select>
            </div>
          )}
          <div>
            <label htmlFor={`${id}-into`} className="input-label">{mapping.account ? 'Rows without an account go to' : 'Import into'}</label>
            <select id={`${id}-into`} value={accountId} onChange={(e) => setAccountId(e.target.value)} required={!mapping.account} className="select-field">
              {accounts.length === 0 && <option value="">No accounts yet</option>}
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
            </select>
            {accounts.length === 0 && !mapping.account && <p className="mt-1.5 text-sm text-red-600 dark:text-red-400">Add an account first, then import.</p>}
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => back('file')} className="btn-secondary">Back</button>
            <button type="submit" disabled={busy} className="btn-primary">Continue</button>
          </div>
        </form>
      )}

      {step === 'check' && preview && (
        <>
          <p className={HINT}>
            {everyRowShown ? `${rows(shown)} found.` : `The first ${shown} of ${rows(preview.total_rows)}.`}
            {preview.error_rows > 0 && ` ${rows(preview.error_rows)} can't be read and will be left out.`}
            {' '}Importing also changes the account's balance.
          </p>
          <ul aria-label="Rows to import" className="mt-3 max-h-[42vh] overflow-y-auto divide-y divide-surface-200 dark:divide-surface-700 border-y border-surface-200 dark:border-surface-700">
            {preview.rows.map((r) => (
              <li key={r.row_number} className="flex items-center gap-3 py-2.5 pr-2">
                <span className="flex-1 min-w-0">
                  <span className="block font-semibold break-words line-clamp-2">{r.description || r.merchant || 'No description'}</span>
                  {r.errors.length > 0
                    ? <span className="block text-sm text-red-600 dark:text-red-400">Left out: {r.errors.map(problem).join(', ')}</span>
                    : <span className="block text-sm text-surface-500 dark:text-surface-400">{[r.date ? formatDay(r.date) : 'No date, so today is used', r.category, r.account || account?.name].filter(Boolean).join(' · ')}</span>}
                </span>
                {r.amount != null && (
                  <span className={cn('font-semibold tabular-nums whitespace-nowrap', r.type === 'income' && 'text-emerald-600 dark:text-emerald-400')}>
                    {r.type === 'income' ? '+' : '−'}{r.account ? Math.abs(r.amount).toFixed(2) : formatCurrency(Math.abs(r.amount), account?.currency)}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <div className="flex justify-end gap-3 pt-5">
            <button type="button" onClick={() => back('columns')} className="btn-secondary">Back</button>
            <button type="button" onClick={importAll} disabled={busy || ready === 0} className="btn-primary">{busy ? 'Importing' : everyRowShown ? `Import ${rows(ready)}` : 'Import all'}</button>
          </div>
        </>
      )}

      {step === 'done' && result && (
        <div className="text-center">
          <span className="inline-flex items-center justify-center w-14 h-14 rounded-full bg-primary-100 dark:bg-primary-900/50 text-primary-700 dark:text-primary-300"><Check aria-hidden="true" className="w-7 h-7" /></span>
          <p className="mt-3 text-lg font-bold">{rows(result.imported)} imported</p>
          {result.skipped > 0 && <p className={HINT}>{rows(result.skipped)} left out</p>}
          {result.errors.length > 0 && (
            <ul className="mt-4 max-h-40 overflow-y-auto text-left text-sm text-surface-600 dark:text-surface-400 space-y-1">
              {result.errors.map((e, i) => <li key={i}>{e}</li>)}
            </ul>
          )}
          <button type="button" onClick={onClose} className="btn-primary mt-5">Done</button>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-4 flex items-start gap-2.5 p-3.5 rounded-2xl bg-red-50 dark:bg-red-900/30 text-[15px] text-red-700 dark:text-red-300">
          <AlertCircle aria-hidden="true" className="w-5 h-5 flex-shrink-0 mt-0.5" /> {error}
        </p>
      )}
    </Modal>
  );
}
