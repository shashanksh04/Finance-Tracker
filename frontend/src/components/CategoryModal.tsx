import { useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { categoriesApi } from '../services/api';
import type { Category } from '../types';
import { cn, getErrorMessage } from '../utils/format';
import { CategoryForm, categorySchema } from '../utils/validation';
import { CategoryIcon } from './CategoryIcon';
import { Modal } from './ui/Modal';

const COLORS = [
  ['#7A5AF5', 'Violet'], ['#17B47E', 'Green'], ['#E8A33D', 'Amber'], ['#2B8CDE', 'Blue'], ['#E5569A', 'Pink'], ['#D1442B', 'Red'], ['#14B8A6', 'Teal'], ['#78847F', 'Gray'],
];
const ICONS = ['🏠', '🛒', '🍽️', '🍔', '☕', '🚗', '🚌', '✈️', '🛍️', '👕', '📄', '💡', '📱', '🎬', '🎮', '🏋️', '🏥', '💊', '📚', '👶', '🐶', '🎁', '🔧', '💰', '💼', '📈'];

interface CategoryModalProps {
  /** A saved category, a new one of that type, or null while closed. */
  category: Category | 'expense' | 'income' | null;
  categories: Category[];
  onClose: () => void;
  onSaved: () => void;
}

/** Add, change or delete a category. */
export function CategoryModal({ category, categories, onClose, onSaved }: CategoryModalProps) {
  const id = useId();
  const editing = typeof category === 'string' ? null : category;
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, watch, setValue, formState: { errors } } = useForm<CategoryForm>({ resolver: zodResolver(categorySchema) });
  const [type, icon, color, name] = watch(['type', 'icon', 'color', 'name']);

  useEffect(() => {
    if (!category) return;
    reset(editing
      ? { name: editing.name, type: editing.type, icon: editing.icon || '', color: editing.color || COLORS[0][0], parent_id: editing.parent_id || '' }
      : { name: '', type: category as 'expense' | 'income', icon: '', color: COLORS[categories.length % COLORS.length][0], parent_id: '' });
  }, [category]);

  const run = async (work: () => Promise<unknown>, done: string, problem: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onClose();
      onSaved();
    } catch (err) { toast.error(getErrorMessage(err, problem)); } finally { setBusy(false); }
  };
  const save = ({ type: kind, ...form }: CategoryForm) => {
    const data = { ...form, icon: form.icon || null, parent_id: form.parent_id || null };
    run(() => (editing ? categoriesApi.update(editing.id, data) : categoriesApi.create({ ...data, type: kind })), editing ? 'Changes saved' : 'Category added', 'Could not save the category');
  };

  const hasParts = !!editing && categories.some((c) => c.parent_id === editing.id);
  // One level only: a category that has parts can't become a part itself.
  const parents = hasParts ? [] : categories.filter((c) => c.type === type && c.id !== editing?.id && (!c.parent_id || c.id === editing?.parent_id));
  const colors = editing?.color && !COLORS.some(([c]) => c.toLowerCase() === editing.color!.toLowerCase()) ? [[editing.color, 'Current color'], ...COLORS] : COLORS;
  const icons = editing?.icon && !ICONS.includes(editing.icon) ? [editing.icon, ...ICONS] : ICONS;
  const ring = 'ring-2 ring-offset-2 ring-surface-900 dark:ring-surface-100 ring-offset-white dark:ring-offset-surface-900';

  return (
    <Modal isOpen={!!category} onClose={onClose} title={editing ? `Edit ${editing.name}` : 'Add category'}>
      <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
        <div>
          <label htmlFor={`${id}-name`} className="input-label">Name</label>
          <div className="flex items-center gap-3">
            <CategoryIcon icon={icon || (name || '?').charAt(0).toUpperCase()} color={color} />
            <input type="text" id={`${id}-name`} aria-invalid={!!errors.name} aria-describedby={errors.name ? `${id}-name-error` : undefined} {...register('name')} className="input-field" />
          </div>
          {errors.name && <p id={`${id}-name-error`} className="text-sm text-red-600 dark:text-red-400 mt-1">{errors.name.message}</p>}
        </div>
        {!editing && (
          <div role="group" aria-label="Type" className="seg !flex">
            {([['expense', 'Spending'], ['income', 'Income']] as const).map(([value, label]) => (
              <button key={value} type="button" aria-pressed={type === value} onClick={() => { setValue('type', value); setValue('parent_id', ''); }} className={`${type === value ? 'seg-item-active' : 'seg-item'} flex-1 justify-center`}>{label}</button>
            ))}
          </div>
        )}
        <fieldset>
          <legend className="input-label">Color</legend>
          <div className="flex flex-wrap gap-1">
            {colors.map(([value, label]) => (
              <button key={value} type="button" aria-label={label} aria-pressed={color === value} onClick={() => setValue('color', value)} className="w-11 h-11 flex items-center justify-center rounded-full">
                <span className={cn('w-8 h-8 rounded-full', color === value && ring)} style={{ backgroundColor: value }} />
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="input-label">Icon</legend>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(44px,1fr))] gap-1">
            {['', ...icons].map((value) => (
              <button key={value} type="button" aria-label={value ? undefined : 'First letter'} aria-pressed={icon === value} onClick={() => setValue('icon', value)}
                className={cn('h-11 rounded-2xl text-xl hover:bg-surface-100 dark:hover:bg-surface-800', icon === value && 'bg-surface-200 dark:bg-surface-700')}>
                {value || <span className="text-base font-bold">{(name || 'A').charAt(0).toUpperCase()}</span>}
              </button>
            ))}
          </div>
        </fieldset>
        {parents.length > 0 && (
          <div>
            <label htmlFor={`${id}-parent`} className="input-label">Part of (optional)</label>
            <select id={`${id}-parent`} {...register('parent_id')} className="select-field">
              <option value="">Nothing, it stands alone</option>
              {parents.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
        )}
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          {editing && (
            <button type="button" disabled={busy} className="btn-ghost !text-red-600 dark:!text-red-400 mr-auto"
              onClick={() => { if (confirm(`Delete ${editing.name}? Transactions already in it keep it.`)) run(() => categoriesApi.delete(editing.id), 'Category deleted', 'Could not delete the category'); }}>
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
