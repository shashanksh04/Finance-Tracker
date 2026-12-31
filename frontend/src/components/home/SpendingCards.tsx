import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { PieChart } from 'lucide-react';
import type { HomeData } from '../../types';
import { formatDate, formatWhole } from '../../utils/format';
import { CategoryIcon } from '../CategoryIcon';

export const PALETTE = ['#7A5AF5', '#17B47E', '#EFA22F', '#2B8CDE', '#E5569A'];
const TOP = 4;

export function HomeCard({ title, note, to, linkText, className = '', children }: { title: string; note?: string; to?: string; linkText?: string; className?: string; children: ReactNode }) {
  return (
    <section aria-label={title} className={`card p-5 sm:p-6 min-w-0 ${className}`}>
      <div className="flex items-center justify-between gap-3 min-h-[44px]">
        <h2 className="card-title">{title}{note && <span className="ml-1.5 text-sm font-medium tracking-normal text-surface-500 dark:text-surface-400">{note}</span>}</h2>
        {to && <Link to={to} className="text-link">{linkText}<span className="sr-only"> {title}</span></Link>}
      </div>
      {children}
    </section>
  );
}

const Nothing = ({ children }: { children: ReactNode }) => <p className="py-3 text-[15px] text-surface-500 dark:text-surface-400">{children}</p>;

const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const looksLike = (a: string, b: string) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i])) < 60;

/** The biggest categories, each in a color that can be told apart from the others. */
function slices(categories: HomeData['spending']['categories']) {
  const shown = categories.length > TOP + 1 ? categories.slice(0, TOP) : categories;
  const rest = categories.slice(shown.length).reduce((sum, c) => sum + c.amount, 0);
  const all = rest ? [...shown, { name: 'Everything else', color: '#8FA09A', amount: rest }] : shown;
  const used: string[] = [];
  const taken = (color: string) => used.some((u) => looksLike(u, color));
  return all.map((c) => {
    let color = c.color?.toLowerCase();
    if (!color || taken(color)) color = PALETTE.map((p) => p.toLowerCase()).find((p) => !taken(p)) || '#8fa09a';
    used.push(color);
    return { ...c, color };
  });
}

export function SpendingCard({ home }: { home: HomeData }) {
  const { total, last_month_by_now: before, categories } = home.spending;
  const money = (n: number) => formatWhole(n, home.currency);
  const parts = slices(categories);
  const thisMonth = home.months[home.months.length - 1].month;
  const lastMonth = home.months[home.months.length - 2].month;
  const less = Math.round(before) - Math.round(total);
  const length = 2 * Math.PI * 54;
  let start = 0;
  return (
    <HomeCard title="Spending" note={formatDate(thisMonth, 'MMMM')} to="/analysis" linkText="Details">
      {total <= 0 ? <Nothing>Nothing spent yet this month.</Nothing> : (
        <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-3">
          <svg aria-hidden="true" viewBox="0 0 150 150" className="w-[150px] h-[150px] flex-shrink-0">
            {parts.map((c) => {
              const share = (c.amount / total) * length;
              const gap = parts.length > 1 ? Math.min(3, share / 2) : 0;
              const from = start;
              start += share;
              return <circle key={c.name} cx="75" cy="75" r="54" fill="none" stroke={c.color} strokeWidth="20" transform="rotate(-90 75 75)"
                strokeDasharray={`${share - gap} ${length - share + gap}`} strokeDashoffset={-from}><title>{`${c.name} ${money(c.amount)}`}</title></circle>;
            })}
            <text x="75" y="82" textAnchor="middle" fontSize={money(total).length > 7 ? 15 : 20} className="fill-current font-extrabold">{money(total)}</text>
          </svg>
          <ul className="flex-1 min-w-[165px]">
            {parts.map((c) => (
              <li key={c.name} className="flex items-center gap-2.5 py-1 text-[15px]">
                <span aria-hidden="true" className="w-2.5 h-2.5 rounded flex-shrink-0" style={{ backgroundColor: c.color }} />
                <span className="flex-1 min-w-0 break-words">{c.name}</span>
                <b className="font-semibold tabular-nums">{money(c.amount)}</b>
              </li>
            ))}
          </ul>
        </div>
      )}
      {before > 0 && (
        <p className="mt-3 text-sm text-surface-500 dark:text-surface-400">
          {less === 0 ? 'About the same as' : <><b className={less > 0 ? 'text-primary-700 dark:text-primary-300' : 'text-surface-900 dark:text-surface-100'}>{money(Math.abs(less))} {less > 0 ? 'less' : 'more'}</b> than</>} by this day in {formatDate(lastMonth, 'MMMM')}
        </p>
      )}
    </HomeCard>
  );
}

const compact = (n: number) => new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(n);

export function MonthsCard({ home }: { home: HomeData }) {
  const { next_month: next, currency } = home;
  // Leave out the empty months from before anything was recorded.
  const first = home.months.findIndex((m) => m.total > 0);
  const months = home.months.slice(first < 0 ? -1 : first);
  const bars = [...months.map((m) => ({ ...m, planned: false })), ...(next.planned > 0 ? [{ month: next.month, total: next.planned, planned: true }] : [])];
  const top = Math.max(...bars.map((b) => b.total));
  const current = months.length - 1;
  return (
    <HomeCard title="By month">
      {top <= 0 ? <Nothing>Your spending for each month will show here.</Nothing> : (
        <ul className="grid gap-2.5 items-end" style={{ gridTemplateColumns: `repeat(${bars.length}, minmax(0, 1fr))` }}>
          {bars.map((b, i) => (
            <li key={b.month} title={`${formatDate(b.month, 'MMMM')}: ${formatWhole(b.total, currency)}${b.planned ? ' planned' : ''}`} className={`flex flex-col items-center gap-1.5 text-[13px] ${i === current ? 'font-bold' : 'font-medium text-surface-500 dark:text-surface-400'}`}>
              <span className="tabular-nums">{compact(b.total)}</span>
              <span aria-hidden="true" style={{ height: `${Math.max(4, (b.total / top) * 122)}px` }}
                className={`w-full max-w-[36px] rounded-lg ${b.planned ? 'planned-bar' : i === current ? 'bg-primary-600 dark:bg-primary-400' : 'bg-primary-200 dark:bg-primary-800'}`} />
              <span className="text-sm">{formatDate(b.month, 'MMM')}</span>
            </li>
          ))}
        </ul>
      )}
      {next.planned > 0 && <p className="mt-3 text-sm text-surface-500 dark:text-surface-400">Striped: <b className="text-surface-900 dark:text-surface-100">{formatWhole(next.planned, currency)}</b> of {formatDate(next.month, 'MMMM')} bills already planned</p>}
    </HomeCard>
  );
}

export function BudgetsCard({ home, className }: { home: HomeData; className?: string }) {
  const length = 2 * Math.PI * 30;
  return (
    <HomeCard title="Budgets" to={home.budgets.length ? '/budgets' : '/budgets?new=budget'} linkText={home.budgets.length ? 'See all' : 'Add one'} className={className}>
      {home.budgets.length === 0 ? <Nothing>Set a limit for groceries or eating out, and see what's left here.</Nothing> : (
        <ul className="grid grid-cols-[repeat(auto-fit,minmax(68px,1fr))] xl:grid-cols-2 gap-x-1.5 gap-y-3.5 pt-1">
          {home.budgets.map((b, i) => {
            const color = b.left < 0 ? '#D1442B' : b.color || PALETTE[(i + 1) % PALETTE.length];
            return (
              <li key={b.id} className="flex flex-col items-center text-center min-w-0">
                <span className="relative w-[70px] h-[70px] flex items-center justify-center">
                  <svg role="img" aria-label={`${Math.round(b.percentage)}% used`} viewBox="0 0 70 70" className="absolute inset-0">
                    <circle cx="35" cy="35" r="30" fill="none" strokeWidth="7" className="stroke-surface-200 dark:stroke-surface-700" />
                    <circle cx="35" cy="35" r="30" fill="none" stroke={color} strokeWidth="7" strokeLinecap={b.percentage > 0 ? 'round' : 'butt'} transform="rotate(-90 35 35)"
                      strokeDasharray={`${Math.min(b.percentage / 100, 1) * length} ${length}`} />
                  </svg>
                  <CategoryIcon icon={b.icon || PieChart} color={color} className="!bg-transparent text-2xl" />
                </span>
                <b className="mt-1.5 text-[15px] tabular-nums">{formatWhole(Math.abs(b.left), home.currency)} {b.left < 0 ? 'over' : 'left'}</b>
                <span className="w-full truncate text-[13px] text-surface-500 dark:text-surface-400" title={b.name}>{b.name}</span>
              </li>
            );
          })}
        </ul>
      )}
    </HomeCard>
  );
}
