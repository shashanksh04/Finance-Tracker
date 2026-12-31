import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Check, CreditCard, HelpCircle, PieChart } from 'lucide-react';
import type { HomeData } from '../../types';
import { daysUntil, formatCurrency, formatDay } from '../../utils/format';
import { CategoryIcon } from '../CategoryIcon';

const SHOWN = 4;

function Item({ icon, title, note, children }: { icon: ReactNode; title: string; note: string; children: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      {icon}
      <span className="flex-1 min-w-0">
        <span className="block font-semibold break-words">{title}</span>
        <span className="block text-sm text-surface-500 dark:text-surface-400">{note}</span>
      </span>
      {children}
    </li>
  );
}

/** The few things that need the person, most pressing first. */
export function ReviewCard({ home, onPayCard, onPayBill }: { home: HomeData; onPayCard: (accountId: string) => void; onPayBill: (bill: HomeData['review']['bills'][number]) => void }) {
  const { bills, cards, budgets, uncategorized } = home.review;
  const money = (n: number) => formatCurrency(n, home.currency);
  const count = bills.length + cards.length + budgets.length + (uncategorized ? 1 : 0);

  const items = [
    ...bills.map((b) => (
      <Item key={b.id} icon={<CategoryIcon icon={AlertCircle} color="#D1442B" />} title={`${b.name} is overdue`} note={`${money(b.amount)} since ${formatDay(b.due_date)}`}>
        <button type="button" onClick={() => onPayBill(b)} aria-label={`Mark ${b.name} as paid`}
          className="btn-soft !bg-red-50 dark:!bg-red-900/30 !text-red-600 dark:!text-red-400">Mark paid</button>
      </Item>
    )),
    ...cards.map((c) => (
      <Item key={c.account_id} icon={<CategoryIcon icon={CreditCard} color="#E5569A" />} title={`${c.name} payment ${daysUntil(c.due_date) < 0 ? 'is late' : 'is due'}`}
        note={`${money(c.amount)}, ${daysUntil(c.due_date) < 0 ? 'since ' : ''}${formatDay(c.due_date)}`}>
        <button type="button" onClick={() => onPayCard(c.account_id)} aria-label={`Pay ${c.name}`} className="btn-soft">Pay</button>
      </Item>
    )),
    ...budgets.map((b) => (
      <Item key={b.id} icon={<CategoryIcon icon={b.icon || PieChart} color="#EFA22F" />} title={`${b.name} ${b.left < 0 ? 'over budget' : b.left < 0.01 ? 'used up' : 'nearly used'}`}
        note={b.left < 0 ? `${money(-b.left)} over ${money(b.limit)}` : `${money(b.left)} left of ${money(b.limit)}`}>
        <Link to="/budgets" aria-label={`View ${b.name} budget`} className="btn-soft">View</Link>
      </Item>
    )),
    ...(uncategorized ? [
      <Item key="uncategorized" icon={<CategoryIcon icon={HelpCircle} color="#7A5AF5" />} title={uncategorized === 1 ? '1 needs a category' : `${uncategorized.toLocaleString()} need a category`} note="So budgets and totals are right">
        <Link to="/transactions?view=review" aria-label="Review transactions without a category" className="btn-soft">Review</Link>
      </Item>,
    ] : []),
  ];

  return (
    <section aria-labelledby="review-title" className="card p-5 sm:p-6">
      <h2 id="review-title" className="card-title flex items-baseline gap-2 min-h-[44px] pt-2">To review {count > 0 && <span className="text-sm font-medium tracking-normal text-surface-500 dark:text-surface-400">{count}</span>}</h2>
      {count === 0 ? (
        <p className="flex items-center gap-3 py-2.5 text-[15px] text-surface-500 dark:text-surface-400"><CategoryIcon icon={Check} color="#17B47E" /> You're all caught up.</p>
      ) : (
        <ul className="divide-y divide-surface-200 dark:divide-surface-700">
          {items.slice(0, SHOWN)}
          {items.length > SHOWN && (
            <li>
              <details className="group">
                <summary className="text-link cursor-pointer list-none group-open:hidden">Show {items.length - SHOWN} more</summary>
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">{items.slice(SHOWN)}</ul>
              </details>
            </li>
          )}
        </ul>
      )}
    </section>
  );
}
