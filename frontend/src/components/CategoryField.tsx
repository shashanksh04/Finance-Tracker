import { Category } from '../types';
import { SplitState } from '../hooks/useSplit';
import { withCurrentCategory } from '../utils/formOptions';
import { SplitEditor } from './SplitEditor';

interface CategoryFieldProps {
  categories: Category[];
  value: string;
  onChange: (categoryId: string) => void;
  split: SplitState;
  total: number;
  currency?: string;
  /** The item being edited, whose category may have been deleted since. */
  current?: { category_id?: string | null; category_name?: string | null; category_icon?: string | null } | null;
}

/** One category, or a split between several. */
export function CategoryField({ categories, value, onChange, split, total, currency, current }: CategoryFieldProps) {
  if (split.rows) {
    const rows = split.rows;
    return <SplitEditor rows={rows} total={total} currency={currency} error={split.error} onChange={split.change} categories={categories}
      onCancel={() => { onChange(rows[0].category_id); split.change(null); }} />;
  }

  const startSplit = () => split.change([
    { ...(current?.category_id === value && { category_name: current?.category_name, category_icon: current?.category_icon }), category_id: value, amount: '' },
    { category_id: '', amount: '' },
  ]);

  return (
    <div>
      <div className="flex items-center justify-between">
        <label className="input-label">Category</label>
        <button type="button" onClick={startSplit} className="text-link -my-2 !text-sm">Split</button>
      </div>
      <select aria-label="Category" value={value} onChange={(e) => onChange(e.target.value)} className="select-field">
        <option value="">No category</option>
        {withCurrentCategory(categories, current).map((c) => <option key={c.id} value={c.id}>{c.icon || ''} {c.name}</option>)}
      </select>
    </div>
  );
}
