import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { addMonths } from 'date-fns';
import { Check, Flag, PieChart, Plus } from 'lucide-react';
import { BudgetModal } from '../components/BudgetModal';
import { CategoryIcon } from '../components/CategoryIcon';
import { GoalModal } from '../components/GoalModal';
import { HomeCard, PALETTE } from '../components/home/SpendingCards';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { usePlanDialogs } from '../hooks/usePlanDialogs';
import { useWebSocket } from '../hooks/useWebSocket';
import { accountsApi, budgetsApi, categoriesApi, goalsApi, recurringApi, toList } from '../services/api';
import type { Account, Budget, Category, Goal, RecurringTransaction } from '../types';
import { cn, daysUntil, formatCurrency, formatDate, formatWhole, mainCurrency } from '../utils/format';
import { perMonth } from '../utils/schedule';

const OVER = '#D1442B';
const PERIOD_NAMES: Record<Budget['period'], string> = { weekly: 'this week', monthly: 'this month', quarterly: 'this quarter', yearly: 'this year' };
const sum = (amounts: number[]) => Math.round(amounts.reduce((total, n) => total + n, 0) * 100) / 100;
/** Cents matter for small amounts only when there are some. */
const money = (n: number, currency?: string) => (Number.isInteger(n) || Math.abs(n) >= 1000 ? formatWhole(n, currency) : formatCurrency(n, currency));
const budgetName = (b: Budget) => b.category_name || 'All spending';
const budgetColor = (b: Budget, i: number) => b.category_color || PALETTE[(i + 1) % PALETTE.length];
const isRunning = (b: Budget) => b.is_active && daysUntil(b.start_date) <= 0 && (!b.end_date || daysUntil(b.end_date) >= 0);
const isReached = (g: Goal) => g.status === 'completed' || g.current_amount >= g.target_amount;

/** One figure for the budgets that share a period. An "All spending" budget already includes the others. */
function LeftToSpend({ budgets }: { budgets: Budget[] }) {
  const period = budgets.some((b) => b.period === 'monthly') ? 'monthly' : budgets[0].period;
  const same = budgets.filter((b) => b.period === period);
  const whole = same.filter((b) => !b.category_id).sort((a, b) => a.available - b.available)[0];
  // Two budgets on one category cover the same spending, so only the tighter one counts.
  const parts = same.filter((b) => b.category_id && !same.some((o) => o.category_id === b.category_id && (o.available < b.available || (o.available === b.available && o.id < b.id))));
  const counted = whole ? [whole] : parts;
  const { currency } = same[0];
  const available = sum(counted.map((b) => b.available));
  const spent = sum(counted.map((b) => b.spent));
  const left = sum([available, -spent]);
  const scale = Math.max(available, spent, 1);
  const rest = whole ? sum([whole.spent, ...parts.map((b) => -b.spent)]) : 0;
  const over = same.filter((b) => b.remaining < 0);
  const days = daysUntil(same[0].period_end);
  const skipped = budgets.length - same.length;
  return (
    <HomeCard title="Left to spend" note={period === 'monthly' ? formatDate(same[0].period_start, 'MMMM') : PERIOD_NAMES[period]}>
      <div className="flex flex-wrap items-baseline gap-x-3">
        <p className={cn('text-[clamp(2.2rem,9vw,2.9rem)] leading-tight font-extrabold tracking-tighter tabular-nums', left < 0 && 'text-red-600 dark:text-red-400')}>{formatWhole(Math.abs(left), currency)}{left < 0 && ' over'}</p>
        <p className="text-[15px] text-surface-500 dark:text-surface-400">{formatWhole(spent, currency)} spent of {formatWhole(available, currency)} budgeted</p>
      </div>
      <div aria-hidden="true" className="mt-3 flex gap-0.5 h-3.5 rounded-full overflow-hidden bg-surface-200 dark:bg-surface-700">
        {parts.filter((b) => b.spent > 0).map((b) => <span key={b.id} title={`${budgetName(b)} ${formatWhole(b.spent, currency)}`} style={{ width: `${(b.spent / scale) * 100}%`, backgroundColor: budgetColor(b, budgets.indexOf(b)) }} />)}
        {rest > 0 && <span title={`Everything else ${formatWhole(rest, currency)}`} style={{ width: `${(rest / scale) * 100}%`, backgroundColor: '#8FA09A' }} />}
      </div>
      <p className="mt-3 text-[15px] text-surface-500 dark:text-surface-400">
        <b className="text-surface-900 dark:text-surface-100">{days <= 0 ? 'Last day.' : `${days} ${days === 1 ? 'day' : 'days'} left after today.`}</b>{' '}
        {over.length === 0 ? 'Every budget is still under its limit.' : over.length === 1 ? `${budgetName(over[0])} is ${formatWhole(-over[0].remaining, currency)} over its limit.` : `${over.length} budgets are over their limit.`}
        {skipped > 0 && ` ${skipped === 1 ? 'One budget runs' : `${skipped} budgets run`} over a different period and ${skipped === 1 ? "isn't" : "aren't"} counted here.`}
      </p>
    </HomeCard>
  );
}

function BudgetRow({ budget: b, color, onOpen }: { budget: Budget; color: string; onOpen: () => void }) {
  const running = isRunning(b);
  const over = running && b.remaining < 0;
  const status = running ? `${Math.floor(b.percentage)}% used` : !b.is_active ? 'Off' : daysUntil(b.start_date) > 0 ? `Starts ${formatDate(b.start_date, 'MMM d')}` : `Ended ${formatDate(b.end_date!, 'MMM d')}`;
  return (
    <li>
      <button type="button" onClick={onOpen} className={cn('w-full flex items-center gap-3.5 py-3.5 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800', !running && 'opacity-60')}>
        <CategoryIcon icon={b.category_icon || PieChart} color={color} />
        <span className="flex-1 min-w-0">
          <span className="flex justify-between gap-3">
            <b className="font-bold break-words min-w-0">{budgetName(b)}</b>
            <b className={cn('tabular-nums whitespace-nowrap', over && 'text-red-600 dark:text-red-400')}>{money(Math.abs(b.remaining), b.currency)} {b.remaining < 0 ? 'over' : 'left'}</b>
          </span>
          <span aria-hidden="true" className="progress-bar !block my-1.5"><span className="progress-fill block" style={{ width: `${Math.min(b.percentage, 100)}%`, backgroundColor: over ? OVER : color }} /></span>
          <span className="flex flex-wrap justify-between gap-x-3 text-sm text-surface-500 dark:text-surface-400">
            <span>{money(b.spent, b.currency)} of {money(b.available, b.currency)}{b.period !== 'monthly' && ` ${PERIOD_NAMES[b.period]}`}{b.carried_over > 0 && ` · ${money(b.carried_over, b.currency)} carried over`}</span>
            <span>{status}</span>
          </span>
        </span>
      </button>
    </li>
  );
}

function goalNote(g: Goal, currency: string): string {
  const left = g.target_amount - g.current_amount;
  if (isReached(g)) return 'You made it.';
  if (g.deadline && daysUntil(g.deadline) <= 0) return `Was due by ${formatDate(g.deadline, 'MMMM yyyy')}. ${formatWhole(left, currency)} to go.`;
  if (g.deadline && g.suggested_monthly) return daysUntil(g.deadline) <= 30 ? `Save ${formatWhole(left, currency)} more by ${formatDate(g.deadline, 'MMMM d')}` : `Save ${formatWhole(g.suggested_monthly, currency)} a month to finish by ${formatDate(g.deadline, 'MMMM yyyy')}`;
  if (g.monthly_contribution) {
    const months = Math.ceil(left / g.monthly_contribution);
    return months <= 600 ? `At ${formatWhole(g.monthly_contribution, currency)} a month, done by ${formatDate(addMonths(new Date(), months).toISOString(), 'MMMM yyyy')}` : `You save ${formatWhole(g.monthly_contribution, currency)} a month`;
  }
  return 'Add a date to see what to save each month';
}

function GoalRow({ goal: g, color, currency, onOpen }: { goal: Goal; color: string; currency: string; onOpen: () => void }) {
  const length = 2 * Math.PI * 34;
  const share = Math.min(1, Math.max(0, g.current_amount / g.target_amount));
  return (
    <li>
      <button type="button" onClick={onOpen} className="w-full flex items-center gap-4 py-3.5 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800">
        <span className="relative w-[84px] h-[84px] flex-shrink-0 flex items-center justify-center text-lg font-extrabold">
          <svg aria-hidden="true" viewBox="0 0 80 80" className="absolute inset-0">
            <circle cx="40" cy="40" r="34" fill="none" strokeWidth="8" className="stroke-surface-200 dark:stroke-surface-700" />
            <circle cx="40" cy="40" r="34" fill="none" stroke={color} strokeWidth="8" strokeLinecap={share > 0 ? 'round' : 'butt'} transform="rotate(-90 40 40)" strokeDasharray={`${share * length} ${length}`} />
          </svg>
          {isReached(g) ? <Check aria-label="Reached" className="w-7 h-7" style={{ color }} /> : `${Math.floor(share * 100)}%`}
        </span>
        <span className="flex-1 min-w-0">
          <b className="block break-words">{g.name}</b>
          <span className="block"><b className="tabular-nums">{money(g.current_amount, currency)}</b> <span className="text-surface-500 dark:text-surface-400">of {money(g.target_amount, currency)}</span></span>
          <span className="block mt-0.5 text-sm text-surface-500 dark:text-surface-400">{goalNote(g, currency)}</span>
        </span>
      </button>
    </li>
  );
}

/** Whether what is put aside each month reaches the goals in time. */
function GoalsNeed({ goals, transfers, currency, onChange }: { goals: Goal[]; transfers: { item: RecurringTransaction; monthly: number }[]; currency: string; onChange: (item?: RecurringTransaction) => void }) {
  const dated = goals.filter((g) => !isReached(g) && g.deadline && g.suggested_monthly);
  if (!dated.length) return null;
  const needed = sum(dated.map((g) => g.suggested_monthly!));
  const moved = sum(transfers.map((t) => t.monthly));
  const saving = moved || sum(dated.map((g) => g.monthly_contribution || 0));
  const short = Math.ceil(needed - saving);
  const reaching = dated.length === 1 ? `Reaching ${dated[0].name}` : dated.length === 2 ? 'Reaching both goals' : `Reaching all ${dated.length} goals`;
  const names = [...new Set(transfers.map((t) => t.item.to_account_name))];
  const how = moved ? `You move ${formatWhole(moved, currency)} to ${names.length === 1 ? names[0] : 'savings'} each month.` : saving ? `You plan to save ${formatWhole(saving, currency)} each month.` : 'Nothing is set to go to savings yet.';
  const biggest = [...transfers].sort((a, b) => b.monthly - a.monthly)[0]?.item;
  return (
    <section aria-label="What your goals need" className="card p-5 sm:p-6 min-w-0 flex gap-4">
      <CategoryIcon icon={short > 0 ? Flag : Check} color={short > 0 ? '#7A5AF5' : '#17B47E'} />
      <div className="min-w-0">
        <h2 className="card-title">{short > 0 ? `Your ${dated.length === 1 ? 'goal needs' : 'goals need'} ${formatWhole(short, currency)}${saving ? ' more' : ''} a month` : `You're saving enough for your ${dated.length === 1 ? 'goal' : 'goals'}`}</h2>
        <p className="mt-1 text-[15px] text-surface-500 dark:text-surface-400">{how} {reaching} on time takes {formatWhole(needed, currency)}.</p>
        {(short > 0 || biggest) && <button type="button" onClick={() => onChange(biggest)} className="btn-soft mt-3">{biggest ? 'Change the transfer' : 'Set up a transfer'}</button>}
      </div>
    </section>
  );
}

type Editing = { kind: 'budget'; value: Budget | 'new' } | { kind: 'goal'; value: Goal | 'new' } | null;

/** Budgets and goals together: what is left to spend, and what is being saved for. */
export function PlanPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [budgets, setBudgets] = useState<Budget[] | null>(null);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [recurring, setRecurring] = useState<RecurringTransaction[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<Editing>(null);

  const load = useCallback(async () => {
    try {
      const [budgetData, goalData, repeating, accountData, categoryData] = await Promise.all([
        budgetsApi.getAll(), goalsApi.getAll(), recurringApi.getAll(), accountsApi.getAll(), categoriesApi.getAll('expense'),
      ]);
      setBudgets(toList(budgetData.data));
      setGoals(toList(goalData.data));
      setRecurring(toList(repeating.data));
      setAccounts(toList(accountData.data));
      setCategories(toList(categoryData.data));
      setFailed(false);
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useWebSocket({ dashboard_updated: load });
  const { open, dialogs } = usePlanDialogs(load);

  useEffect(() => {
    const kind = searchParams.get('new');
    if (kind === null) return;
    setEditing({ kind: kind === 'goal' ? 'goal' : 'budget', value: 'new' });
    setSearchParams((p) => { p.delete('new'); return p; }, { replace: true });
  }, [searchParams]);

  const currency = mainCurrency(accounts);
  const running = (budgets || []).filter(isRunning).sort((a, b) => b.percentage - a.percentage);
  const listed = [...running, ...(budgets || []).filter((b) => !isRunning(b))];
  const sortedGoals = [...goals].filter((g) => g.status !== 'cancelled').sort((a, b) => Number(isReached(a)) - Number(isReached(b)));
  const account = (id?: string | null) => accounts.find((a) => a.id === id);
  const isSavings = (a?: Account) => a?.type === 'savings' || a?.type === 'investment';
  const transfers = recurring
    .filter((r) => r.type === 'transfer' && r.is_active && isSavings(account(r.to_account_id)) && !isSavings(account(r.account_id)) && account(r.account_id)?.currency === currency)
    .map((item) => ({ item, monthly: perMonth(item.amount, item.frequency, item.interval_value) }));

  const switcher = (
    <div role="group" aria-label="What to add" className="seg !flex">
      {(['budget', 'goal'] as const).map((kind) => (
        <button key={kind} type="button" aria-pressed={editing?.kind === kind} onClick={() => setEditing({ kind, value: 'new' })} className={`${editing?.kind === kind ? 'seg-item-active' : 'seg-item'} flex-1 justify-center`}>{kind === 'budget' ? 'Budget' : 'Goal'}</button>
      ))}
    </div>
  );
  const nothing = (text: string, label: string, kind: 'budget' | 'goal') => (
    <div className="py-3">
      <p className="mb-4 text-[15px] text-surface-500 dark:text-surface-400">{text}</p>
      <button type="button" onClick={() => setEditing({ kind, value: 'new' })} className="btn-soft">{label}</button>
    </div>
  );

  return (
    <section className="page-container">
      <PageHeader title="Plan" subtitle="Budgets and goals"
        action={<button type="button" onClick={() => setEditing({ kind: 'budget', value: 'new' })} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> <span>Add<span className="max-sm:sr-only"> budget or goal</span></span></button>} />
      {!budgets ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : (
        <div className="grid items-start gap-4 lg:gap-5 lg:grid-cols-[minmax(0,1.27fr)_minmax(0,1fr)]">
          <div className="space-y-4 lg:space-y-5 min-w-0">
            {running.length > 0 && <LeftToSpend budgets={running} />}
            <HomeCard title="Budgets">
              {listed.length === 0 ? nothing("Set a limit for groceries or eating out, and see what's left as you spend.", 'Add a budget', 'budget') : (
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {listed.map((b, i) => <BudgetRow key={b.id} budget={b} color={budgetColor(b, i)} onOpen={() => setEditing({ kind: 'budget', value: b })} />)}
                </ul>
              )}
            </HomeCard>
          </div>
          <div className="space-y-4 lg:space-y-5 min-w-0">
            <GoalsNeed goals={sortedGoals} transfers={transfers} currency={currency} onChange={(item) => open('recurring', item?.id || 'transfer')} />
            <HomeCard title="Goals">
              {sortedGoals.length === 0 ? nothing('Save for a trip or a rainy day. Give it a date to see what to put aside each month.', 'Add a goal', 'goal') : (
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {sortedGoals.map((g, i) => <GoalRow key={g.id} goal={g} currency={currency} color={g.color || PALETTE[(i + 1) % PALETTE.length]} onOpen={() => setEditing({ kind: 'goal', value: g })} />)}
                </ul>
              )}
            </HomeCard>
          </div>
        </div>
      )}
      <BudgetModal budget={editing?.kind === 'budget' ? editing.value : null} categories={categories} switcher={switcher} onClose={() => setEditing(null)} onSaved={load} />
      <GoalModal goal={editing?.kind === 'goal' ? editing.value : null} switcher={switcher} onClose={() => setEditing(null)} onSaved={load} />
      {dialogs}
    </section>
  );
}
