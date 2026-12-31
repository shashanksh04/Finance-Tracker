import { ReactNode, useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { budgetsApi } from '../services/api';
import type { Budget, Category } from '../types';
import { getErrorMessage, inputAmount, todayISO } from '../utils/format';
import { withCurrentCategory } from '../utils/formOptions';
import { BudgetForm, budgetSchema } from '../utils/validation';
import { Modal } from './ui/Modal';

const PERIODS = [['weekly', 'Week'], ['monthly', 'Month'], ['quarterly', 'Quarter'], ['yearly', 'Year']] as const;

interface BudgetModalProps {
  /** A saved budget, "new", or null while closed. */
  budget: Budget | 'new' | null;
  categories: Category[];
  /** Shown above a new budget's form. */
  switcher: ReactNode;
  onClose: () => void;
  onSaved: () => void;
}

/** Add, change or delete a budget. */
export function BudgetModal({ budget, categories, switcher, onClose, onSaved }: BudgetModalProps) {
  const id = useId();
  const editing = budget && budget !== 'new' ? budget : null;
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, watch, formState: { errors } } = useForm<BudgetForm>({ resolver: zodResolver(budgetSchema) });

  useEffect(() => {
    if (!budget) return;
    reset(editing ? {
      category_id: editing.category_id || '', amount: inputAmount(editing.amount) as unknown as number, period: editing.period, start_date: editing.start_date, end_date: editing.end_date || '', rollover: editing.rollover,
    } : { category_id: '', amount: '' as unknown as number, period: 'monthly', start_date: todayISO(), end_date: '', rollover: false });
  }, [budget]);

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, problem)); } finally { setBusy(false); }
  };
  const save = (form: BudgetForm) => {
    const data = { ...form, end_date: form.end_date || null, category_id: form.category_id || null };
    run(() => (editing ? budgetsApi.update(editing.id, data) : budgetsApi.create(data)), editing ? 'Changes saved' : 'Budget added', 'Could not save the budget');
  };

  const problem = (name: keyof BudgetForm) =>
    errors[name] && <p id={`${id}-${name}-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors[name]?.message}</p>;
  const field = (name: keyof BudgetForm) => ({
    id: `${id}-${name}`, 'aria-invalid': !!errors[name], 'aria-describedby': errors[name] ? `${id}-${name}-error` : undefined, ...register(name),
  });

  return (
    <Modal isOpen={!!budget} onClose={onClose} title={editing ? 'Edit budget' : 'Add to your plan'}>
      <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
        {!editing && switcher}
        <div>
          <label htmlFor={`${id}-category_id`} className="input-label">Limit spending on</label>
          <select {...field('category_id')} className="select-field">
            <option value="">All spending</option>
            {withCurrentCategory(categories, editing).map((c) => <option key={c.id} value={c.id}>{c.icon || ''} {c.name}</option>)}
          </select>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor={`${id}-amount`} className="input-label">Amount</label>
            <input type="number" inputMode="decimal" step="0.01" min="0" placeholder="0.00" {...field('amount')} className="input-field" />
            {problem('amount')}
          </div>
          <div>
            <label htmlFor={`${id}-period`} className="input-label">Every</label>
            <select {...field('period')} className="select-field">{PERIODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
          </div>
          <div>
            <label htmlFor={`${id}-start_date`} className="input-label">Starts</label>
            <input type="date" {...field('start_date')} className="input-field" />
            {problem('start_date')}
          </div>
          <div>
            <label htmlFor={`${id}-end_date`} className="input-label">Ends (optional)</label>
            <input type="date" {...field('end_date')} className="input-field" />
          </div>
        </div>
        <label className="flex items-start gap-3 min-h-[44px] text-[15px] cursor-pointer">
          <input type="checkbox" {...register('rollover')} className="mt-1 w-5 h-5 accent-primary-600" />
          <span>Carry over what's left
            <span className="block text-sm text-surface-500 dark:text-surface-400">Unspent money is added to the next period. Overspending isn't.</span></span>
        </label>
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          {editing && (
            <button type="button" disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"
              onClick={() => { if (confirm(`Delete the ${editing.category_name || 'All spending'} budget?`)) run(() => budgetsApi.delete(editing.id), 'Budget deleted', 'Could not delete the budget'); }}>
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
