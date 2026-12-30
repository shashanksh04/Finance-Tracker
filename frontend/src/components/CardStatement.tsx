import { useEffect, useState } from 'react';
import { accountsApi } from '../services/api';
import { Account } from '../types';
import { Modal } from './ui/Modal';
import { cn, daysUntil, formatCurrency, formatDate, getErrorMessage } from '../utils/format';
import toast from 'react-hot-toast';

const LINK = 'text-xs text-primary-600 dark:text-primary-400 hover:text-primary-700 dark:hover:text-primary-300 font-medium';

function dueLabel(dueDate: string): string {
  const days = daysUntil(dueDate);
  if (days < 0) return `Was due ${formatDate(dueDate)}`;
  if (days === 0) return 'Due today';
  if (days === 1) return 'Due tomorrow';
  return `Due ${formatDate(dueDate)}`;
}

/** What a credit card asks for now, and how much of its limit is left. */
export function CardStatement({ account, onEditCard, onEditStatement }: { account: Account; onEditCard: () => void; onEditStatement: () => void }) {
  const { statement, credit_limit: limit } = account;
  const money = (n: number) => formatCurrency(n, account.currency);
  const used = Math.max(0, -account.balance);
  const urgent = !!statement && daysUntil(statement.due_date) <= 3;

  return (
    <div className="space-y-3 mb-4 text-sm">
      {!!limit && (
        <div>
          <div className="h-1.5 rounded-full bg-surface-100 dark:bg-surface-700 overflow-hidden">
            <div className={cn('h-full rounded-full', used > limit ? 'bg-red-500' : 'bg-primary-500')} style={{ width: `${Math.min(100, (used / limit) * 100)}%` }} />
          </div>
          <p className="text-xs text-surface-500 dark:text-surface-400 mt-1">
            {used > limit ? `${money(used - limit)} over the ${money(limit)} limit` : `${money(limit + account.balance)} left of ${money(limit)} limit`}
          </p>
        </div>
      )}
      {!account.statement_day && <button onClick={onEditCard} className={LINK}>Set the statement day to see what's due</button>}
      {!!account.statement_day && !statement && <p className="text-xs text-surface-500 dark:text-surface-400">The amount due will show after the next statement closes.</p>}
      {statement && (
        <div className="rounded-xl bg-surface-50 dark:bg-surface-800 p-3">
          {statement.amount_due > 0 ? (
            <>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span className={cn('font-medium', urgent ? 'text-red-600 dark:text-red-400' : 'text-surface-700 dark:text-surface-300')}>{dueLabel(statement.due_date)}</span>
                <span className="font-semibold text-surface-900 dark:text-surface-100">{money(statement.amount_due)}</span>
              </div>
              <p className="text-xs text-surface-500 dark:text-surface-400 mt-1">
                {statement.min_due > 0 ? `Minimum payment ${money(statement.min_due)}${statement.is_entered ? '' : ' (estimate)'}` : 'Minimum payment made'}
              </p>
            </>
          ) : (
            <p className="font-medium text-emerald-600 dark:text-emerald-400">{statement.balance > 0 ? 'Statement paid' : 'Nothing due'}</p>
          )}
          <div className="flex items-center justify-between mt-2">
            <span className="text-xs text-surface-400 dark:text-surface-500">Statement of {formatDate(statement.date)}</span>
            <button onClick={onEditStatement} className={LINK}>Edit statement</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Replace the calculated figures with the ones on the bank's statement. */
export function StatementModal({ account, onClose, onSaved }: { account: Account | null; onClose: () => void; onSaved: () => void }) {
  const [balance, setBalance] = useState('');
  const [minimum, setMinimum] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [saving, setSaving] = useState(false);
  const statement = account?.statement;

  useEffect(() => {
    if (!statement) return;
    setBalance(String(statement.balance));
    setMinimum(String(statement.min_payment));
    setDueDate(statement.due_date);
  }, [statement]);

  const save = async (figures: { balance: number; min_payment: number; due_date: string } | null) => {
    if (!account || !statement) return;
    setSaving(true);
    try {
      await accountsApi.updateStatement(account.id, { statement_date: statement.date, ...figures });
      toast.success('Statement updated');
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, 'Failed to update statement')); } finally { setSaving(false); }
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
              <label htmlFor="statement-balance" className="input-label">Statement balance</label>
              <input id="statement-balance" type="number" step="0.01" min="0" value={balance} onChange={(e) => setBalance(e.target.value)} className="input-field" required />
            </div>
            <div>
              <label htmlFor="statement-minimum" className="input-label">Minimum payment</label>
              <input id="statement-minimum" type="number" step="0.01" min="0" value={minimum} onChange={(e) => setMinimum(e.target.value)} className="input-field" required />
            </div>
          </div>
          <div>
            <label htmlFor="statement-due" className="input-label">Payment due</label>
            <input id="statement-due" type="date" min={statement.date} value={dueDate} onChange={(e) => setDueDate(e.target.value)} className="input-field" required />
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
