import { useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { accountsApi } from '../services/api';
import type { Account } from '../types';
import { CURRENCIES, getDefaultCurrency, getErrorMessage, inputAmount } from '../utils/format';
import { AccountForm, accountSchema } from '../utils/validation';
import { Modal } from './ui/Modal';

const TYPES = [['checking', 'Checking'], ['savings', 'Savings'], ['cash', 'Cash'], ['credit', 'Credit card'], ['loan', 'Loan'], ['investment', 'Investment'], ['other', 'Other']] as const;
const CARD_DEFAULTS = { credit_limit: null, statement_day: null, due_days: 21, min_payment_percent: 5 };

interface AccountModalProps {
  /** A saved account, "new", or null while closed. */
  account: Account | 'new' | null;
  onClose: () => void;
  onSaved: () => void;
}

/** Add, change or delete an account. */
export function AccountModal({ account, onClose, onSaved }: AccountModalProps) {
  const id = useId();
  const editing = account && account !== 'new' ? account : null;
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, watch, formState: { errors } } = useForm<AccountForm>({ resolver: zodResolver(accountSchema) });
  const type = watch('type');
  const owes = type === 'credit' || type === 'loan';

  useEffect(() => {
    if (!account) return;
    reset(editing ? {
      name: editing.name, type: editing.type, balance: inputAmount(editing.balance) as unknown as number, currency: editing.currency, icon: editing.icon || '', color: editing.color || '',
      credit_limit: editing.credit_limit, statement_day: editing.statement_day, due_days: editing.due_days, min_payment_percent: editing.min_payment_percent,
    } : { name: '', type: 'checking', balance: '' as unknown as number, currency: getDefaultCurrency(), icon: '', color: '', ...CARD_DEFAULTS });
  }, [account]);

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err: any) {
      toast.error(getErrorMessage(err, problem));
      // The balance changed meanwhile, so the form is out of date.
      if (err?.response?.status === 409) { onClose(); onSaved(); }
    } finally { setBusy(false); }
  };

  const save = (form: AccountForm) => {
    if (!editing) { run(() => accountsApi.create(form), 'Account added', 'Could not add the account'); return; }
    const { balance, ...fields } = form;
    // Send the balance only when it was edited, along with the value it
    // replaces, so saving other fields cannot undo a newer transaction.
    const change = balance !== editing.balance ? { balance, expected_balance: editing.balance } : {};
    run(() => accountsApi.update(editing.id, { ...fields, ...change }), 'Changes saved', 'Could not save the account');
  };

  const problem = (name: keyof AccountForm) =>
    errors[name] && <p id={`${id}-${name}-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors[name]?.message}</p>;
  const field = (name: keyof AccountForm, onlyCards = false) => ({
    id: `${id}-${name}`, 'aria-invalid': !!errors[name], 'aria-describedby': errors[name] ? `${id}-${name}-error` : undefined,
    ...register(name, { shouldUnregister: onlyCards }),
  });
  const cardField = (name: 'credit_limit' | 'statement_day' | 'due_days' | 'min_payment_percent', label: string, props: React.InputHTMLAttributes<HTMLInputElement>) => (
    <div>
      <label htmlFor={`${id}-${name}`} className="input-label">{label}</label>
      <input type="number" {...props} {...field(name, true)} className="input-field" />
      {problem(name)}
    </div>
  );

  return (
    <Modal isOpen={!!account} onClose={onClose} title={editing ? 'Edit account' : 'Add account'}>
      <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
        <div>
          <label htmlFor={`${id}-name`} className="input-label">Name</label>
          <input type="text" {...field('name')} className="input-field" placeholder="Everyday checking" />
          {problem('name')}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor={`${id}-type`} className="input-label">Type</label>
            <select {...field('type')} className="select-field">
              {TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor={`${id}-currency`} className="input-label">Currency</label>
            <select {...field('currency')} className="select-field">
              {CURRENCIES.map(({ code, name }) => <option key={code} value={code}>{code}, {name}</option>)}
            </select>
          </div>
        </div>
        <div>
          <label htmlFor={`${id}-balance`} className="input-label">Balance today</label>
          <input type="number" step="0.01" placeholder="0.00" {...field('balance')} className="input-field" />
          {problem('balance')}
          {owes && <p className="mt-1.5 text-sm text-surface-500 dark:text-surface-400">Put a minus in front of what you owe, such as -250.</p>}
        </div>
        {type === 'credit' && (
          <fieldset className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <legend className="mb-3 text-[15px] text-surface-500 dark:text-surface-400">Set the statement day to see what's due and when.</legend>
            {cardField('statement_day', 'Statement day of the month', { min: 1, max: 31, placeholder: 'Such as 5' })}
            {cardField('due_days', 'Days until payment is due', { min: 1, max: 28 })}
            {cardField('credit_limit', 'Credit limit', { min: 0, step: '0.01', placeholder: 'Optional' })}
            {cardField('min_payment_percent', 'Minimum payment (%)', { min: 0, max: 100, step: '0.01' })}
          </fieldset>
        )}
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          {editing && (
            <button type="button" disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"
              onClick={() => { if (confirm(`Delete ${editing.name}? Its transactions go too, except transfers to or from accounts you keep.`)) run(() => accountsApi.delete(editing.id), 'Account deleted', 'Could not delete the account'); }}>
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
