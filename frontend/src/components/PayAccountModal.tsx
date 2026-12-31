import { useEffect, useState } from 'react';
import { accountsApi, transactionsApi, toList } from '../services/api';
import { Account } from '../types';
import { Modal } from './ui/Modal';
import { cn, formatCurrency, getErrorMessage, inputAmount, todayISO } from '../utils/format';
import toast from 'react-hot-toast';

interface PayAccountModalProps {
  account: Account | null;
  onClose: () => void;
  onPaid: () => void;
}

/** Pay a credit card or loan: a transfer into it from another account. */
export function PayAccountModal({ account, onClose, onPaid }: PayAccountModalProps) {
  const [sources, setSources] = useState<Account[] | null>(null);
  const [fromId, setFromId] = useState('');
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!account) return;
    let cancelled = false;
    setSources(null);
    setFromId('');
    setAmount(account.statement?.amount_due ? inputAmount(account.statement.amount_due) : account.balance < 0 ? inputAmount(-account.balance) : '');
    setDate(todayISO());
    accountsApi.getAll().then(({ data }) => {
      if (cancelled) return;
      const usable = (toList(data) as Account[]).filter(
        (a) => !['credit', 'loan'].includes(a.type) && a.currency === account.currency,
      );
      setSources(usable);
      setFromId((usable.find((a) => a.type === 'checking') || usable[0])?.id || '');
    }).catch((err) => { if (!cancelled) { setSources([]); toast.error(getErrorMessage(err, 'Failed to load accounts')); } });
    return () => { cancelled = true; };
  }, [account]);

  const pay = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!account) return;
    setSaving(true);
    try {
      await transactionsApi.create({
        type: 'transfer', account_id: fromId, to_account_id: account.id,
        amount: Number(amount), date, description: `${account.name} payment`,
      });
      toast.success('Payment recorded');
      onPaid();
    } catch (err: any) { toast.error(getErrorMessage(err, 'Failed to record payment')); } finally { setSaving(false); }
  };

  const choices = account?.statement?.amount_due ? [
    { label: 'Amount due', value: account.statement.amount_due },
    { label: 'Minimum', value: account.statement.min_due },
    { label: 'Full balance', value: -account.balance },
  ].filter((c) => c.value > 0) : [];

  return (
    <Modal isOpen={!!account} onClose={onClose} title={account ? `Pay ${account.name}` : ''}>
      {account && (
        <form onSubmit={pay} className="space-y-4">
          <p className="text-sm text-surface-600 dark:text-surface-400">
            {account.balance < 0
              ? `You owe ${formatCurrency(-account.balance, account.currency)}.`
              : 'This account shows nothing owed. If its balance is what you owe, edit it to a negative number first.'}
          </p>
          <div>
            <label htmlFor="pay-from" className="input-label">Pay from</label>
            <select id="pay-from" value={fromId} onChange={(e) => setFromId(e.target.value)} className="select-field" required>
              {(sources || []).map((a) => <option key={a.id} value={a.id}>{a.name} ({formatCurrency(a.balance, a.currency)})</option>)}
            </select>
            {sources?.length === 0 && <p className="text-sm text-red-600 dark:text-red-400 mt-1">No {account.currency} account to pay from. If an account shows the wrong currency, edit it first.</p>}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="pay-amount" className="input-label">Amount</label>
              <input id="pay-amount" type="number" step="0.01" min="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} className="input-field" required />
            </div>
            <div>
              <label htmlFor="pay-date" className="input-label">Date</label>
              <input id="pay-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className="input-field" required />
            </div>
          </div>
          {choices.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {choices.map((c) => (
                <button key={c.label} type="button" aria-pressed={Number(amount) === c.value} onClick={() => setAmount(inputAmount(c.value))}
                  className={cn('min-h-[44px] px-4 rounded-full text-sm font-semibold border', Number(amount) === c.value
                    ? 'border-primary-500 bg-primary-50 dark:bg-primary-900/30 text-primary-700 dark:text-primary-300' : 'border-surface-200 dark:border-surface-700 text-surface-600 dark:text-surface-400')}>
                  {c.label} {formatCurrency(c.value, account.currency)}
                </button>
              ))}
            </div>
          )}
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving || !fromId} className="btn-primary disabled:opacity-50">Record payment</button>
          </div>
        </form>
      )}
    </Modal>
  );
}
