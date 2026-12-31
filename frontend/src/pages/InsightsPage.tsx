import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ChevronLeft, ChevronRight, MessageSquare, Repeat, TrendingDown, TrendingUp } from 'lucide-react';
import { CategoryIcon } from '../components/CategoryIcon';
import { HomeCard, PALETTE } from '../components/home/SpendingCards';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { useWebSocket } from '../hooks/useWebSocket';
import { analysisApi } from '../services/api';
import type { InsightsData, InsightsPeriod } from '../types';
import { cn, formatCurrency, formatDate, formatWhole, todayISO } from '../utils/format';
import { movePeriod, periodName, periodShort } from '../utils/periods';

const PERIODS = [['monthly', 'Month'], ['quarterly', 'Quarter'], ['yearly', 'Year']] as const;
const THIS: Record<InsightsPeriod, string> = { monthly: 'this month', quarterly: 'this quarter', yearly: 'this year' };
const IN = '#17B47E';
const OUT = '#E5569A';
const TOP = 5;
const GOOD = 'text-emerald-600 dark:text-emerald-400';
const BAD = 'text-red-600 dark:text-red-400';

type CategoryRow = InsightsData['categories'][number];

const signed = (n: number, currency: string) => `${Math.round(n) > 0 ? '+' : Math.round(n) < 0 ? '−' : ''}${formatWhole(Math.abs(Math.round(n)), currency)}`;
const Nothing = ({ children }: { children: string }) => <p className="py-3 text-[15px] text-surface-500 dark:text-surface-400">{children}</p>;

function MoneyInAndOut({ data }: { data: InsightsData }) {
  const { period, currency } = data;
  // Leave out what came before anything was recorded.
  const first = data.bars.findIndex((b) => b.money_in || b.money_out);
  const bars = data.bars.slice(first < 0 ? data.bars.length : first);
  const top = Math.max(1, ...bars.flatMap((b) => [b.money_in, b.money_out]));
  const units = { monthly: 'month', quarterly: 'quarter', yearly: 'year' }[period];
  return (
    <HomeCard title="Money in and out" note={bars.length > 1 ? `${bars.length} ${units}s` : undefined}>
      {bars.length === 0 ? <Nothing>Money in and out will show here.</Nothing> : <>
        <ul aria-hidden="true" className="flex gap-4 mb-4 text-sm text-surface-500 dark:text-surface-400">
          {([['In', IN], ['Out', OUT]] as const).map(([label, color]) => <li key={label} className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded" style={{ backgroundColor: color }} />{label}</li>)}
        </ul>
        <ul className="grid gap-2 sm:gap-5" style={{ gridTemplateColumns: `repeat(${bars.length}, minmax(0, 1fr))` }}>
          {bars.map((b) => {
            const net = b.money_in - b.money_out;
            const name = periodName(period, b.start, true);
            return (
              <li key={b.start} title={`${name}: ${formatWhole(b.money_in, currency)} in, ${formatWhole(b.money_out, currency)} out`} className="flex flex-col items-center text-center">
                <span className="sr-only">{name}: {formatWhole(b.money_in, currency)} in, {formatWhole(b.money_out, currency)} out, </span>
                <span aria-hidden="true" className="flex items-end justify-center gap-1 w-full h-[170px]">
                  {([[b.money_in, IN], [b.money_out, OUT]] as const).map(([value, color]) => <span key={color} className="flex-1 max-w-[30px] rounded-lg" style={{ height: `${value ? Math.max(3, (value / top) * 100) : 0}%`, backgroundColor: color }} />)}
                </span>
                <span aria-hidden="true" className={cn('mt-2 text-sm', b.start === data.start ? 'font-bold' : 'font-medium')}>{periodShort(period, b.start)}</span>
                <span className={cn('text-[13px] sm:text-sm font-semibold tabular-nums whitespace-nowrap', Math.round(net) > 0 ? GOOD : Math.round(net) < 0 ? BAD : '')}>{signed(net, currency)}<span className="sr-only"> left</span></span>
              </li>
            );
          })}
        </ul>
      </>}
    </HomeCard>
  );
}

/** What stands out, in a sentence each. */
function WorthKnowing({ data, className }: { data: InsightsData; className?: string }) {
  const navigate = useNavigate();
  const { period, currency, bars } = data;
  const [last, now] = bars.slice(-2);
  const money = (n: number) => formatWhole(n, currency);
  const lastName = periodName(period, data.last_start);
  const when = data.is_current ? THIS[period] : `in ${periodName(period, data.start)}`;
  const kept = now.money_in - now.money_out;
  const lastKept = last.money_in - last.money_out;
  const notes: { icon: React.ComponentProps<typeof CategoryIcon>['icon']; color?: string | null; title: string; text: string; search?: string }[] = [];
  if (now.money_in || now.money_out) {
    const before = last.money_in || last.money_out ? ` In ${lastName} it was ${Math.round(lastKept) < 0 ? '−' : ''}${money(Math.abs(lastKept))}.` : '';
    notes.push(kept >= 0
      ? { icon: TrendingUp, color: IN, title: `You kept ${money(kept)} ${when}`, text: `That's ${Math.round((kept / Math.max(now.money_in, 0.01)) * 100)}% of what came in.${before}` }
      : { icon: TrendingDown, color: '#D1442B', title: `You spent ${money(-kept)} more than came in ${when}`, text: `${money(now.money_in)} in, ${money(now.money_out)} out.${before}` });
  }
  const { price_rises, new_charges, climbing } = data.patterns;
  const exact = (n: number) => formatCurrency(n, currency);
  for (const c of price_rises) {
    notes.push({
      icon: c.icon || TrendingUp, color: c.color, title: `${c.name} went up ${exact(c.amount - c.before)} a month`, search: c.name,
      text: `${exact(c.amount)}, up from ${exact(c.before)}. If it stays, that's ${money((c.amount - c.before) * 12)} more a year.`,
    });
  }
  for (const c of new_charges) {
    notes.push({
      icon: c.icon || Repeat, color: c.color, title: `${c.name} looks like a new monthly charge`, search: c.name,
      text: `${exact(c.amount)} a month since ${formatDate(c.since, 'MMMM d')}. That's ${money(c.amount * 12)} a year.`,
    });
  }
  for (const c of climbing) {
    notes.push({
      icon: c.icon || c.name.charAt(0).toUpperCase(), color: c.color, title: `${c.name} has gone up three months in a row`, search: c.name,
      text: `From ${money(c.first_amount)} in ${formatDate(c.first_month, 'MMMM')} to ${money(c.last_amount)} in ${formatDate(c.last_month, 'MMMM')}.`,
    });
  }
  // The biggest saving and the biggest rise, leaving out changes too small to matter.
  const smallest = Math.max(5, now.money_out * 0.01);
  const change = (c: CategoryRow) => c.amount - c.last_by_now;
  const byChange = data.categories.filter((c) => c.last_total > 0 && Math.abs(change(c)) >= smallest).sort((a, b) => change(a) - change(b));
  const picked = [byChange[0], byChange.length > 1 ? byChange[byChange.length - 1] : undefined].filter((c, i): c is CategoryRow => !!c && (i === 0 || change(c) > 0))
    .filter((c) => change(c) < 0 || !climbing.some((up) => up.category_id === c.category_id));
  for (const c of picked) {
    notes.push({
      icon: c.icon || c.name.charAt(0).toUpperCase(), color: c.color, title: `${c.name} is ${change(c) < 0 ? 'down' : 'up'} ${money(Math.abs(change(c)))}`,
      text: data.is_current ? `${money(c.amount)} so far, compared with ${money(c.last_by_now)} by this day in ${lastName}.` : `${money(c.amount)}, compared with ${money(c.last_total)} in ${lastName}.`,
    });
  }
  return (
    <HomeCard title="Worth knowing" className={className}>
      {notes.length === 0 ? <Nothing>{`Nothing came in or went out ${when}.`}</Nothing> : <>
        <ul className="divide-y divide-surface-200 dark:divide-surface-700">
          {notes.map((n) => (
            <li key={n.title} className="flex items-center gap-3 py-3">
              <CategoryIcon icon={n.icon} color={n.color} />
              <div className="flex-1 min-w-0"><b className="block break-words">{n.title}</b><p className="text-sm text-surface-500 dark:text-surface-400">{n.text}</p></div>
              {n.search && <Link to={`/transactions?search=${encodeURIComponent(n.search)}`} className="btn-soft">View<span className="sr-only"> {n.search} transactions</span></Link>}
            </li>
          ))}
        </ul>
        <button type="button" className="btn-soft mt-2" onClick={() => navigate('/copilot', { state: { ask: `How did my spending in ${periodName(period, data.start, true)} compare with ${periodName(period, data.last_start, true)}?` } })}>
          <MessageSquare aria-hidden="true" className="w-4 h-4" /> Ask Copilot about this
        </button>
      </>}
    </HomeCard>
  );
}

function Categories({ data }: { data: InsightsData }) {
  const [all, setAll] = useState(false);
  const { currency, period } = data;
  const [name, lastName] = [periodName(period, data.start), periodName(period, data.last_start)];
  const compare = data.categories.some((c) => c.last_total > 0);
  const many = data.categories.length > TOP + 1;
  const shown: CategoryRow[] = data.categories.slice(0, many && !all ? TOP : undefined);
  const rest = data.categories.slice(shown.length);
  const add = (field: 'amount' | 'last_total' | 'last_by_now') => rest.reduce((sum, c) => sum + c[field], 0);
  if (rest.length) shown.push({ name: 'Everything else', color: '#8FA09A', icon: '…', amount: add('amount'), last_total: add('last_total'), last_by_now: add('last_by_now') });
  const top = Math.max(1, ...shown.flatMap((c) => [c.amount, c.last_total]));
  return (
    <HomeCard title={compare ? `${name} and ${lastName}` : `Spending in ${name}`}>
      {shown.length === 0 ? <Nothing>{`Nothing spent in ${name}.`}</Nothing> : <>
        {compare && <p className="mb-1 text-sm text-surface-500 dark:text-surface-400">{data.is_current ? `Bars are ${name} so far, and the line marks all of ${lastName}. Changes compare with this day in ${lastName}.` : `Bars are ${name}. The line marks ${lastName}.`}</p>}
        <ul className="divide-y divide-surface-200 dark:divide-surface-700">
          {shown.map((c, i) => {
            const color = c.color || PALETTE[i % PALETTE.length];
            const change = Math.round(c.amount - c.last_by_now);
            return (
              <li key={c.category_id || c.name} className="flex items-center gap-3 py-3">
                <CategoryIcon icon={c.icon || c.name.charAt(0).toUpperCase()} color={color} />
                <div className="flex-1 min-w-0">
                  <div className="flex justify-between gap-3">
                    <b className="min-w-0 break-words">{c.name}</b>
                    <span className="whitespace-nowrap tabular-nums"><b>{formatWhole(c.amount, currency)}</b>{compare && <span className={cn('ml-1.5 text-sm font-semibold', change < 0 ? GOOD : 'text-surface-500 dark:text-surface-400')}>{change ? signed(change, currency) : 'Same'}</span>}</span>
                  </div>
                  <div aria-hidden="true" className="relative mt-2" title={compare ? `${lastName}: ${formatWhole(c.last_total, currency)}` : undefined}>
                    <div className="progress-bar"><div className="progress-fill" style={{ width: `${(c.amount / top) * 100}%`, backgroundColor: color }} /></div>
                    {c.last_total > 0 && <span className="absolute -top-1 h-4 w-[3px] rounded bg-surface-900 dark:bg-surface-100" style={{ left: `calc(${(c.last_total / top) * 100}% - 3px)` }} />}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
        {many && <button type="button" onClick={() => setAll(!all)} className="btn-soft w-full mt-2">{all ? 'Show less' : `Show all ${data.categories.length} categories`}</button>}
      </>}
    </HomeCard>
  );
}

function Merchants({ data }: { data: InsightsData }) {
  const [all, setAll] = useState(false);
  const shown = data.merchants.slice(0, all ? undefined : TOP);
  return (
    <HomeCard title="Where you spent most" note={periodName(data.period, data.start)}>
      {shown.length === 0 ? <Nothing>No purchases to show.</Nothing> : (
        <ul className="divide-y divide-surface-200 dark:divide-surface-700">
          {shown.map((m) => (
            <li key={m.merchant} className="flex items-center gap-3 py-2.5">
              <CategoryIcon icon={m.icon || m.merchant.charAt(0).toUpperCase()} color={m.color} />
              <div className="flex-1 min-w-0"><b className="block break-words line-clamp-2">{m.merchant}</b><span className="block text-sm text-surface-500 dark:text-surface-400">{m.count} {m.count === 1 ? 'purchase' : 'purchases'}</span></div>
              <b className="tabular-nums">{formatWhole(m.total, data.currency)}</b>
            </li>
          ))}
        </ul>
      )}
      {data.merchants.length > TOP && <button type="button" onClick={() => setAll(!all)} className="btn-soft w-full mt-2">{all ? 'Show less' : 'Show more'}</button>}
      <p className="mt-3 text-sm text-surface-500 dark:text-surface-400">Purchases only. Bills, repeating payments, income and transfers aren't counted.</p>
    </HomeCard>
  );
}

/** Where the money went, one month, quarter or year at a time. */
export function InsightsPage() {
  const [period, setPeriod] = useState<InsightsPeriod>('monthly');
  const [day, setDay] = useState(todayISO());
  const [data, setData] = useState<InsightsData | null>(null);
  const [failed, setFailed] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    const mine = ++request.current;
    try {
      const { data: found } = await analysisApi.getInsights(period, day);
      if (mine !== request.current) return;
      setData(found);
      setFailed(false);
    } catch { if (mine === request.current) { setFailed(true); setData(null); } }
  }, [period, day]);
  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);
  useWebSocket({ dashboard_updated: load });

  // From a finished year or quarter, a shorter period opens on its last one.
  const choose = (next: InsightsPeriod) => { if (data) setDay(data.is_current ? todayISO() : data.end); setPeriod(next); };
  const step = (by: number) => data && setDay(movePeriod(data.period, data.start, by));

  return (
    <section className="page-container">
      <PageHeader title="Insights" subtitle="Where your money goes" action={
        <div className="flex items-center gap-1.5 max-w-full">
          <button type="button" aria-label="Period before" disabled={!data} onClick={() => step(-1)} className="btn-soft !px-3"><ChevronLeft aria-hidden="true" className="w-5 h-5" /></button>
          <span aria-live="polite" className="sm:min-w-[8.5rem] text-center font-bold whitespace-nowrap">{data ? periodName(data.period, data.start, true) : ''}</span>
          <button type="button" aria-label="Period after" disabled={!data || data.is_current} onClick={() => step(1)} className="btn-soft !px-3 disabled:opacity-40"><ChevronRight aria-hidden="true" className="w-5 h-5" /></button>
          <select aria-label="Show a" value={period} onChange={(e) => choose(e.target.value as InsightsPeriod)} className="select-field !w-auto !rounded-full sm:ml-1">
            {PERIODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
      } />
      {!data ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : <>
        <div className="grid items-start gap-4 lg:gap-5 lg:grid-cols-[minmax(0,1.48fr)_minmax(0,1fr)]">
          {/* Two columns of their own height; on a phone, one list in the order below. */}
          <div className="contents lg:flex lg:order-2 flex-col gap-5 min-w-0">
            <WorthKnowing data={data} className="order-1" />
            <div className="order-4 min-w-0"><Merchants key={`m${data.period}${data.start}`} data={data} /></div>
          </div>
          <div className="contents lg:flex lg:order-1 flex-col gap-5 min-w-0">
            <div className="order-2 min-w-0"><MoneyInAndOut data={data} /></div>
            <div className="order-3 min-w-0"><Categories key={`c${data.period}${data.start}`} data={data} /></div>
          </div>
        </div>
        {data.other_currencies.length > 0 && <p className="mt-4 text-sm text-surface-500 dark:text-surface-400">These figures are for your {data.currency} accounts. Money in {data.other_currencies.join(' and ')} isn't added in.</p>}
      </>}
    </section>
  );
}
