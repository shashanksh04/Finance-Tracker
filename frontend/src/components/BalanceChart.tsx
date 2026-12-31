import { Area, AreaChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useThemeStore } from '../store/themeStore';
import { formatCurrency, formatDate, formatDay } from '../utils/format';

interface Point { date: string; balance: number }

/** A balance day by day, with its lowest point marked. */
export function BalanceChart({ points, lowest, now, hasPlans, currency }: { points: Point[]; lowest: Point; now: number; hasPlans: boolean; currency: string }) {
  const dark = useThemeStore((s) => s.darkMode);
  const money = (n: number) => formatCurrency(n, currency);
  const colors = dark
    ? { line: '#2FD09C', low: '#A48BFF', bad: '#FF9B84', text: '#A4AFAB', card: '#171B1E' }
    : { line: '#17B47E', low: '#7A5AF5', bad: '#D1442B', text: '#56625E', card: '#FFFFFF' };
  const values = points.map((p) => p.balance);
  const [min, max] = [Math.min(0, ...values), Math.max(1, now, ...values)];
  const middle = points[Math.floor(points.length / 2)].date;
  const last = points[points.length - 1].date;
  return (
    <figure className="min-w-0 m-0">
      <div className="flex justify-between gap-3 mb-1 text-sm">
        <span className="font-semibold">{money(now)} now</span>
        {hasPlans && <span className="font-semibold tabular-nums"><span aria-hidden="true" className="inline-block w-2.5 h-2.5 mr-1.5 rounded-full border-[3px] align-[-1px]" style={{ borderColor: lowest.balance < 0 ? colors.bad : colors.low }} />Lowest {money(lowest.balance)}</span>}
      </div>
      <div className="h-44 sm:h-52" role="img" aria-label={`Balance by day until ${formatDate(last, 'MMMM d')}. It starts at ${money(now)}, is lowest at ${money(lowest.balance)} on ${formatDate(lowest.date, 'MMMM d')}, and ends at ${money(points[points.length - 1].balance)}.`}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 10, right: 10, bottom: 0, left: 10 }}>
            <defs>
              <linearGradient id="covered-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={colors.line} stopOpacity={0.34} />
                <stop offset="1" stopColor={colors.line} stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <XAxis dataKey="date" hide />
            <YAxis hide domain={[min < 0 ? min - (max - min) * 0.1 : 0, max * 1.08]} />
            {min < 0 && <ReferenceLine y={0} stroke={colors.bad} strokeDasharray="3 5" />}
            <Tooltip cursor={{ stroke: colors.text, strokeDasharray: '3 5' }} content={({ active, payload }) => active && payload?.length ? (
              <div className="rounded-2xl bg-white dark:bg-surface-800 shadow-soft px-3.5 py-2 text-sm">
                <b className="block tabular-nums">{money(payload[0].payload.balance)}</b>
                <span className="text-surface-500 dark:text-surface-400">{formatDay(payload[0].payload.date)}</span>
              </div>
            ) : null} />
            <Area type="stepAfter" dataKey="balance" stroke={colors.line} strokeWidth={3} strokeLinejoin="round" fill="url(#covered-fill)" isAnimationActive={false} />
            {hasPlans && <ReferenceDot x={lowest.date} y={lowest.balance} r={6} fill={colors.card} stroke={lowest.balance < 0 ? colors.bad : colors.low} strokeWidth={3.5} />}
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div aria-hidden="true" className="flex justify-between px-2.5 mt-1 text-[13px] text-surface-500 dark:text-surface-400">
        {[points[0].date, middle, last].map((d) => <span key={d}>{formatDate(d, 'MMM d')}</span>)}
      </div>
    </figure>
  );
}
