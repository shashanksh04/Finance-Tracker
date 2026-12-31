import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Banknote, CreditCard, HandCoins, Landmark, Plus, TrendingDown, TrendingUp, Wallet, type LucideIcon } from 'lucide-react';
import { AccountModal } from '../components/AccountModal';
import { CardPanel, StatementModal } from '../components/CardStatement';
import { CategoryIcon } from '../components/CategoryIcon';
import { PayAccountModal } from '../components/PayAccountModal';
import { TransactionModal } from '../components/TransactionModal';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { useWebSocket } from '../hooks/useWebSocket';
import { accountsApi, analysisApi, categoriesApi, toList } from '../services/api';
import type { Account, Category, UpcomingData } from '../types';
import { cn, formatCurrency, formatDate, mainCurrency } from '../utils/format';

const LOOKS: Record<Account['type'], [string, LucideIcon, string]> = {
  checking: ['Checking', Landmark, '#2B8CDE'], savings: ['Savings', Wallet, '#17B47E'], cash: ['Cash', Banknote, '#17B47E'],
  credit: ['Credit card', CreditCard, '#E5569A'], loan: ['Loan', HandCoins, '#E5569A'], investment: ['Investment', TrendingUp, '#7A5AF5'], other: ['Other', Wallet, '#78847F'],
};
const GROUPS: [string, Account['type'][]][] = [['Cash and bank', ['checking', 'savings', 'cash']], ['Cards', ['credit']], ['Loans', ['loan']], ['Investments and other', ['investment', 'other']]];
const sum = (amounts: number[]) => Math.round(amounts.reduce((total, n) => total + n, 0) * 100) / 100;

/** What there is and what is owed, one currency at a time. */
export function AccountsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [ahead, setAhead] = useState<UpcomingData | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<Account | 'new' | null>(null);
  const [paying, setPaying] = useState<Account | null>(null);
  const [statement, setStatement] = useState<Account | null>(null);
  const [movingFrom, setMovingFrom] = useState<Account | null>(null);

  const load = useCallback(async () => {
    // Only adds notes to the accounts, so the page works without it.
    analysisApi.getUpcoming().then(({ data }) => setAhead(data)).catch(() => {});
    categoriesApi.getAll().then(({ data }) => setCategories(toList(data))).catch(() => {});
    try {
      const { data } = await accountsApi.getAll();
      setAccounts(toList(data));
      setFailed(false);
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useWebSocket({ dashboard_updated: load });

  useEffect(() => {
    if (!searchParams.has('new')) return;
    setEditing('new');
    setSearchParams((p) => { p.delete('new'); return p; }, { replace: true });
  }, [searchParams]);

  const all = accounts || [];
  const currency = mainCurrency(all);
  const main = all.filter((a) => a.currency === currency);
  const others = all.filter((a) => a.currency !== currency);
  const isDebt = (a: Account) => (a.type === 'credit' || a.type === 'loan') && a.balance < 0;
  const have = sum(main.filter((a) => !isDebt(a)).map((a) => a.balance));
  const owe = sum(main.filter(isDebt).map((a) => -a.balance));
  const net = sum([have, -owe]);

  const noteFor = (a: Account) => {
    const only = ahead?.account_names.length === 1 && ahead.currency === a.currency && ahead.account_names[0] === a.name && a.type === 'checking';
    if (only && ahead?.lowest && ahead.items.length) return `Lowest by ${formatDate(ahead.until, 'MMM d')}: ${formatCurrency(ahead.lowest.balance, a.currency)}`;
    return LOOKS[a.type][0];
  };
  const canMove = (a: Account) => all.filter((b) => b.currency === a.currency).length > 1;
  const plannedFor = (a: Account) => ahead?.items.find((i) => i.kind === 'transfer' && i.to_account_id === a.id && (!a.statement || i.date <= a.statement.due_date));

  const tile = (a: Account) => {
    const [, icon, color] = LOOKS[a.type];
    const debt = a.type === 'credit' || a.type === 'loan';
    return (
      <article key={a.id} aria-label={a.name} className="card p-5 sm:p-6 min-w-0">
        <div className="flex items-center gap-3">
          <CategoryIcon icon={icon} color={color} />
          <div className="min-w-0"><h3 className="font-bold break-words">{a.name}</h3><p className="text-sm text-surface-500 dark:text-surface-400">{debt && a.balance < 0 ? `${LOOKS[a.type][0]}, you owe` : noteFor(a)}</p></div>
        </div>
        <p className={cn('mt-3 text-[clamp(1.6rem,7vw,2.1rem)] leading-tight font-extrabold tracking-tighter tabular-nums break-words', !debt && a.balance < 0 && 'text-red-600 dark:text-red-400')}>{formatCurrency(debt && a.balance < 0 ? -a.balance : a.balance, a.currency)}</p>
        <div className="flex flex-wrap gap-2 mt-4">
          {debt ? a.balance < 0 && <button type="button" onClick={() => setPaying(a)} className="btn-primary">Pay</button>
            : canMove(a) && <button type="button" onClick={() => setMovingFrom(a)} className="btn-soft">Move money</button>}
          <button type="button" onClick={() => setEditing(a)} aria-label={`Edit ${a.name}`} className="btn-soft">Edit</button>
        </div>
      </article>
    );
  };

  return (
    <section className="page-container">
      <PageHeader title="Accounts" subtitle={all.length ? `${all.length} ${all.length === 1 ? 'account' : 'accounts'}` : 'Your bank accounts, cards and loans'}
        action={all.length > 0 && <button type="button" onClick={() => setEditing('new')} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> Add account</button>} />

      {!accounts ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : all.length === 0 ? (
        <div className="card px-6 py-14 text-center">
          <h2 className="card-title">Add your first account</h2>
          <p className="mt-1 mb-5 text-[15px] text-surface-500 dark:text-surface-400">Start with your checking account and what's in it today. Then add savings and cards.</p>
          <button type="button" onClick={() => setEditing('new')} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> Add account</button>
        </div>
      ) : (
        <div className="space-y-6">
          <dl className="grid grid-cols-2 sm:grid-cols-3 gap-2 sm:gap-4 lg:gap-5">
            {([['You have', have, Landmark, '#17B47E'], ['You owe', owe, CreditCard, '#E5569A'], [`Net total in ${currency}`, net, net < 0 ? TrendingDown : TrendingUp, '#7A5AF5']] as const).map(([label, value, icon, color], i) => (
              <div key={label} className={cn('card flex items-center gap-3.5 p-4 min-w-0', i === 2 && 'max-sm:col-span-2 max-sm:order-first')}>
                <CategoryIcon icon={icon} color={color} className="hidden md:inline-flex w-12 h-12" />
                <div className="min-w-0">
                  <dt className="text-[15px] text-surface-500 dark:text-surface-400">{label}</dt>
                  <dd className={cn('leading-tight font-extrabold tracking-tight tabular-nums break-words sm:text-2xl', i === 2 ? 'text-3xl' : 'text-lg')}>{formatCurrency(value, currency)}</dd>
                </div>
              </div>
            ))}
          </dl>

          {GROUPS.map(([title, types]) => {
            const group = main.filter((a) => types.includes(a.type));
            if (!group.length) return null;
            return (
              <section key={title} aria-label={title}>
                <h2 className="card-title mb-3">{title}</h2>
                <div className={title === 'Cards' ? 'space-y-4' : 'grid gap-4 lg:gap-5 md:grid-cols-2'}>
                  {group.map((a) => (title === 'Cards'
                    ? <CardPanel key={a.id} account={a} planned={plannedFor(a)} onPay={() => setPaying(a)} onEdit={() => setEditing(a)} onStatement={() => setStatement(a)} /> : tile(a)))}
                </div>
              </section>
            );
          })}

          {others.length > 0 && (
            <section aria-labelledby="other-currencies">
              <h2 id="other-currencies" className="card-title">Other currencies</h2>
              <p className="mt-0.5 mb-3 text-sm text-surface-500 dark:text-surface-400">Not added to your {currency} total.</p>
              <div className="grid gap-4 lg:gap-5 md:grid-cols-2">
                {others.map((a) => (a.type === 'credit' ? <div key={a.id} className="md:col-span-2"><CardPanel account={a} onPay={() => setPaying(a)} onEdit={() => setEditing(a)} onStatement={() => setStatement(a)} /></div> : tile(a)))}
              </div>
            </section>
          )}
        </div>
      )}

      <AccountModal account={editing} onClose={() => setEditing(null)} onSaved={load} />
      <PayAccountModal account={paying} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); load(); }} />
      <StatementModal account={statement} onClose={() => setStatement(null)} onSaved={() => { setStatement(null); load(); }} />
      <TransactionModal draft={movingFrom && 'transfer'} accountId={movingFrom?.id} accounts={all} categories={categories} onClose={() => setMovingFrom(null)} onSaved={load} />
    </section>
  );
}
