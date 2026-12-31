import { Plus, X } from 'lucide-react';
import { Category } from '../types';
import { withCurrentCategory } from '../utils/formOptions';
import { formatCurrency } from '../utils/format';
import { leftToSplit, SplitRow } from '../utils/splits';

interface SplitEditorProps {
  rows: SplitRow[];
  total: number;
  currency?: string;
  categories: Category[];
  error?: string;
  onChange: (rows: SplitRow[]) => void;
  onCancel: () => void;
}

const LINK = 'text-link -my-2 !text-sm';

/** The categories one transaction is divided between, and how much goes to each. */
export function SplitEditor({ rows, total, currency, categories, error, onChange, onCancel }: SplitEditorProps) {
  const left = leftToSplit(rows, total);
  const update = (index: number, change: Partial<SplitRow>) => onChange(rows.map((r, i) => (i === index ? { ...r, ...change } : r)));

  return (
    <div role="group" aria-label="Split between categories">
      <div className="flex items-center justify-between">
        <span className="input-label">Split between</span>
        <button type="button" onClick={onCancel} className={LINK}>Use one category</button>
      </div>
      <div className="space-y-2">
        {rows.map((row, i) => (
          <div key={i} className="flex items-center gap-2">
            <select aria-label={`Category ${i + 1}`} value={row.category_id} onChange={(e) => update(i, { category_id: e.target.value })} className="select-field flex-1 min-w-0">
              <option value="">No category</option>
              {withCurrentCategory(categories, row).map((c) => <option key={c.id} value={c.id}>{c.icon || ''} {c.name}</option>)}
            </select>
            <input aria-label={`Amount ${i + 1}`} type="number" step="0.01" min="0" value={row.amount} placeholder={left > 0 ? left.toFixed(2) : '0.00'}
              onChange={(e) => update(i, { amount: e.target.value })} className="input-field !w-28 flex-shrink-0" />
            {rows.length > 2 && (
              <button type="button" aria-label={`Remove category ${i + 1}`} onClick={() => onChange(rows.filter((_, j) => j !== i))} className="w-11 h-11 -mx-1.5 inline-flex items-center justify-center flex-shrink-0 rounded-full hover:bg-surface-100 dark:hover:bg-surface-800">
                <X aria-hidden="true" className="w-4 h-4 text-surface-500 dark:text-surface-400" />
              </button>
            )}
          </div>
        ))}
      </div>
      <div className="flex items-center justify-between mt-1">
        {rows.length < 20 ? (
          <button type="button" onClick={() => onChange([...rows, { category_id: '', amount: '' }])} className="text-link !text-sm !gap-1">
            <Plus aria-hidden="true" className="w-4 h-4" /> Add category
          </button>
        ) : <span />}
        <span className={`text-sm ${left < 0 ? 'text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400'}`}>
          {left === 0 ? 'All assigned' : left > 0 ? `${formatCurrency(left, currency)} left` : `${formatCurrency(-left, currency)} too much`}
        </span>
      </div>
      {error && <p className="text-sm text-red-600 dark:text-red-400 mt-1">{error}</p>}
    </div>
  );
}
