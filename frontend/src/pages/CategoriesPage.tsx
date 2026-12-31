import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Pencil, Plus } from 'lucide-react';
import toast from 'react-hot-toast';
import { CategoryIcon } from '../components/CategoryIcon';
import { CategoryModal } from '../components/CategoryModal';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { useWebSocket } from '../hooks/useWebSocket';
import { analysisApi, budgetsApi, categoriesApi, toList } from '../services/api';
import type { Budget, Category, CategoryMonthTotals, MonthSummary } from '../types';
import { cn, formatDate, formatWhole, getErrorMessage, todayISO } from '../utils/format';

type Type = Category['type'];

/** Every category with what it came to this month. */
export function CategoriesPage() {
  const [categories, setCategories] = useState<Category[] | null>(null);
  const [month, setMonth] = useState<CategoryMonthTotals | null>(null);
  const [budgets, setBudgets] = useState<Budget[]>([]);
  const [summary, setSummary] = useState<MonthSummary | null>(null);
  const [failed, setFailed] = useState(false);
  const [type, setType] = useState<Type>('expense');
  const [editing, setEditing] = useState<Category | Type | null>(null);

  const load = useCallback(async () => {
    // Notes beside the categories; the list works without them.
    budgetsApi.getAll(true).then(({ data }) => setBudgets(toList(data))).catch(() => {});
    analysisApi.getMonthSummary().then(({ data }) => setSummary(data)).catch(() => {});
    try {
      const [list, totals] = await Promise.all([categoriesApi.getAll(), categoriesApi.getMonthTotals()]);
      setCategories(toList(list.data));
      setMonth(totals.data);
      setFailed(false);
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useWebSocket({ dashboard_updated: load });

  const loadDefaults = async () => {
    try { await categoriesApi.seed(); load(); } catch (err) { toast.error(getErrorMessage(err, 'Could not add the usual categories')); }
  };

  const all = categories || [];
  const shown = all.filter((c) => c.type === type);
  const spent = (c: Category) => month?.totals[c.id]?.amount || 0;
  const partsOf = (c: Category) => shown.filter((p) => p.parent_id === c.id);
  const byAmount = (a: Category, b: Category) => spent(b) - spent(a);
  const isPart = (c: Category) => !!c.parent_id && shown.some((p) => p.id === c.parent_id);
  const rows = shown.filter((c) => !isPart(c)).sort(byAmount).flatMap((c) => [c, ...partsOf(c).sort(byAmount)]);
  const note = (c: Category) => {
    const budget = budgets.find((b) => b.category_id === c.id && b.period === 'monthly');
    const count = month?.totals[c.id]?.count || 0;
    return [
      isPart(c) && `Part of ${shown.find((p) => p.id === c.parent_id)!.name}`,
      budget && `Budget ${formatWhole(budget.available, budget.currency)}`,
      count ? `${count} this month` : 'Not used this month',
    ].filter(Boolean).join(' · ');
  };

  return (
    <section className="page-container">
      <PageHeader title="Categories" subtitle="Sort your spending and income"
        action={<button type="button" onClick={() => setEditing(type)} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> <span>Add<span className="max-sm:sr-only"> category</span></span></button>} />
      {!categories ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : !all.length ? (
        <div className="card px-6 py-14 text-center">
          <h2 className="card-title">No categories yet</h2>
          <p className="mt-1 mb-5 text-[15px] text-surface-500 dark:text-surface-400">Start with the usual ones, like groceries and transport. You can change them later.</p>
          <button type="button" onClick={loadDefaults} className="btn-primary">Add the usual ones</button>
        </div>
      ) : (
        <div className="card p-5 sm:p-6 max-w-3xl">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
            <div role="group" aria-label="Type" className="seg">
              {([['expense', 'Spending'], ['income', 'Income']] as const).map(([value, label]) => <button key={value} type="button" aria-pressed={type === value} onClick={() => setType(value)} className={type === value ? 'seg-item-active' : 'seg-item'}>{label}</button>)}
            </div>
            <span className="text-sm text-surface-500 dark:text-surface-400">{formatDate(todayISO(), 'MMMM')} so far</span>
          </div>
          {!rows.length && <p className="py-4 text-[15px] text-surface-500 dark:text-surface-400">No {type === 'income' ? 'income' : 'spending'} categories yet.</p>}
          <ul className="divide-y divide-surface-200 dark:divide-surface-700">
            {rows.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => setEditing(c)} className={cn('group w-full flex items-center gap-3 py-2.5 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800', isPart(c) && 'pl-8')}>
                  <CategoryIcon icon={c.icon || c.name.charAt(0).toUpperCase()} color={c.color} className={isPart(c) ? '!w-9 !h-9 !text-base' : ''} />
                  <span className="flex-1 min-w-0"><b className="block break-words">{c.name}</b><span className="block text-sm text-surface-500 dark:text-surface-400">{note(c)}</span></span>
                  <b className="tabular-nums">{formatWhole(spent(c), month?.currency)}</b>
                  <Pencil aria-hidden="true" className="w-4 h-4 mx-2 flex-shrink-0 text-surface-500 dark:text-surface-400" />
                  <span className="sr-only">Edit</span>
                </button>
              </li>
            ))}
          </ul>
          {!!summary?.to_review && (
            <p className="mt-3 pt-3 border-t border-surface-200 dark:border-surface-700 text-sm text-surface-500 dark:text-surface-400">
              {summary.to_review === 1 ? '1 transaction still needs' : `${summary.to_review} transactions still need`} a category. <Link to="/transactions?view=review" className="font-semibold underline text-primary-700 dark:text-primary-300">Review {summary.to_review === 1 ? 'it' : 'them'}</Link>
            </p>
          )}
        </div>
      )}
      <CategoryModal category={editing} categories={all} onClose={() => setEditing(null)} onSaved={load} />
    </section>
  );
}
