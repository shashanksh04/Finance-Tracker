import { ReactNode, useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { goalsApi } from '../services/api';
import type { Goal } from '../types';
import { getErrorMessage, inputAmount, todayISO } from '../utils/format';
import { GoalForm, goalSchema } from '../utils/validation';
import { Modal } from './ui/Modal';

interface GoalModalProps {
  /** A saved goal, "new", or null while closed. */
  goal: Goal | 'new' | null;
  /** Shown above a new goal's form. */
  switcher: ReactNode;
  onClose: () => void;
  onSaved: () => void;
}

/** Add, change or delete a savings goal. */
export function GoalModal({ goal, switcher, onClose, onSaved }: GoalModalProps) {
  const id = useId();
  const editing = goal && goal !== 'new' ? goal : null;
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, formState: { errors } } = useForm<GoalForm>({ resolver: zodResolver(goalSchema) });

  useEffect(() => {
    if (!goal) return;
    const blank = '' as unknown as number;
    reset(editing ? {
      name: editing.name, target_amount: inputAmount(editing.target_amount) as unknown as number, current_amount: inputAmount(editing.current_amount) as unknown as number, deadline: editing.deadline || '', icon: editing.icon || '',
      color: editing.color || '', monthly_contribution: editing.monthly_contribution || blank, notes: editing.notes || '',
    } : { name: '', target_amount: blank, current_amount: blank, deadline: '', icon: '', color: '', monthly_contribution: blank, notes: '' });
  }, [goal]);

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, problem)); } finally { setBusy(false); }
  };
  const save = (form: GoalForm) => {
    const data = { ...form, current_amount: form.current_amount || 0, deadline: form.deadline || null, monthly_contribution: form.monthly_contribution || null };
    run(() => (editing ? goalsApi.update(editing.id, data) : goalsApi.create(data)), editing ? 'Changes saved' : 'Goal added', 'Could not save the goal');
  };

  const problem = (name: keyof GoalForm) =>
    errors[name] && <p id={`${id}-${name}-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors[name]?.message}</p>;
  const field = (name: keyof GoalForm) => ({
    id: `${id}-${name}`, 'aria-invalid': !!errors[name], 'aria-describedby': errors[name] ? `${id}-${name}-error` : undefined, ...register(name),
  });
  const amount = (name: 'target_amount' | 'current_amount' | 'monthly_contribution', label: string) => (
    <div>
      <label htmlFor={`${id}-${name}`} className="input-label">{label}</label>
      <input type="number" inputMode="decimal" step="0.01" min="0" placeholder="0.00" {...field(name)} className="input-field" />
      {problem(name)}
    </div>
  );

  return (
    <Modal isOpen={!!goal} onClose={onClose} title={editing ? 'Edit goal' : 'Add to your plan'}>
      <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
        {!editing && switcher}
        <div>
          <label htmlFor={`${id}-name`} className="input-label">Saving for</label>
          <input type="text" {...field('name')} className="input-field" placeholder="Emergency fund" />
          {problem('name')}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {amount('target_amount', 'Amount needed')}
          {amount('current_amount', 'Saved so far')}
          <div>
            <label htmlFor={`${id}-deadline`} className="input-label">Finish by (optional)</label>
            <input type="date" min={editing ? undefined : todayISO()} {...field('deadline')} className="input-field" />
          </div>
          {amount('monthly_contribution', 'You save each month')}
        </div>
        <p className="text-sm text-surface-500 dark:text-surface-400">Goals aren't tied to an account. Change "Saved so far" as you put money aside.</p>
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          {editing && (
            <button type="button" disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"
              onClick={() => { if (confirm(`Delete ${editing.name}? No money moves.`)) run(() => goalsApi.delete(editing.id), 'Goal deleted', 'Could not delete the goal'); }}>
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
