import { useCallback, useEffect, useRef, useState } from 'react';
import { addDays, addMonths, endOfMonth, endOfWeek, format, isSameMonth, parseISO, startOfMonth, startOfWeek } from 'date-fns';
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { LoadFailed } from '../components/ui/LoadFailed';
import { PageHeader } from '../components/ui/PageHeader';
import { usePlanDialogs } from '../hooks/usePlanDialogs';
import { useWebSocket } from '../hooks/useWebSocket';
import { analysisApi, transactionsApi } from '../services/api';
import type { Transaction, UpcomingItem } from '../types';
import { cn, daysUntil, formatCurrency, formatDate, formatDay, formatShort, formatWhole, getDefaultCurrency, todayISO } from '../utils/format';
import { splitLabel } from '../utils/splits';
import { amountText, needsCategory } from '../utils/transactions';

const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const TONES = {
  spent: ['Spent', 'text-surface-900 dark:text-surface-100', 'bg-surface-900 dark:bg-surface-100'],
  in: ['Money in', 'text-emerald-600 dark:text-emerald-400', 'bg-emerald-600 dark:bg-emerald-400'],
  planned: ['Planned', 'text-violet-700 dark:text-violet-300', 'bg-violet-600 dark:bg-violet-300'],
  overdue: ['Overdue', 'text-red-600 dark:text-red-400', 'bg-red-600 dark:bg-red-400'],
  moved: ['Moved', 'text-surface-500 dark:text-surface-400', ''],
} as const;
type Tone = keyof typeof TONES;

interface Entry { name: string; amount: number; currency: string; tone: Tone }

const iso = (day: Date) => format(day, 'yyyy-MM-dd');
const signed = (amount: number, text: string, neutral = false) => `${neutral ? '' : amount > 0 ? '+' : '−'}${text}`;
const isLate = (item: UpcomingItem) => (item.kind === 'bill' || item.kind === 'card') && daysUntil(item.date) < 0;

/** What fits in a day's square: several purchases become one line. */
function entries(transactions: Transaction[], planned: UpcomingItem[]): Entry[] {
  const home = getDefaultCurrency();
  const list: Entry[] = [];
  const spent = new Map<string, Transaction[]>();
  for (const t of transactions) {
    const currency = t.currency || home;
    if (daysUntil(t.date) > 0) list.push({ name: t.description, amount: t.type === 'income' ? t.amount : -t.amount, currency, tone: t.type === 'income' ? 'in' : 'planned' });
    else if (t.type === 'income') list.push({ name: t.description, amount: t.amount, currency, tone: 'in' });
    else if (t.type === 'transfer') list.push({ name: t.description, amount: t.amount, currency, tone: 'moved' });
    else spent.set(currency, [...(spent.get(currency) || []), t]);
  }
  for (const [currency, bought] of spent) {
    list.push({ name: bought.length > 1 ? `${bought.length} purchases` : bought[0].description, amount: -bought.reduce((sum, t) => sum + t.amount, 0), currency, tone: 'spent' });
  }
  for (const p of planned) list.push({ name: p.name, amount: p.amount, currency: p.currency || home, tone: isLate(p) ? 'overdue' : p.amount > 0 ? 'in' : 'planned' });
  const order: Tone[] = ['overdue', 'in', 'planned', 'spent', 'moved'];
  return list.sort((a, b) => order.indexOf(a.tone) - order.indexOf(b.tone));
}

export function CalendarPage() {
  const today = todayISO();
  const [month, setMonth] = useState(() => startOfMonth(new Date()));
  const [selected, setSelected] = useState(today);
  const [data, setData] = useState<{ month: string; transactions: Transaction[]; planned: UpcomingItem[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const request = useRef(0);
  const first = startOfWeek(month);
  const last = endOfWeek(endOfMonth(month));

  const load = useCallback(async () => {
    const mine = ++request.current;
    try {
      const [start, end] = [iso(startOfWeek(month)), iso(endOfWeek(endOfMonth(month)))];
      const [transactions, planned] = await Promise.all([
        transactionsApi.getAll({ start_date: start, end_date: end, page_size: 1000 }), analysisApi.getPlanned(start, end),
      ]);
      if (mine !== request.current) return;
      setData({ month: iso(month), transactions: transactions.data.items, planned: planned.data });
      setFailed(false);
    } catch { if (mine === request.current) setFailed(true); }
  }, [month]);
  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);
  useWebSocket({ dashboard_updated: load });
  const { open, openItem, dialogs } = usePlanDialogs(load);

  const show = (next: Date) => {
    setMonth(startOfMonth(next));
    setSelected(isSameMonth(next, parseISO(today)) ? today : iso(startOfMonth(next)));
  };

  // Another month's entries must not show while this one loads.
  const ready = data?.month === iso(month) ? data : null;
  const transactionsOn = (day: string) => ready?.transactions.filter((t) => t.date.slice(0, 10) === day) || [];
  const plannedOn = (day: string) => ready?.planned.filter((p) => p.date === day) || [];
  const days: string[] = [];
  for (let day = first; day <= last; day = addDays(day, 1)) days.push(iso(day));

  const row = (key: string, name: string, note: string, amount: string, className: string, onClick: () => void) => (
    <li key={key}>
      <button type="button" onClick={onClick} className="w-full flex items-center justify-between gap-3 py-3 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800">
        <span className="min-w-0"><span className="block font-semibold break-words">{name}</span><span className="block text-sm text-surface-500 dark:text-surface-400">{note}</span></span>
        <span className={cn('font-semibold tabular-nums whitespace-nowrap', className)}>{amount}</span>
      </button>
    </li>
  );
  const chosen = { transactions: transactionsOn(selected), planned: plannedOn(selected) };

  return (
    <section className="page-container">
      <PageHeader title="Calendar" subtitle="What you spent, and what's coming"
        action={<button type="button" onClick={() => open('bill')} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> Add bill</button>} />
      {failed && !ready ? <LoadFailed onRetry={load} /> : (
        <div className="grid items-start gap-4 lg:gap-5 xl:grid-cols-[minmax(0,2.4fr)_minmax(0,1fr)]">
          <div className="card p-3 sm:p-6 min-w-0">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
              <div className="flex items-center gap-2">
                <button type="button" aria-label="Month before" onClick={() => show(addMonths(month, -1))} className="btn-soft !px-3"><ChevronLeft aria-hidden="true" className="w-5 h-5" /></button>
                <button type="button" aria-label="Month after" onClick={() => show(addMonths(month, 1))} className="btn-soft !px-3"><ChevronRight aria-hidden="true" className="w-5 h-5" /></button>
                <h2 aria-live="polite" className="card-title ml-1">{format(month, 'MMMM yyyy')}</h2>
              </div>
              {!isSameMonth(month, parseISO(today)) && <button type="button" onClick={() => show(parseISO(today))} className="text-link">Today</button>}
              <ul aria-hidden="true" className="flex flex-wrap gap-x-4 gap-y-1 sm:ml-auto text-sm text-surface-500 dark:text-surface-400">
                {(['spent', 'in', 'planned', 'overdue'] as const).map((tone) => <li key={tone} className="flex items-center gap-1.5"><span className={cn('w-2.5 h-2.5 rounded-full', TONES[tone][2])} />{TONES[tone][0]}</li>)}
              </ul>
            </div>
            <div className="grid grid-cols-7 gap-px rounded-2xl overflow-hidden border border-surface-200 dark:border-surface-700 bg-surface-200 dark:bg-surface-700">
              {WEEKDAYS.map((name) => (
                <div key={name} aria-hidden="true" className="px-1.5 sm:px-2 py-2 text-[13px] font-semibold bg-white dark:bg-surface-900 text-surface-500 dark:text-surface-400">
                  <span className="sm:hidden">{name[0]}</span><span className="hidden sm:inline">{name.slice(0, 3)}</span>
                </div>
              ))}
              {days.map((day) => {
                const list = entries(transactionsOn(day), plannedOn(day));
                const outside = !isSameMonth(parseISO(day), month);
                const label = `${formatDate(day, 'EEEE, MMMM d')}${list.length ? `: ${list.map((e) => `${e.name} ${signed(e.amount, formatWhole(Math.abs(e.amount), e.currency), e.tone === 'moved')}${e.tone === 'planned' || e.tone === 'overdue' ? ` ${e.tone}` : ''}`).join(', ')}` : ''}`;
                return (
                  <button key={day} type="button" aria-label={label} aria-pressed={day === selected} aria-current={day === today ? 'date' : undefined} onClick={() => setSelected(day)}
                    className={cn('min-w-0 min-h-[66px] sm:min-h-[92px] p-1 sm:p-2 flex flex-col items-start text-left overflow-hidden transition-colors hover:bg-surface-100 dark:hover:bg-surface-800',
                      day === today ? 'bg-primary-50 dark:bg-primary-900' : outside ? 'bg-surface-50 dark:bg-surface-950' : 'bg-white dark:bg-surface-900',
                      day === selected && 'ring-[2.5px] ring-inset ring-primary-600 dark:ring-primary-400')}>
                    <span className={cn('text-xs sm:text-sm tracking-tight sm:tracking-normal whitespace-nowrap', day === today ? 'font-bold' : 'text-surface-500 dark:text-surface-400')}>{formatDate(day, outside && (day === days[0] || day.endsWith('-01')) ? 'MMM d' : 'd')}</span>
                    {list.slice(0, 3).map((e, i) => (
                      <span key={i} className={cn('w-full text-[11px] sm:text-[13px] leading-snug font-semibold', i === 2 && 'max-sm:hidden', TONES[e.tone][1])}>
                        <span className="hidden lg:block truncate">{e.name}</span>
                        <span className="block truncate tracking-tight sm:tracking-normal tabular-nums">{signed(e.amount, formatShort(Math.abs(e.amount), e.currency), e.tone === 'moved')}</span>
                      </span>
                    ))}
                    {list.length > 2 && <span className={cn('text-[11px] sm:text-[13px] text-surface-500 dark:text-surface-400', list.length === 3 && 'sm:hidden')}>+<span className="sm:hidden">{list.length - 2}</span><span className="hidden sm:inline">{list.length - 3} more</span></span>}
                  </button>
                );
              })}
            </div>
          </div>
          <section aria-live="polite" aria-labelledby="day-title" className="card p-5 sm:p-6 min-w-0">
            <h2 id="day-title" className="card-title">{formatDay(selected)}</h2>
            {!ready ? <p className="py-3 text-[15px] text-surface-500 dark:text-surface-400">Loading</p>
              : chosen.transactions.length + chosen.planned.length === 0 ? <p className="py-3 text-[15px] text-surface-500 dark:text-surface-400">Nothing on this day.</p> : (
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {chosen.planned.map((p, i) => row(`p${i}`, p.name, isLate(p) ? 'Overdue' : p.kind === 'transfer' ? `Planned · ${p.account_name} → ${p.to_account_name || 'Unknown'}` : `Planned${p.account_name ? ` · ${p.account_name}` : ''}`,
                    signed(p.amount, formatCurrency(Math.abs(p.amount), p.currency || undefined), p.kind === 'transfer'), isLate(p) ? TONES.overdue[1] : p.amount > 0 ? TONES.in[1] : '', () => openItem(p)))}
                  {chosen.transactions.map((t) => {
                    const amount = amountText(t);
                    const kind = needsCategory(t) ? 'Needs a category' : t.splits?.length ? `Split: ${splitLabel(t.splits)}` : t.category_name;
                    return row(t.id, t.description || t.merchant || 'No description', t.type === 'transfer' ? `${t.account_name} → ${t.to_account_name || 'Unknown'}` : `${kind} · ${t.account_name}`,
                      amount.text, amount.className, () => open('transaction', t.id));
                  })}
                </ul>
              )}
          </section>
        </div>
      )}
      {dialogs}
    </section>
  );
}
