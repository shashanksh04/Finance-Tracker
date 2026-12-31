import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { HomeCard } from '../components/home/SpendingCards';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { useWebSocket } from '../hooks/useWebSocket';
import { analysisApi } from '../services/api';
import { useThemeStore } from '../store/themeStore';
import type { Account, NetWorthPoint, NetWorthTrend } from '../types';
import { cn, formatCurrency, formatDate, formatShort, formatWhole } from '../utils/format';

const RANGES = [[6, '6 months'], [12, '1 year'], [24, '2 years'], [36, '3 years']] as const;
const COLORS: Record<Account['type'], string> = { checking: '#2B8CDE', savings: '#17B47E', cash: '#17B47E', credit: '#E5569A', loan: '#E5569A', investment: '#7A5AF5', other: '#78847F' };
const monthName = (p: NetWorthPoint, pattern: string) => formatDate(`${p.month}-01`, pattern);

function Change({ value, currency }: { value: number | null; currency: string }) {
  if (value === null) return <span className="text-surface-500 dark:text-surface-400">Start</span>;
  const n = Math.round(value);
  return <span className={cn('font-semibold', n > 0 ? 'text-emerald-600 dark:text-emerald-400' : n < 0 ? 'text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400')}>{n === 0 ? 'Same' : `${n > 0 ? '+' : '−'}${formatWhole(Math.abs(n), currency)}`}</span>;
}

function Chart({ data }: { data: NetWorthTrend }) {
  const dark = useThemeStore((s) => s.darkMode);
  const { series, currency } = data;
  const colors = dark ? { line: '#A48BFF', text: '#A4AFAB', grid: '#2A3135', card: '#171B1E' } : { line: '#7A5AF5', text: '#56625E', grid: '#E6ECE9', card: '#FFFFFF' };
  const [first, last] = [series[0], series[series.length - 1]];
  const dots = series.length <= 13;
  return (
    <div className="h-64 sm:h-72 mt-4 -ml-1" role="img" aria-label={`Net worth by month, from ${formatWhole(first.net_worth, currency)} in ${monthName(first, 'MMMM yyyy')} to ${formatWhole(last.net_worth, currency)} now.`}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={series} margin={{ top: 10, right: 14, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} strokeDasharray="3 5" stroke={colors.grid} />
          <XAxis dataKey="month" tickFormatter={(m) => formatDate(`${m}-01`, series.length > 12 ? 'MMM yy' : 'MMM')} minTickGap={18} tick={{ fontSize: 13, fill: colors.text }} axisLine={false} tickLine={false} dy={6} />
          <YAxis domain={['auto', 'auto']} tickCount={4} width={58} tickFormatter={(v) => formatShort(v, currency)} tick={{ fontSize: 13, fill: colors.text }} axisLine={false} tickLine={false} />
          <Tooltip cursor={{ stroke: colors.text, strokeDasharray: '3 5' }} content={({ active, payload }) => active && payload?.length ? (
            <div className="rounded-2xl bg-white dark:bg-surface-800 shadow-soft px-3.5 py-2 text-sm">
              <b className="block tabular-nums">{formatCurrency(payload[0].payload.net_worth, currency)}</b>
              <span className="text-surface-500 dark:text-surface-400">{payload[0].payload === last ? 'Today' : `End of ${monthName(payload[0].payload, 'MMMM yyyy')}`}</span>
            </div>
          ) : null} />
          <Line type="linear" dataKey="net_worth" stroke={colors.line} strokeWidth={3} strokeLinejoin="round" isAnimationActive={false}
            dot={dots ? { r: 5, fill: colors.card, stroke: colors.line, strokeWidth: 3 } : false} activeDot={{ r: 6, fill: colors.line, stroke: colors.card, strokeWidth: 3 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

/** What there is minus what is owed, month by month. */
export function NetWorthPage() {
  const [data, setData] = useState<NetWorthTrend | null>(null);
  const [months, setMonths] = useState(12);
  const [failed, setFailed] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    const mine = ++request.current;
    try {
      const { data: found } = await analysisApi.getNetWorthTrend(months);
      if (mine !== request.current) return;
      setData(found);
      setFailed(false);
    } catch { if (mine === request.current) { setFailed(true); setData(null); } }
  }, [months]);
  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);
  useWebSocket({ dashboard_updated: load });

  const series = data?.series || [];
  const [first, last] = [series[0], series[series.length - 1]];
  const change = first ? Math.round(last.net_worth) - Math.round(first.net_worth) : 0;
  const accounts = data?.accounts.filter((a) => a.balance !== 0) || [];
  const biggest = Math.max(1, ...accounts.map((a) => Math.abs(a.balance)));
  const money = (n: number) => formatCurrency(n, data?.currency);

  return (
    <section className="page-container">
      <PageHeader title="Net worth" subtitle="What you have, minus what you owe" action={
        <select aria-label="How far back" value={months} onChange={(e) => setMonths(Number(e.target.value))} className="select-field !w-auto !rounded-full">
          {RANGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      } />
      {!data ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : !first ? (
        <div className="card px-6 py-14 text-center">
          <h2 className="card-title">Nothing to add up yet</h2>
          <p className="mt-1 mb-5 text-[15px] text-surface-500 dark:text-surface-400">Add your accounts and cards to see what you're worth, and how it changes.</p>
          <Link to="/accounts?new=1" className="btn-primary">Add an account</Link>
        </div>
      ) : (
        <div className="grid items-start gap-4 lg:gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
          <HomeCard title="Net worth" note={series.length > 1 ? `Since ${monthName(first, 'MMMM yyyy')}` : 'Today'}>
            <p className="text-[clamp(2rem,9vw,2.9rem)] leading-tight font-extrabold tracking-tighter tabular-nums break-words">{money(last.net_worth)}</p>
            {series.length > 1 && <>
              <p className="text-[15px] text-surface-500 dark:text-surface-400"><Change value={change} currency={data.currency} /> since the end of {monthName(first, 'MMMM yyyy')}</p>
              <Chart data={data} />
            </>}
          </HomeCard>
          <HomeCard title="What makes it up" className="self-stretch">
            <ul className="divide-y divide-surface-200 dark:divide-surface-700">
              {accounts.map((a) => (
                <li key={a.id} className="py-3">
                  <div className="flex justify-between gap-3"><span className="min-w-0 break-words">{a.name}</span><b className="tabular-nums whitespace-nowrap">{money(a.balance)}</b></div>
                  <div aria-hidden="true" className="progress-bar mt-1.5"><div className="progress-fill" style={{ width: `${(Math.abs(a.balance) / biggest) * 100}%`, backgroundColor: a.balance < 0 ? '#E5569A' : COLORS[a.type] }} /></div>
                </li>
              ))}
              <li className="flex justify-between gap-3 pt-3 font-bold"><span>Net worth</span><span className="tabular-nums">{money(last.net_worth)}</span></li>
            </ul>
            {data.other_currencies.length > 0 && <p className="mt-3 text-sm text-surface-500 dark:text-surface-400">Accounts in {data.other_currencies.join(' and ')} aren't added in.</p>}
          </HomeCard>
          <section aria-labelledby="by-month" className="card p-5 sm:p-6 min-w-0 lg:col-span-2">
            <h2 id="by-month" className="card-title mb-2">Month by month</h2>
            <table className="w-full tabular-nums">
              <thead className="text-sm text-surface-500 dark:text-surface-400">
                <tr>{['Month', 'You had', 'You owed', 'Net worth', 'Change'].map((h, i) => <th key={h} scope="col" className={cn('py-2 font-semibold', i ? 'text-right pl-3' : 'text-left', (i === 1 || i === 2) && 'max-sm:hidden')}>{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-surface-200 dark:divide-surface-700 border-t border-surface-200 dark:border-surface-700">
                {[...series].reverse().map((p) => (
                  <tr key={p.month}>
                    <th scope="row" className="py-3 text-left font-bold">{monthName(p, 'MMM yyyy')}</th>
                    <td className="py-3 pl-3 text-right max-sm:hidden">{money(p.assets)}</td>
                    <td className="py-3 pl-3 text-right max-sm:hidden">{money(p.liabilities)}</td>
                    <td className="py-3 pl-3 text-right font-bold">{money(p.net_worth)}</td>
                    <td className="py-3 pl-3 text-right"><Change value={p.change} currency={data.currency} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </section>
  );
}
