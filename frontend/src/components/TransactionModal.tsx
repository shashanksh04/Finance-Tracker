import { useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Link } from 'react-router-dom';
import { Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { useSplit } from '../hooks/useSplit';
import { transactionsApi } from '../services/api';
import type { Account, Category, Transaction } from '../types';
import { getErrorMessage, inputAmount, todayISO } from '../utils/format';
import { withCurrentAccount } from '../utils/formOptions';
import { TransactionForm, transactionSchema } from '../utils/validation';
import { CategoryField } from './CategoryField';
import { Modal } from './ui/Modal';

const TYPES = [['expense', 'Expense'], ['income', 'Income'], ['transfer', 'Transfer']] as const;

/** What the form opens with: a saved transaction, or the type of a new one. */
export type TransactionDraft = Transaction | Transaction['type'];

interface TransactionModalProps {
  /** Null keeps it closed. */
  draft: TransactionDraft | null;
  accounts: Account[];
  categories: Category[];
  /** The account a new transaction starts with; the first one otherwise. */
  accountId?: string;
  onClose: () => void;
  onSaved: () => void;
}

/** Add, change or delete a transaction. */
export function TransactionModal({ draft, accounts, categories, accountId, onClose, onSaved }: TransactionModalProps) {
  const id = useId();
  const editing = draft && typeof draft === 'object' ? draft : null;
  const split = useSplit();
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, setValue, watch, formState: { errors } } = useForm<TransactionForm>({ resolver: zodResolver(transactionSchema) });
  const type = watch('type');
  const isTransfer = type === 'transfer';
  const currency = accounts.find((a) => a.id === watch('account_id'))?.currency || editing?.currency || undefined;
  const manyCurrencies = new Set(accounts.map((a) => a.currency)).size > 1;

  useEffect(() => {
    if (!draft) return;
    split.load(editing?.splits);
    reset(editing ? {
      account_id: editing.account_id, to_account_id: editing.to_account_id || '', category_id: editing.category_id || '',
      amount: inputAmount(editing.amount) as unknown as number, type: editing.type, description: editing.description, merchant: editing.merchant || '', date: editing.date,
    } : {
      account_id: accountId || accounts[0]?.id || '', to_account_id: '', category_id: '',
      amount: '' as unknown as number, type: draft as Transaction['type'], description: '', merchant: '', date: todayISO(),
    });
  }, [draft]);

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, problem)); } finally { setBusy(false); }
  };

  const save = (form: TransactionForm) => {
    const splits = split.resolve(form.amount);
    if (!splits) return;
    const data = { ...form, category_id: splits.length ? '' : form.category_id, splits };
    run(() => (editing ? transactionsApi.update(editing.id, data) : transactionsApi.create(data)),
      editing ? 'Changes saved' : 'Transaction added', 'Could not save the transaction');
  };

  const remove = () => {
    if (!editing || !confirm('Delete this transaction? Its amount is taken back out of the balance.')) return;
    run(() => transactionsApi.delete(editing.id), 'Transaction deleted', 'Could not delete the transaction');
  };

  const problem = (field: keyof TransactionForm) =>
    errors[field] && <p id={`${id}-${field}-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors[field]?.message}</p>;
  const field = (name: keyof TransactionForm) => ({
    id: `${id}-${name}`, 'aria-invalid': !!errors[name], 'aria-describedby': errors[name] ? `${id}-${name}-error` : undefined, ...register(name),
  });
  const accountSelect = (name: 'account_id' | 'to_account_id', label: string, currentId?: string | null, currentName?: string | null) => (
    <div>
      <label htmlFor={`${id}-${name}`} className="input-label">{label}</label>
      <select {...field(name)} className="select-field">
        <option value="">Choose an account</option>
        {withCurrentAccount(accounts, currentId, currentName).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
      </select>
      {problem(name)}
    </div>
  );

  return (
    <Modal isOpen={!!draft} onClose={onClose} title={editing ? 'Edit transaction' : isTransfer ? 'Move money' : 'Add transaction'}>
      {!editing && accounts.length === 0 ? (
        <div className="space-y-4">
          <p className="text-[15px] text-surface-600 dark:text-surface-400">Every transaction belongs to an account. Add one first, such as your checking account.</p>
          <Link to="/accounts?new=1" className="btn-primary">Add an account</Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
          <div role="group" aria-label="Type" className="seg !flex">
            {TYPES.map(([value, label]) => (
              <button key={value} type="button" aria-pressed={type === value} className={`${type === value ? 'seg-item-active' : 'seg-item'} flex-1 justify-center`}
                onClick={() => { if (value !== type) { setValue('type', value); setValue('category_id', ''); split.change(null); } }}>{label}</button>
            ))}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor={`${id}-amount`} className="input-label">Amount{manyCurrencies && currency ? ` in ${currency}` : ''}</label>
              <input type="number" inputMode="decimal" step="0.01" min="0" placeholder="0.00" {...field('amount')} className="input-field" />
              {problem('amount')}
            </div>
            <div>
              <label htmlFor={`${id}-date`} className="input-label">Date</label>
              <input type="date" {...field('date')} className="input-field" />
              {problem('date')}
            </div>
          </div>
          {accountSelect('account_id', isTransfer ? 'From' : 'Account', editing?.account_id, editing?.account_name)}
          {isTransfer
            ? accountSelect('to_account_id', 'To', editing?.to_account_id, editing?.to_account_name)
            : <CategoryField split={split} total={Number(watch('amount'))} currency={currency}
                categories={categories.filter((c) => c.type === type)} current={editing?.type === type ? editing : null}
                value={watch('category_id') || ''} onChange={(c) => setValue('category_id', c)} />}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className={isTransfer ? 'sm:col-span-2' : undefined}>
              <label htmlFor={`${id}-description`} className="input-label">Description</label>
              <input type="text" {...field('description')} className="input-field" placeholder={isTransfer ? 'Savings, card payment' : 'Weekly groceries'} />
              {problem('description')}
            </div>
            {!isTransfer && <div>
              <label htmlFor={`${id}-merchant`} className="input-label">{type === 'income' ? 'Paid by' : 'Store'}</label>
              <input type="text" {...field('merchant')} className="input-field" placeholder="Optional" />
              {problem('merchant')}
            </div>}
          </div>
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            {editing && <button type="button" onClick={remove} disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"><Trash2 aria-hidden="true" className="w-4 h-4" /> Delete</button>}
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={busy} className="btn-primary">{editing ? 'Save' : isTransfer ? 'Move' : 'Add'}</button>
          </div>
        </form>
      )}
    </Modal>
  );
}
