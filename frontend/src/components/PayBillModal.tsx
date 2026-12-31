import { useEffect, useId, useState } from 'react';
import toast from 'react-hot-toast';
import { billsApi } from '../services/api';
import type { Account, Bill } from '../types';
import { formatCurrency, getErrorMessage, inputAmount, todayISO } from '../utils/format';
import { Modal } from './ui/Modal';

interface PayBillModalProps {
  bill: Pick<Bill, 'id' | 'name' | 'amount'> | null;
  accounts: Account[];
  onClose: () => void;
  onPaid: () => void;
}

/** Marks a bill paid and takes the money out of the account that paid it. */
export function PayBillModal({ bill, accounts, onClose, onPaid }: PayBillModalProps) {
  const id = useId();
  const [accountId, setAccountId] = useState('');
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState('');
  const [saving, setSaving] = useState(false);
  const choices = accounts.filter((a) => a.type !== 'loan');
  const account = choices.find((a) => a.id === accountId);

  useEffect(() => {
    if (!bill) return;
    setAccountId((choices.find((a) => a.type === 'checking') || choices[0])?.id || '');
    setAmount(inputAmount(bill.amount));
    setDate(todayISO());
  }, [bill]);

  const pay = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!bill) return;
    setSaving(true);
    try {
      await billsApi.pay(bill.id, { paid_date: date, ...(account && { account_id: account.id, amount: Number(amount) }) });
      toast.success(account ? `${bill.name} paid from ${account.name}` : `${bill.name} marked as paid`);
      onPaid();
    } catch (err) { toast.error(getErrorMessage(err, 'Could not mark it as paid')); } finally { setSaving(false); }
  };

  return (
    <Modal isOpen={!!bill} onClose={onClose} title={bill ? `Pay ${bill.name}` : ''}>
      {bill && (
        <form onSubmit={pay} className="space-y-4">
          <div>
            <label htmlFor={`${id}-account`} className="input-label">Paid from</label>
            <select id={`${id}-account`} value={accountId} onChange={(e) => setAccountId(e.target.value)} className="select-field">
              {choices.map((a) => <option key={a.id} value={a.id}>{a.name} ({formatCurrency(a.balance, a.currency)})</option>)}
              <option value="">It's already in Transactions</option>
            </select>
            <p className="mt-1.5 text-sm text-surface-500 dark:text-surface-400">
              {account ? `Adds the payment to Transactions and updates ${account.name}.` : 'Only marks the bill as paid. No balance changes.'}
            </p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {account && (
              <div>
                <label htmlFor={`${id}-amount`} className="input-label">Amount in {account.currency}</label>
                <input id={`${id}-amount`} type="number" inputMode="decimal" step="0.01" min="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} className="input-field" required />
              </div>
            )}
            <div>
              <label htmlFor={`${id}-date`} className="input-label">Date paid</label>
              <input id={`${id}-date`} type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} className="input-field" required />
            </div>
          </div>
          <p className="text-sm text-surface-500 dark:text-surface-400">This keeps your records. It doesn't send any money.</p>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving} className="btn-primary">Mark paid</button>
          </div>
        </form>
      )}
    </Modal>
  );
}
