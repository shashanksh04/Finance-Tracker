import { useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Link } from 'react-router-dom';
import { Pause, Play, Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { useSplit } from '../hooks/useSplit';
import { recurringApi } from '../services/api';
import type { Account, Category, RecurringTransaction } from '../types';
import { getErrorMessage, inputAmount, todayISO } from '../utils/format';
import { withCurrentAccount } from '../utils/formOptions';
import { RecurringForm, recurringSchema } from '../utils/validation';
import { CategoryField } from './CategoryField';
import { Modal } from './ui/Modal';

const TYPES = [['expense', 'Payment'], ['income', 'Income'], ['transfer', 'Transfer']] as const;
const FREQUENCIES = [['daily', 'Day'], ['weekly', 'Week'], ['biweekly', 'Two weeks'], ['monthly', 'Month'], ['quarterly', 'Three months'], ['yearly', 'Year']] as const;

interface RecurringModalProps {
  /** A saved item, a new one, or null while closed. */
  item: RecurringTransaction | 'new' | 'transfer' | 'income' | null;
  accounts: Account[];
  categories: Category[];
  onClose: () => void;
  onSaved: () => void;
}

/** Add, change, pause or delete something that repeats. */
export function RecurringModal({ item, accounts, categories, onClose, onSaved }: RecurringModalProps) {
  const id = useId();
  const editing = typeof item === 'string' ? null : item;
  const split = useSplit();
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, setValue, watch, formState: { errors } } = useForm<RecurringForm>({ resolver: zodResolver(recurringSchema) });
  const type = watch('type');
  const isTransfer = type === 'transfer';
  const account = accounts.find((a) => a.id === watch('account_id'));
  const card = isTransfer ? accounts.find((a) => a.id === watch('to_account_id') && a.type === 'credit') : undefined;
  const paysDue = isTransfer && watch('pays_amount_due');
  const manyCurrencies = new Set(accounts.map((a) => a.currency)).size > 1;

  useEffect(() => {
    if (!item) return;
    split.load(editing?.splits);
    reset(editing ? {
      account_id: editing.account_id, to_account_id: editing.to_account_id || '', category_id: editing.category_id || '', amount: inputAmount(editing.amount) as unknown as number,
      pays_amount_due: editing.pays_amount_due, type: editing.type, description: editing.description, merchant: editing.merchant || '',
      frequency: editing.frequency, interval_value: editing.interval_value, next_date: editing.next_date, end_date: editing.end_date || '',
    } : {
      account_id: (accounts.find((a) => a.type === 'checking') || accounts[0])?.id || '', to_account_id: '', category_id: '', amount: '' as unknown as number,
      pays_amount_due: false, type: item === 'new' ? 'expense' : item as 'transfer' | 'income', description: '', merchant: '', frequency: 'monthly', interval_value: 1, next_date: todayISO(), end_date: '',
    });
  }, [item]);

  const choosePaysDue = (on: boolean) => {
    setValue('pays_amount_due', on);
    if (!on) return;
    setValue('frequency', 'monthly');
    setValue('interval_value', 1);
    const due = card?.statement?.due_date;
    if (due && due >= todayISO()) setValue('next_date', due);
  };

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, problem)); } finally { setBusy(false); }
  };

  const save = (form: RecurringForm) => {
    const splits = split.resolve(form.amount);
    if (!splits) return;
    const data = {
      ...form, amount: paysDue ? undefined : form.amount, end_date: form.end_date || null, to_account_id: isTransfer ? form.to_account_id : null,
      category_id: splits.length ? null : form.category_id || null, splits,
    };
    run(() => (editing ? recurringApi.update(editing.id, data) : recurringApi.create(data)), editing ? 'Changes saved' : 'Added', 'Could not save it');
  };

  const problem = (name: keyof RecurringForm) =>
    errors[name] && <p id={`${id}-${name}-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors[name]?.message}</p>;
  const field = (name: keyof RecurringForm, onChange?: () => void) => ({
    id: `${id}-${name}`, 'aria-invalid': !!errors[name], 'aria-describedby': errors[name] ? `${id}-${name}-error` : undefined, ...register(name, { onChange }),
  });
  const accountSelect = (name: 'account_id' | 'to_account_id', label: string, currentId?: string | null, currentName?: string | null) => (
    <div>
      <label htmlFor={`${id}-${name}`} className="input-label">{label}</label>
      <select {...field(name, name === 'to_account_id' ? () => setValue('pays_amount_due', false) : undefined)} className="select-field">
        <option value="">Choose an account</option>
        {withCurrentAccount(accounts, currentId, currentName).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
      </select>
      {problem(name)}
    </div>
  );

  return (
    <Modal isOpen={!!item} onClose={onClose} title={editing ? 'Edit repeating' : 'Add repeating'}>
      {!editing && accounts.length === 0 ? (
        <div className="space-y-4">
          <p className="text-[15px] text-surface-600 dark:text-surface-400">Repeating payments go in or out of an account. Add one first, such as your checking account.</p>
          <Link to="/accounts?new=1" className="btn-primary">Add an account</Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
          {editing ? (
            <div className="flex flex-wrap items-center justify-between gap-3 p-3 pl-4 rounded-2xl bg-surface-100 dark:bg-surface-800">
              <span className="text-[15px]">{editing.is_active ? 'Added to Transactions on each date' : "Paused, so nothing is added"}</span>
              <button type="button" disabled={busy} className="btn-secondary"
                onClick={() => run(() => recurringApi.update(editing.id, { is_active: !editing.is_active }), editing.is_active ? 'Paused' : 'Running again', 'Could not change it')}>
                {editing.is_active ? <><Pause aria-hidden="true" className="w-4 h-4" /> Pause</> : <><Play aria-hidden="true" className="w-4 h-4" /> Start again</>}
              </button>
            </div>
          ) : (
            <div role="group" aria-label="Type" className="seg !flex">
              {TYPES.map(([value, label]) => (
                <button key={value} type="button" aria-pressed={type === value} className={`${type === value ? 'seg-item-active' : 'seg-item'} flex-1 justify-center`}
                  onClick={() => { if (value !== type) { setValue('type', value); setValue('category_id', ''); setValue('pays_amount_due', false); split.change(null); } }}>{label}</button>
              ))}
            </div>
          )}
          <div>
            <label htmlFor={`${id}-description`} className="input-label">Name</label>
            <input type="text" {...field('description')} className="input-field" placeholder={isTransfer ? 'To savings' : type === 'income' ? 'Paycheck' : 'Rent'} />
            {problem('description')}
          </div>
          {accountSelect('account_id', isTransfer ? 'From' : 'Account', editing?.account_id, editing?.account_name)}
          {isTransfer && accountSelect('to_account_id', 'To', editing?.to_account_id, editing?.to_account_name)}
          {card && (card.statement_day || paysDue ? (
            <label className="flex items-start gap-3 min-h-[44px] text-[15px] cursor-pointer">
              <input type="checkbox" checked={!!paysDue} onChange={(e) => choosePaysDue(e.target.checked)} className="mt-1 w-5 h-5 accent-primary-600" />
              <span>Pay the statement's amount due
                <span className="block text-sm text-surface-500 dark:text-surface-400">Worked out on the day, less anything already paid. Skipped when nothing is due.</span></span>
            </label>
          ) : <p className="text-sm text-surface-500 dark:text-surface-400">To pay the amount due each month, set this card's statement day in Accounts.</p>)}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor={`${id}-amount`} className="input-label">Amount{manyCurrencies && account ? ` in ${account.currency}` : ''}</label>
              {paysDue ? <p className="input-field text-surface-500 dark:text-surface-400">Whatever is due</p>
                : <input type="number" inputMode="decimal" step="0.01" min="0" placeholder="0.00" {...field('amount')} className="input-field" />}
              {problem('amount')}
            </div>
            <div>
              <label htmlFor={`${id}-next_date`} className="input-label">{editing ? 'Next date' : 'First date'}</label>
              <input type="date" {...field('next_date')} className="input-field" />
              {problem('next_date')}
            </div>
            <div>
              <label htmlFor={`${id}-frequency`} className="input-label">Repeats every</label>
              <div className="flex gap-2">
                <input type="number" min="1" aria-label="How many" {...register('interval_value')} className="input-field !w-20" />
                <select {...field('frequency')} className="select-field">
                  {FREQUENCIES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </div>
              {problem('interval_value')}
            </div>
            <div>
              <label htmlFor={`${id}-end_date`} className="input-label">Ends</label>
              <input type="date" {...field('end_date')} className="input-field" />
            </div>
          </div>
          {!isTransfer && <CategoryField split={split} total={Number(watch('amount'))} currency={account?.currency} categories={categories.filter((c) => c.type === type)} current={editing}
            value={watch('category_id') || ''} onChange={(c) => setValue('category_id', c)} />}
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            {editing && (
              <button type="button" disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"
                onClick={() => { if (confirm(`Delete ${editing.description}? What it already added stays in Transactions.`)) run(() => recurringApi.delete(editing.id), 'Deleted', 'Could not delete it'); }}>
                <Trash2 aria-hidden="true" className="w-4 h-4" /> Delete
              </button>
            )}
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={busy} className="btn-primary">{editing ? 'Save' : 'Add'}</button>
          </div>
        </form>
      )}
    </Modal>
  );
}
