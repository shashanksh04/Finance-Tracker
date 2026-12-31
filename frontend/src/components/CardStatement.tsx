import { ReactNode, useEffect, useId, useState } from 'react';
import { Check, CreditCard } from 'lucide-react';
import toast from 'react-hot-toast';
import { accountsApi } from '../services/api';
import type { Account, UpcomingItem } from '../types';
import { cn, daysUntil, formatCurrency, formatDate, formatDay, formatDayInText, formatWhole, getErrorMessage, inputAmount } from '../utils/format';
import { CategoryIcon } from './CategoryIcon';
import { Modal } from './ui/Modal';

interface CardPanelProps {
  account: Account;
  /** The payment already planned for this card, if any. */
  planned?: UpcomingItem;
  onPay: () => void;
  onEdit: () => void;
  onStatement: () => void;
}

/** A credit card: what it asks for now, what it owes, and how much of its limit is used. */
export function CardPanel({ account, planned, onPay, onEdit, onStatement }: CardPanelProps) {
  const { statement, credit_limit: limit } = account;
  const money = (n: number) => formatCurrency(n, account.currency);
  const owed = Math.max(0, -account.balance);
  const due = statement?.amount_due || 0;
  const days = statement ? daysUntil(statement.due_date) : 0;
  const late = due > 0 && days < 0;
  const newSince = owed - due;

  const facts: [string, string][] = [
    ...(statement ? [
      ['You owe in total', money(owed)] as [string, string],
      ...(newSince >= 0.01 ? [['New since the statement', money(newSince)] as [string, string]] : []),
      ...(due > 0 ? [['Minimum payment', statement.min_due > 0 ? `${money(statement.min_due)}${statement.is_entered ? '' : ' (estimate)'}` : 'Made'] as [string, string]] : []),
      ['Statement closed', formatDay(statement.date)] as [string, string],
    ] : []),
  ];

  return (
    <article aria-label={account.name} className="card p-5 sm:p-6 grid md:grid-cols-2 gap-x-8 gap-y-5">
      <div className="min-w-0">
        <div className="flex items-center gap-3">
          <CategoryIcon icon={CreditCard} color="#E5569A" />
          <div className="min-w-0"><h3 className="font-bold break-words">{account.name}</h3><p className="text-sm text-surface-500 dark:text-surface-400">Credit card</p></div>
        </div>
        <p className={cn('mt-3 text-[15px]', late ? 'font-semibold text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400')}>
          {due > 0 ? `${late ? 'Was due' : 'Due'} ${formatDayInText(statement!.due_date)}` : statement ? (statement.balance > 0 ? 'Statement paid' : 'Nothing due') : owed ? 'You owe' : 'Nothing owed'}
        </p>
        <p className="text-[clamp(1.75rem,8vw,2.4rem)] leading-tight font-extrabold tracking-tighter tabular-nums break-words">{money(statement ? due : owed)}</p>
        {due > 0 && planned && <p className="badge-info !text-sm gap-1.5 mt-1.5 !px-3 !py-1"><Check aria-hidden="true" className="w-4 h-4" /> Planned from {planned.account_name}, {formatDayInText(planned.date)}</p>}
        {!statement && <p className="mt-1 text-sm text-surface-500 dark:text-surface-400">{account.statement_day ? "What's due will show after the next statement closes." : "Set the statement day to see what's due and when."}</p>}
        <div className="flex flex-wrap gap-2 mt-4">
          {owed > 0 && <button type="button" onClick={onPay} className="btn-primary">Pay now</button>}
          {statement && <button type="button" onClick={onStatement} className="btn-secondary">Statement</button>}
          {!account.statement_day && <button type="button" onClick={onEdit} className="btn-secondary">Set statement day</button>}
          <button type="button" onClick={onEdit} aria-label={`Edit ${account.name}`} className="btn-soft">Edit</button>
        </div>
      </div>
      {(facts.length > 0 || !!limit) && (
        <div className="min-w-0 self-center text-[15px]">
          <dl className="divide-y divide-surface-200 dark:divide-surface-700">
            {facts.map(([label, value]) => <Fact key={label} label={label}>{value}</Fact>)}
            {!!limit && <Fact label="Credit used">{formatWhole(owed, account.currency)} of {formatWhole(limit, account.currency)}</Fact>}
          </dl>
          {!!limit && <>
            <div className="progress-bar"><div className="progress-fill" style={{ width: `${Math.min(100, (owed / limit) * 100)}%`, backgroundColor: owed > limit ? '#D1442B' : '#E5569A' }} /></div>
            {owed > limit && <p className="mt-1.5 text-sm font-semibold text-red-600 dark:text-red-400">{money(owed - limit)} over the limit</p>}
          </>}
        </div>
      )}
    </article>
  );
}

const Fact = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex justify-between gap-3 py-2.5"><dt className="text-surface-600 dark:text-surface-400">{label}</dt><dd className="font-bold text-right tabular-nums">{children}</dd></div>
);

/** Replace the calculated figures with the ones on the bank's statement. */
export function StatementModal({ account, onClose, onSaved }: { account: Account | null; onClose: () => void; onSaved: () => void }) {
  const id = useId();
  const [balance, setBalance] = useState('');
  const [minimum, setMinimum] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [saving, setSaving] = useState(false);
  const statement = account?.statement;

  useEffect(() => {
    if (!statement) return;
    setBalance(inputAmount(statement.balance));
    setMinimum(inputAmount(statement.min_payment));
    setDueDate(statement.due_date);
  }, [statement]);

  const save = async (figures: { balance: number; min_payment: number; due_date: string } | null) => {
    if (!account || !statement) return;
    setSaving(true);
    try {
      await accountsApi.updateStatement(account.id, { statement_date: statement.date, ...figures });
      toast.success('Statement saved');
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, 'Could not save the statement')); } finally { setSaving(false); }
  };

  return (
    <Modal isOpen={!!statement} onClose={onClose} title={account ? `${account.name} statement` : ''}>
      {statement && (
        <form onSubmit={(e) => { e.preventDefault(); save({ balance: Number(balance), min_payment: Number(minimum), due_date: dueDate }); }} className="space-y-4">
          <p className="text-sm text-surface-600 dark:text-surface-400">
            Enter the amounts from your bank's statement of {formatDate(statement.date)}, before any payments. The next statement is calculated again.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor={`${id}-balance`} className="input-label">Statement balance</label>
              <input id={`${id}-balance`} type="number" step="0.01" min="0" value={balance} onChange={(e) => setBalance(e.target.value)} className="input-field" required />
            </div>
            <div>
              <label htmlFor={`${id}-minimum`} className="input-label">Minimum payment</label>
              <input id={`${id}-minimum`} type="number" step="0.01" min="0" value={minimum} onChange={(e) => setMinimum(e.target.value)} className="input-field" required />
            </div>
          </div>
          <div>
            <label htmlFor={`${id}-due`} className="input-label">Payment due</label>
            <input id={`${id}-due`} type="date" min={statement.date} value={dueDate} onChange={(e) => setDueDate(e.target.value)} className="input-field" required />
          </div>
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            {statement.is_entered && <button type="button" onClick={() => save(null)} disabled={saving} className="btn-ghost mr-auto">Use calculated</button>}
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving} className="btn-primary disabled:opacity-50">Save</button>
          </div>
        </form>
      )}
    </Modal>
  );
}
