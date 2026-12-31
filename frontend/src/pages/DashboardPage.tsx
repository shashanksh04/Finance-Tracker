import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, CreditCard, Download, Plus, ScanLine, type LucideIcon } from 'lucide-react';
import { CategoryIcon, TransactionIcon } from '../components/CategoryIcon';
import { CoveredCard } from '../components/home/CoveredCard';
import { ReviewCard } from '../components/home/ReviewCard';
import { BudgetsCard, HomeCard, MonthsCard, SpendingCard } from '../components/home/SpendingCards';
import { ImportModal } from '../components/import/ImportModal';
import { PayAccountModal } from '../components/PayAccountModal';
import { PayBillModal } from '../components/PayBillModal';
import { PlanIcon } from '../components/PlanIcon';
import { ScanBill } from '../components/ScanBill';
import { TransactionDraft, TransactionModal } from '../components/TransactionModal';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { Modal } from '../components/ui/Modal';
import { PageHeader } from '../components/ui/PageHeader';
import { useWebSocket } from '../hooks/useWebSocket';
import { accountsApi, analysisApi, categoriesApi, toList } from '../services/api';
import { useAuthStore } from '../store/authStore';
import type { Account, Category, HomeData } from '../types';
import { formatCurrency, formatDay, todayISO, formatDate } from '../utils/format';
import { amountText, needsCategory } from '../utils/transactions';

function greeting(name = ''): string {
  const hour = new Date().getHours();
  const first = name.trim().split(/\s+/)[0];
  return `Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}${first ? `, ${first}` : ''}`;
}

function QuickAction({ icon, color, label, onClick, disabled }: { icon: LucideIcon; color: string; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled}
      className="flex flex-col sm:flex-row items-center gap-1.5 sm:gap-3 min-w-0 py-1 sm:px-4 sm:py-3 sm:rounded-[20px] sm:bg-white sm:dark:bg-surface-900 sm:shadow-soft sm:dark:shadow-soft-dark sm:hover:bg-surface-100 sm:dark:hover:bg-surface-800 text-[13px] sm:text-base font-semibold text-center sm:text-left transition-colors disabled:opacity-60">
      <span className="rounded-full bg-white dark:bg-surface-900 shadow-soft dark:shadow-soft-dark sm:shadow-none sm:!bg-transparent"><CategoryIcon icon={icon} color={color} className="w-[54px] h-[54px] sm:w-[42px] sm:h-[42px]" /></span>
      {label}
    </button>
  );
}

export function DashboardPage() {
  const navigate = useNavigate();
  const name = useAuthStore((s) => s.user?.full_name);
  const [home, setHome] = useState<HomeData | null>(null);
  const [failed, setFailed] = useState(false);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [draft, setDraft] = useState<TransactionDraft | null>(null);
  const [paying, setPaying] = useState<Account | null>(null);
  const [payingBill, setPayingBill] = useState<HomeData['review']['bills'][number] | null>(null);
  const [choosingCard, setChoosingCard] = useState(false);
  const [importing, setImporting] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    const mine = ++request.current;
    try {
      const [homeData, accountData, categoryData] = await Promise.all([analysisApi.getHome(), accountsApi.getAll(), categoriesApi.getAll()]);
      if (mine !== request.current) return;
      setHome(homeData.data);
      setAccounts(toList(accountData.data));
      setCategories(toList(categoryData.data));
      setFailed(false);
    } catch { if (mine === request.current) setFailed(true); }
  }, []);

  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);
  useWebSocket({ dashboard_updated: load });

  if (!home) return <section className="page-container">{failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner size="lg" />}</section>;

  const cards = accounts.filter((a) => a.type === 'credit' || a.type === 'loan');
  const pay = (id: string) => setPaying(accounts.find((a) => a.id === id) || null);

  const quickActions = (
    <div className="grid grid-cols-4 sm:grid-cols-2 xl:grid-cols-4 gap-1.5 sm:gap-4">
      <ScanBill accounts={accounts} categories={categories} onSaved={load}>
        {(start, scanning) => <QuickAction icon={ScanLine} color="#7A5AF5" label={scanning ? 'Reading' : 'Scan a bill'} onClick={start} disabled={scanning} />}
      </ScanBill>
      <QuickAction icon={ArrowLeftRight} color="#2B8CDE" label="Move money" onClick={() => setDraft('transfer')} />
      <QuickAction icon={CreditCard} color="#E5569A" label="Pay a card" onClick={() => (cards.length === 1 ? setPaying(cards[0]) : setChoosingCard(true))} />
      <QuickAction icon={Download} color="#EFA22F" label="Import" onClick={() => setImporting(true)} />
    </div>
  );

  return (
    <section className="page-container space-y-4 lg:space-y-5">
      <PageHeader title={greeting(name)} subtitle={formatDate(todayISO(), 'EEEE, MMMM d')}
        action={accounts.length > 0 && <button type="button" onClick={() => setDraft('expense')} className="btn-primary hidden lg:inline-flex"><Plus aria-hidden="true" className="w-4 h-4" /> Add transaction</button>} />

      {accounts.length === 0 ? (
        <div className="card p-6 sm:p-8">
          <h2 className="text-2xl font-extrabold tracking-tight">Let's set up your money</h2>
          <p className="mt-1.5 max-w-xl text-[15px] text-surface-500 dark:text-surface-400">Three steps, and Home can tell you whether your bills are covered.</p>
          <ol className="mt-5 space-y-4">
            {[
              ['Add your accounts', 'Checking, savings and cards, with what is in them today.'],
              ['Bring in your transactions', "Import a file from your bank, or add them as you go."],
              ['Add bills and paychecks', 'So you can see your lowest balance before it happens.'],
            ].map(([title, note], i) => (
              <li key={title} className="flex gap-3.5">
                <span className="w-9 h-9 flex-shrink-0 rounded-full bg-primary-50 dark:bg-primary-900 text-primary-700 dark:text-primary-300 font-bold flex items-center justify-center">{i + 1}</span>
                <span><b className="block">{title}</b><span className="text-[15px] text-surface-500 dark:text-surface-400">{note}</span></span>
              </li>
            ))}
          </ol>
          <Link to="/accounts?new=1" className="btn-primary mt-6"><Plus aria-hidden="true" className="w-4 h-4" /> Add your first account</Link>
        </div>
      ) : (
        <>
          <div className="grid gap-4 lg:gap-5 xl:grid-cols-[minmax(0,1.85fr)_minmax(0,1fr)]">
            {home.covered ? <CoveredCard covered={home.covered} currency={home.currency} /> : (
              <section className="card p-5 sm:p-6">
                <h2 className="card-title">Are you covered?</h2>
                <p className="mt-1 mb-4 text-[15px] text-surface-500 dark:text-surface-400">Add a checking, savings or cash account to see if your money lasts through the bills ahead.</p>
                <Link to="/accounts?new=1" className="btn-soft">Add an account</Link>
              </section>
            )}
            {/* On smaller screens the shortcuts come before the list. */}
            <div className="xl:order-last xl:col-span-2">{quickActions}</div>
            <ReviewCard home={home} onPayCard={pay} onPayBill={setPayingBill} />
          </div>

          {home.other_currencies.length > 0 && (
            <p className="text-sm text-surface-500 dark:text-surface-400">Totals on this page are for your {home.currency} accounts. Money in {home.other_currencies.join(' and ')} isn't added in.</p>
          )}

          <div className="grid gap-4 lg:gap-5 md:grid-cols-2 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,.85fr)]">
            <SpendingCard home={home} />
            <MonthsCard home={home} />
            <BudgetsCard home={home} className="max-md:order-first md:col-span-2 xl:col-span-1" />
          </div>

          <div className="grid gap-4 lg:gap-5 md:grid-cols-2">
            <HomeCard title="Coming up" to="/bills" linkText="See all">
              {home.upcoming.length === 0 ? <p className="py-3 text-[15px] text-surface-500 dark:text-surface-400">Nothing planned for the next 30 days.</p> : (
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {home.upcoming.map((e, i) => {
                    return <Row key={i} icon={<PlanIcon kind={e.kind} name={e.name} />} title={e.name} note={formatDay(e.date)}
                      amount={`${e.amount > 0 ? '+' : '−'}${formatCurrency(Math.abs(e.amount), home.currency)}`} className={e.amount > 0 ? 'text-emerald-600 dark:text-emerald-400' : ''} />;
                  })}
                </ul>
              )}
            </HomeCard>
            <HomeCard title="Recent transactions" to="/transactions" linkText="See all">
              {home.recent.length === 0 ? <p className="py-3 text-[15px] text-surface-500 dark:text-surface-400">No transactions yet. Add one, or import a file from your bank.</p> : (
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {home.recent.map((t) => {
                    const amount = amountText(t);
                    const kind = t.type === 'transfer' ? 'Transfer' : needsCategory(t) ? 'Needs a category' : t.splits?.length ? 'Split' : t.category_name;
                    return <Row key={t.id} icon={<TransactionIcon txn={t} />} title={t.description || t.merchant || 'No description'} note={`${kind} · ${formatDay(t.date)}`}
                      amount={amount.text} className={amount.className} onClick={() => setDraft(t)} />;
                  })}
                </ul>
              )}
            </HomeCard>
          </div>
        </>
      )}

      <TransactionModal draft={draft} accounts={accounts} categories={categories} onClose={() => setDraft(null)} onSaved={load} />
      <PayAccountModal account={paying} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); load(); }} />
      <PayBillModal bill={payingBill} accounts={accounts} onClose={() => setPayingBill(null)} onPaid={() => { setPayingBill(null); load(); }} />
      <Modal isOpen={choosingCard} onClose={() => setChoosingCard(false)} title="Pay a card">
        {cards.length === 0 ? (
          <div className="space-y-4">
            <p className="text-[15px] text-surface-600 dark:text-surface-400">You have no cards or loans here yet. Add one as an account, with what you owe as a negative balance.</p>
            <button type="button" onClick={() => navigate('/accounts?new=1')} className="btn-primary">Add a card</button>
          </div>
        ) : (
          <ul className="divide-y divide-surface-200 dark:divide-surface-700">
            {cards.map((c) => <Row key={c.id} icon={<CategoryIcon icon={CreditCard} color="#E5569A" />} title={c.name} note={c.balance < 0 ? 'You owe' : 'Nothing owed'}
              amount={formatCurrency(Math.abs(c.balance), c.currency)} onClick={() => { setChoosingCard(false); setPaying(c); }} />)}
          </ul>
        )}
      </Modal>
      {importing && <ImportModal onClose={() => { setImporting(false); load(); }} />}
    </section>
  );
}

function Row({ icon, title, note, amount, className = '', onClick }: { icon: React.ReactNode; title: string; note: string; amount: string; className?: string; onClick?: () => void }) {
  const content = (
    <>
      {icon}
      <span className="flex-1 min-w-0">
        <span className="block truncate font-semibold">{title}</span>
        <span className="block truncate text-sm text-surface-500 dark:text-surface-400">{note}</span>
      </span>
      <span className={`font-semibold tabular-nums whitespace-nowrap ${className}`}>{amount}</span>
    </>
  );
  return <li>{onClick ? <button type="button" onClick={onClick} className="w-full flex items-center gap-3 py-2.5 text-left rounded-xl hover:bg-surface-50 dark:hover:bg-surface-800">{content}</button> : <span className="flex items-center gap-3 py-2.5">{content}</span>}</li>;
}
