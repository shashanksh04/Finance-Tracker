import { Link } from 'react-router-dom';
import { AlertCircle, CalendarPlus, Check } from 'lucide-react';
import type { HomeData } from '../../types';
import { daysUntil, formatDate, formatWhole } from '../../utils/format';
import { BalanceChart } from '../BalanceChart';

type Covered = NonNullable<HomeData['covered']>;

const nameList = (names: string[]) => (names.length > 2 ? `these ${names.length} accounts` : names.join(' and '));

/** The first day the money runs out, which can be before the lowest day. */
const shortFrom = ({ points, lowest }: Covered) => points.find((p) => p.balance < 0)?.date || lowest.date;

function explain(covered: Covered): string {
  const { account_names, lowest, has_plans, until } = covered;
  const names = nameList(account_names);
  if (!has_plans) return `This is what ${names} ${account_names.length > 1 ? 'hold' : 'holds'} now. Add your bills, paychecks and repeating payments to see if they're covered.`;
  const today = daysUntil(lowest.date) === 0;
  if (lowest.balance < 0) {
    const from = shortFrom(covered);
    const runsOut = `${names} would run out ${daysUntil(from) === 0 ? 'today' : `on ${formatDate(from, 'EEE, MMM d')}`}`;
    return `${runsOut[0].toUpperCase()}${runsOut.slice(1)}${from === lowest.date ? '' : ` and be lowest on ${formatDate(lowest.date, 'EEE, MMM d')}`}, after known bills and card payments.`;
  }
  if (today) return `Your balance in ${names}, after anything due today. Nothing planned takes it lower before ${formatDate(until, 'MMM d')}.`;
  return `Your lowest balance in ${names}, on ${formatDate(lowest.date, 'EEE, MMM d')}, after known bills and card payments.`;
}

/** Whether the money for everyday spending lasts through the bills already known. */
export function CoveredCard({ covered, currency }: { covered: Covered; currency: string }) {
  const { lowest, has_plans, until, balance_now } = covered;
  const short = lowest.balance < 0;
  return (
    <section aria-label="Are we covered?" className="card p-5 sm:p-6 grid md:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)] items-center gap-x-8 gap-y-4">
      <div className="min-w-0">
        {!has_plans ? (
          <span className="badge-neutral !text-[15px] !font-bold !px-3.5 !py-1.5">Nothing planned yet</span>
        ) : short ? (
          <span className="badge-danger !text-[15px] !font-bold gap-1.5 !px-3.5 !py-1.5"><AlertCircle aria-hidden="true" className="w-4 h-4" /> Short {daysUntil(shortFrom(covered)) === 0 ? 'today' : `from ${formatDate(shortFrom(covered), 'MMM d')}`}</span>
        ) : (
          <span className="badge-info !text-[15px] !font-bold gap-1.5 !px-3.5 !py-1.5"><Check aria-hidden="true" className="w-4 h-4" /> Covered through {formatDate(until, 'MMM d')}</span>
        )}
        {/* Rounded down, so it never promises money that isn't there. */}
        <p className="mt-3 text-[clamp(2.5rem,5vw,3.5rem)] leading-none font-extrabold tracking-tighter tabular-nums break-words">{formatWhole(Math.floor(has_plans ? lowest.balance : balance_now), currency)}</p>
        <p className="mt-3 text-[15px] leading-relaxed text-surface-500 dark:text-surface-400">
          {explain(covered)}{has_plans && " Everyday spending isn't included yet."}
        </p>
        {!has_plans && (
          <div className="flex flex-wrap gap-2 mt-4">
            <Link to="/bills?new=1" className="btn-soft"><CalendarPlus aria-hidden="true" className="w-4 h-4" /> Add a bill</Link>
            <Link to="/recurring?new=1" className="btn-soft">Add repeating payments</Link>
          </div>
        )}
      </div>
      <BalanceChart points={covered.points} lowest={lowest} now={balance_now} hasPlans={has_plans} currency={currency} />
    </section>
  );
}
