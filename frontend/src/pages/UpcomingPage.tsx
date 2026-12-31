import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { BalanceChart } from '../components/BalanceChart';
import { PlanIcon } from '../components/PlanIcon';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { usePlanDialogs } from '../hooks/usePlanDialogs';
import { useWebSocket } from '../hooks/useWebSocket';
import { accountsApi, analysisApi, billsApi, toList } from '../services/api';
import type { Account, Bill, UpcomingData, UpcomingItem } from '../types';
import { cn, daysUntil, formatCurrency, formatDate, formatDay, formatDayInText } from '../utils/format';
import { repeatText } from '../utils/schedule';

const RANGES = [[30, '30 days'], [90, '3 months'], [180, '6 months'], [365, '1 year']] as const;
const SHOWN = 40;
const PAID_SHOWN = 5;

const overdueText = (days: number) => `Overdue by ${days} ${days === 1 ? 'day' : 'days'}`;

function note(item: UpcomingItem): string {
  if (item.kind === 'card') return 'Amount due on your statement';
  if (item.kind === 'bill') return 'Bill';
  const route = item.kind === 'transfer' ? `${item.account_name} → ${item.to_account_name || 'Unknown'}` : item.account_name;
  return `${item.frequency ? repeatText(item.frequency, item.interval_value || 1) : 'Planned'} · ${route}`;
}

/** Every known bill, paycheck and payment in order, and what each one leaves. */
export function UpcomingPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<UpcomingData | null>(null);
  const [paid, setPaid] = useState<Bill[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [failed, setFailed] = useState(false);
  const [days, setDays] = useState(30);
  const [accountId, setAccountId] = useState('');
  const [shown, setShown] = useState(SHOWN);
  const [paidShown, setPaidShown] = useState(PAID_SHOWN);
  const request = useRef(0);

  const load = useCallback(async () => {
    const mine = ++request.current;
    try {
      const [upcoming, bills, accountData] = await Promise.all([analysisApi.getUpcoming(days, accountId), billsApi.getAll(), accountsApi.getAll()]);
      if (mine !== request.current) return;
      setData(upcoming.data);
      setPaid((toList(bills.data) as Bill[]).filter((b) => b.is_paid).sort((a, b) => (b.paid_date || b.due_date).localeCompare(a.paid_date || a.due_date)));
      setAccounts((toList(accountData.data) as Account[]).filter((a) => ['checking', 'savings', 'cash'].includes(a.type)));
      setFailed(false);
    } catch { if (mine === request.current) setFailed(true); }
  }, [days, accountId]);

  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);
  useWebSocket({ dashboard_updated: load });
  const { open, openItem, dialogs } = usePlanDialogs(load);

  useEffect(() => {
    if (!searchParams.has('new')) return;
    open('bill');
    setSearchParams((p) => { p.delete('new'); return p; }, { replace: true });
  }, [searchParams]);

  const items = data?.items || [];
  // Named on the last thing that happens that day, when the balance is there.
  const lowestIndex = data?.lowest ? items.reduce((found, item, i) => (item.amount < 0 && item.balance === data.lowest!.balance ? i : found), -1) : -1;
  const byDay = items.slice(0, shown).reduce<{ date: string; rows: [UpcomingItem, number][] }[]>((groups, item, i) => {
    const last = groups[groups.length - 1];
    if (last?.date === item.date) last.rows.push([item, i]); else groups.push({ date: item.date, rows: [[item, i]] });
    return groups;
  }, []);

  return (
    <section className="page-container">
      <PageHeader title="Upcoming" subtitle="Bills, paychecks and card payments"
        action={<button type="button" onClick={() => open('bill')} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> Add bill</button>} />

      {!data ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : (
        <div className="grid items-start gap-4 lg:gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
          <aside aria-label="Balance ahead" className="card p-5 sm:p-6 min-w-0 xl:order-last">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h2 className="card-title">{data.account_names.length === 1 ? `${data.account_names[0]} balance` : 'Balance'}</h2>
              <select aria-label="How far ahead" value={days} onChange={(e) => { setDays(Number(e.target.value)); setShown(SHOWN); }} className="select-field !w-auto !rounded-full">
                {RANGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            {accounts.length > 1 && (
              <select aria-label="Account" value={accountId} onChange={(e) => { setAccountId(e.target.value); setShown(SHOWN); }} className="select-field !rounded-full mb-4">
                <option value="">Everyday money</option>
                {accounts.map((a) => <option key={a.id} value={a.id}>Only {a.name}</option>)}
              </select>
            )}
            {data.balance_now !== null && data.lowest ? <>
              <BalanceChart points={data.points} lowest={data.lowest} now={data.balance_now} hasPlans={items.length > 0} currency={data.currency} />
              <dl className="mt-4 divide-y divide-surface-200 dark:divide-surface-700 border-t border-surface-200 dark:border-surface-700 text-[15px]">
                {([['Coming in', data.coming_in, '+'], ['Going out', data.going_out, '−'], [`Left on ${formatDate(data.until, days > 300 ? 'MMM d, yyyy' : 'MMM d')}`, data.points[data.points.length - 1].balance, '']] as const).map(([label, value, sign]) => (
                  <div key={label} className="flex justify-between gap-3 py-3">
                    <dt>{label}</dt>
                    <dd className={cn('font-bold tabular-nums', sign === '+' && value > 0 && 'text-emerald-600 dark:text-emerald-400', !sign && value < 0 && 'text-red-600 dark:text-red-400')}>{value ? sign : ''}{formatCurrency(value, data.currency)}</dd>
                  </div>
                ))}
              </dl>
            </> : <p className="text-[15px] text-surface-500 dark:text-surface-400">Add a checking, savings or cash account to see what your bills leave. <Link to="/accounts?new=1" className="font-semibold text-primary-700 dark:text-primary-300">Add an account</Link></p>}
            <p className="mt-2 text-sm text-surface-500 dark:text-surface-400">
              {accountId ? "Only what's planned for this account. Bills aren't tied to an account, so they're left out here."
                : "Known bills, paychecks and card payments only. Everyday spending isn't included yet."}
              {data.other_currencies.length > 0 && ` Accounts in ${data.other_currencies.join(' and ')} aren't included.`}
            </p>
          </aside>

          <div className="space-y-4 lg:space-y-5 min-w-0">
            {items.length === 0 ? (
              <div className="card px-6 py-14 text-center">
                <h2 className="card-title">Nothing planned</h2>
                <p className="mt-1 mb-5 text-[15px] text-surface-500 dark:text-surface-400">Add a bill, or a paycheck or payment that repeats, and see what it leaves.</p>
                <div className="flex flex-wrap justify-center gap-3">
                  <button type="button" onClick={() => open('bill')} className="btn-primary">Add bill</button>
                  <button type="button" onClick={() => open('recurring')} className="btn-secondary">Add repeating</button>
                </div>
              </div>
            ) : (
              <section aria-label="Timeline" className="card px-4 sm:px-6 py-2 sm:py-3">
                {byDay.map(({ date, rows }) => (
                  <div key={`${date}-${rows[0][1]}`} className="md:grid md:grid-cols-[104px_minmax(0,1fr)] md:border-t md:first:border-0 border-surface-200 dark:border-surface-700">
                    <h2 className="pt-4 md:pt-[22px] text-sm md:text-[15px] font-semibold text-surface-500 dark:text-surface-400">{formatDay(date)}</h2>
                    <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                      {rows.map(([item, i]) => {
                        const late = -daysUntil(item.date);
                        const isLate = late > 0 && (item.kind === 'bill' || item.kind === 'card');
                        const isDue = late >= -3 && (item.kind === 'bill' || item.kind === 'card');
                        const currency = item.currency || data.currency;
                        return (
                          <li key={i} className="grid grid-cols-[minmax(0,1fr)_auto] sm:grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-3 py-1">
                            <button type="button" onClick={() => openItem(item)} className="min-w-0 flex items-center gap-3 py-2 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800">
                              <PlanIcon kind={item.kind} name={item.name} />
                              <span className="flex-1 min-w-0">
                                <span className="block font-semibold break-words line-clamp-2">{item.name}</span>
                                <span className={cn('block text-sm', isLate ? 'font-semibold text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400')}>{isLate ? overdueText(late) : note(item)}</span>
                                {i === lowestIndex && <span className={cn('block text-sm font-semibold', data.lowest!.balance < 0 ? 'text-red-600 dark:text-red-400' : 'text-primary-700 dark:text-primary-300')}>Lowest point</span>}
                              </span>
                            </button>
                            {isDue && (
                              <button type="button" onClick={() => (item.bill_id ? open('pay', item.bill_id) : openItem(item))} aria-label={item.bill_id ? `Mark ${item.name} as paid` : `Make the ${item.name}`}
                                className={cn('btn-soft max-sm:order-last max-sm:col-span-2 max-sm:mb-2', isLate && '!bg-red-50 dark:!bg-red-900/30 !text-red-600 dark:!text-red-400')}>{item.bill_id ? 'Mark paid' : 'Pay'}</button>
                            )}
                            <span className="sm:col-start-3 text-right whitespace-nowrap">
                              <span className={cn('block font-semibold tabular-nums', item.amount > 0 && 'text-emerald-600 dark:text-emerald-400')}>{item.amount > 0 ? '+' : '−'}{formatCurrency(Math.abs(item.amount), currency)}</span>
                              {item.balance != null && <span className={cn('block text-sm tabular-nums', item.balance < 0 ? 'font-semibold text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400')}>{formatCurrency(item.balance, data.currency)} left</span>}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ))}
                {items.length > shown && <button type="button" onClick={() => setShown((n) => n + SHOWN)} className="btn-soft w-full my-3">Show more ({(items.length - shown).toLocaleString()})</button>}
              </section>
            )}

            {paid.length > 0 && (
              <section aria-labelledby="paid-title" className="card px-4 sm:px-6 py-4">
                <h2 id="paid-title" className="card-title">Paid bills <span className="text-sm font-medium tracking-normal text-surface-500 dark:text-surface-400">{paid.length}</span></h2>
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {paid.slice(0, paidShown).map((bill) => (
                    <li key={bill.id}>
                      <button type="button" onClick={() => open('bill', bill.id)} className="w-full flex items-center gap-3 py-3 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800">
                        <PlanIcon kind="bill" name={bill.name} />
                        <span className="flex-1 min-w-0">
                          <span className="block font-semibold break-words line-clamp-2">{bill.name}</span>
                          <span className="block text-sm text-surface-500 dark:text-surface-400">Paid {bill.paid_date ? formatDayInText(bill.paid_date) : ''}{bill.paid_from ? ` from ${bill.paid_from}` : ''}</span>
                        </span>
                        <span className="font-semibold tabular-nums text-surface-500 dark:text-surface-400">{formatCurrency(bill.amount, data.currency)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
                {paid.length > paidShown && <button type="button" onClick={() => setPaidShown((n) => n + 20)} className="btn-soft w-full mt-2">Show more</button>}
              </section>
            )}
          </div>
        </div>
      )}
      {dialogs}
    </section>
  );
}
