import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { PlanIcon } from '../components/PlanIcon';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { usePlanDialogs } from '../hooks/usePlanDialogs';
import { useWebSocket } from '../hooks/useWebSocket';
import { accountsApi, recurringApi, toList } from '../services/api';
import type { Account, RecurringTransaction } from '../types';
import { cn, formatDayInText } from '../utils/format';
import { repeatText } from '../utils/schedule';
import { amountText } from '../utils/transactions';

/** Paychecks, payments and transfers that repeat. */
export function RecurringPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [items, setItems] = useState<RecurringTransaction[] | null>(null);
  const [accounts, setAccounts] = useState<Record<string, Account>>({});
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      const [list, accountData] = await Promise.all([recurringApi.getAll(), accountsApi.getAll()]);
      setAccounts(Object.fromEntries((toList(accountData.data) as Account[]).map((a) => [a.id, a])));
      setItems((toList(list.data) as RecurringTransaction[]).sort((a, b) => Number(b.is_active) - Number(a.is_active)));
      setFailed(false);
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useWebSocket({ dashboard_updated: load });
  const { open, dialogs } = usePlanDialogs(load);

  useEffect(() => {
    if (!searchParams.has('new')) return;
    open('recurring');
    setSearchParams((p) => { p.delete('new'); return p; }, { replace: true });
  }, [searchParams]);

  return (
    <section className="page-container">
      <PageHeader title="Repeating" subtitle="Paychecks, payments and transfers that come back"
        action={<button type="button" onClick={() => open('recurring')} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> Add repeating</button>} />
      {!items ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : items.length === 0 ? (
        <div className="card px-6 py-14 text-center">
          <h2 className="card-title">Nothing repeats yet</h2>
          <p className="mt-1 mb-5 text-[15px] text-surface-500 dark:text-surface-400">Add your paycheck, rent or subscriptions once. They go into Transactions on each date.</p>
          <button type="button" onClick={() => open('recurring')} className="btn-primary">Add repeating</button>
        </div>
      ) : (
        <ul className="card px-4 sm:px-6 py-2 divide-y divide-surface-200 dark:divide-surface-700">
          {items.map((item) => {
            const amount = amountText({ ...item, currency: accounts[item.account_id]?.currency });
            const isCard = item.type === 'transfer' && accounts[item.to_account_id || '']?.type === 'credit';
            const route = item.type === 'transfer' ? `${item.account_name} → ${item.to_account_name || 'Unknown'}` : item.account_name;
            return (
              <li key={item.id}>
                <button type="button" onClick={() => open('recurring', item.id)} className="w-full flex items-center gap-3 py-3 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800">
                  <span className={cn(!item.is_active && 'opacity-50')}><PlanIcon kind={isCard ? 'card' : item.type} name={item.description} /></span>
                  <span className="flex-1 min-w-0">
                    <span className="block font-semibold break-words line-clamp-2">{item.description}{!item.is_active && <span className="badge-neutral ml-2">Paused</span>}</span>
                    <span className="block text-sm text-surface-500 dark:text-surface-400">
                      {repeatText(item.frequency, item.interval_value)}{item.is_active && `, next ${formatDayInText(item.next_date)}`} · {route}
                    </span>
                  </span>
                  <span className="text-right whitespace-nowrap">
                    {item.pays_amount_due && !item.amount ? <span className="text-sm text-surface-500 dark:text-surface-400">Amount due</span>
                      : <span className={cn('font-semibold tabular-nums', item.is_active ? amount.className : 'text-surface-500 dark:text-surface-400')}>{amount.text}</span>}
                    {item.pays_amount_due && item.amount > 0 && <span className="block text-sm text-surface-500 dark:text-surface-400">due now</span>}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {dialogs}
    </section>
  );
}
