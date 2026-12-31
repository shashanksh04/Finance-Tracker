import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import { Banknote, ChevronLeft, ChevronRight, Download, Plus, ScanLine, Search, ShoppingBag, Star } from 'lucide-react';
import toast from 'react-hot-toast';
import { CategoryIcon, TransactionIcon } from '../components/CategoryIcon';
import { ImportModal } from '../components/import/ImportModal';
import { ScanBill } from '../components/ScanBill';
import { TransactionDraft, TransactionModal } from '../components/TransactionModal';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { useWebSocket } from '../hooks/useWebSocket';
import { accountsApi, analysisApi, categoriesApi, toList, transactionsApi } from '../services/api';
import type { Account, Category, MonthSummary, PaginatedTransactions, Transaction } from '../types';
import { cn, daysUntil, formatCurrency, formatDate, formatDay, getErrorMessage, todayISO } from '../utils/format';
import { splitLabel } from '../utils/splits';
import { amountText, needsCategory } from '../utils/transactions';

const PAGE_SIZE = 20;
const VIEWS = [['all', 'All'], ['expense', 'Spending'], ['income', 'Income'], ['transfer', 'Transfers'], ['review', 'To review']] as const;
type View = (typeof VIEWS)[number][0];
const isView = (v: string | null): v is View => VIEWS.some(([key]) => key === v);

const title = (t: Transaction) => t.description || t.merchant || 'No description';
const accountText = (t: Transaction) => (t.type === 'transfer' ? `${t.account_name} → ${t.to_account_name || 'Unknown'}` : t.account_name);
const dayText = (date: string) => (daysUntil(date) > 0 ? `Planned, ${formatDay(date)}` : formatDay(date));

export function TransactionsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { key: visit } = useLocation();
  const [data, setData] = useState<PaginatedTransactions | null>(null);
  const [summary, setSummary] = useState<MonthSummary | null>(null);
  const [failed, setFailed] = useState(false);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountsLoaded, setAccountsLoaded] = useState(false);
  const [categories, setCategories] = useState<Category[]>([]);
  const [draft, setDraft] = useState<TransactionDraft | null>(null);
  const [importing, setImporting] = useState(false);
  const [typed, setTyped] = useState(searchParams.get('search') || '');
  const [filters, setFilters] = useState(() => {
    const view = searchParams.get('view');
    return { search: searchParams.get('search') || '', view: (isView(view) ? view : 'all') as View, account_id: '', page: 1 };
  });
  const request = useRef(0);
  const listTop = useRef<HTMLDivElement>(null);
  const views = useRef<HTMLDivElement>(null);
  const filter = (values: Partial<typeof filters>) => setFilters((f) => ({ ...f, page: 1, ...values }));

  const load = useCallback(async () => {
    const mine = ++request.current;
    const { search, view, account_id, page } = filters;
    try {
      const [list, month] = await Promise.all([
        transactionsApi.getAll({
          page, page_size: PAGE_SIZE,
          ...(search && { search }), ...(account_id && { account_id }),
          ...(view === 'review' ? { uncategorized: true } : view !== 'all' && { type: view }),
        }),
        analysisApi.getMonthSummary(),
      ]);
      // A slower answer to an older search must not replace a newer one.
      if (mine !== request.current) return;
      // The last item on the last page may just have been deleted or sorted.
      if (page > 1 && page > list.data.total_pages) { setFilters((f) => ({ ...f, page: Math.max(1, list.data.total_pages) })); return; }
      setData(list.data);
      setSummary(month.data);
      setFailed(false);
    } catch { if (mine === request.current) setFailed(true); }
  }, [filters]);

  // On a phone the choices scroll sideways, so keep the chosen one in sight.
  useEffect(() => {
    const row = views.current;
    const chosen = row?.querySelector<HTMLElement>('[aria-pressed=true]');
    if (!row || !chosen) return;
    const [r, c] = [row.getBoundingClientRect(), chosen.getBoundingClientRect()];
    if (c.right > r.right) row.scrollLeft += c.right - r.right + 4;
    else if (c.left < r.left) row.scrollLeft -= r.left - c.left + 4;
  }, [filters.view, summary?.to_review]);

  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);

  const loadChoices = useCallback(() => {
    accountsApi.getAll().then(({ data }) => setAccounts(toList(data))).catch(() => {}).finally(() => setAccountsLoaded(true));
    categoriesApi.getAll().then(({ data }) => setCategories(toList(data))).catch(() => {});
  }, []);
  useEffect(loadChoices, [loadChoices]);
  useWebSocket({ dashboard_updated: () => { load(); loadChoices(); } });

  // Search once typing pauses.
  useEffect(() => {
    if (typed.trim() === filters.search) return;
    const timer = setTimeout(() => filter({ search: typed.trim() }), 250);
    return () => clearTimeout(timer);
  }, [typed]);

  // The search box in the top bar and links on Home can arrive while this page is open.
  useEffect(() => {
    const search = searchParams.get('search');
    const view = searchParams.get('view');
    if (search === null && !isView(view)) return;
    setTyped(search || '');
    setFilters({ search: search || '', view: isView(view) ? view : 'all', account_id: '', page: 1 });
  }, [visit]);

  // Add in the phone menu opens the form, once the accounts to choose from are here.
  useEffect(() => {
    if (!searchParams.has('new') || !accountsLoaded) return;
    setDraft('expense');
    setSearchParams((p) => { p.delete('new'); return p; }, { replace: true });
  }, [visit, accountsLoaded]);

  const categorize = async (t: Transaction, category: Category) => {
    try {
      await transactionsApi.update(t.id, { category_id: category.id });
      toast.success(`${title(t)} is now in ${category.name}`);
      load();
    } catch (err) { toast.error(getErrorMessage(err, 'Could not save the category')); }
  };

  const goTo = (page: number) => { setFilters((f) => ({ ...f, page })); listTop.current?.scrollIntoView({ block: 'start' }); };

  const filtered = !!(filters.search || filters.account_id || filters.view !== 'all');
  const clear = () => { setTyped(''); filter({ search: '', view: 'all', account_id: '' }); };
  const items = data?.items || [];
  const days = items.reduce<[string, Transaction[]][]>((groups, t) => {
    const last = groups[groups.length - 1];
    if (last?.[0] === t.date) last[1].push(t); else groups.push([t.date, [t]]);
    return groups;
  }, []);

  const category = (t: Transaction) => needsCategory(t)
    ? <CategoryPicker txn={t} categories={categories} onPick={(c) => categorize(t, c)} />
    : <CategoryName txn={t} />;

  return (
    <section className="page-container space-y-4 lg:space-y-5">
      <PageHeader title="Transactions" subtitle={formatDate(todayISO(), 'MMMM yyyy')}
        action={<>
          <button type="button" onClick={() => setImporting(true)} className="btn-secondary"><Download aria-hidden="true" className="w-4 h-4" /> Import</button>
          <ScanBill accounts={accounts} categories={categories} onSaved={load}>
            {(start, scanning) => <button type="button" onClick={start} disabled={scanning} className="btn-secondary"><ScanLine aria-hidden="true" className="w-4 h-4" /> {scanning ? 'Reading' : 'Scan a bill'}</button>}
          </ScanBill>
          <button type="button" onClick={() => setDraft('expense')} className="btn-primary hidden lg:inline-flex"><Plus aria-hidden="true" className="w-4 h-4" /> Add transaction</button>
        </>} />

      {summary && (
        <div>
          <dl className="grid grid-cols-3 gap-2 sm:gap-4 lg:gap-5">
            {([['Money in', summary.money_in, Banknote, '#17B47E'], ['Money out', summary.money_out, ShoppingBag, '#E5569A'],
              [summary.kept < 0 ? 'Overspent' : 'Kept', Math.abs(summary.kept), Star, '#7A5AF5']] as const).map(([label, value, icon, color]) => (
              <div key={label} className="card flex items-center gap-3.5 p-3.5 sm:p-4 min-w-0">
                <CategoryIcon icon={icon} color={color} className="hidden md:inline-flex w-12 h-12" />
                <div className="min-w-0">
                  <dt className="text-[13px] sm:text-[15px] text-surface-500 dark:text-surface-400">{label}</dt>
                  <dd className="text-[clamp(.95rem,4vw,1.5rem)] leading-tight font-extrabold tracking-tight tabular-nums break-words">{formatCurrency(value, summary.currency)}</dd>
                </div>
              </div>
            ))}
          </dl>
          {summary.other_currencies.length > 0 && <p className="mt-2 text-sm text-surface-500 dark:text-surface-400">Totals are for your {summary.currency} accounts. Money in {summary.other_currencies.join(' and ')} isn't added in.</p>}
        </div>
      )}

      <div ref={listTop} className="flex flex-wrap items-center gap-3 scroll-mt-4">
        <div className="relative flex-1 min-w-[min(100%,230px)]">
          <Search aria-hidden="true" className="absolute left-4 top-1/2 -translate-y-1/2 w-5 h-5 text-surface-500 dark:text-surface-400" />
          <input type="search" aria-label="Search transactions" placeholder="Search name, category or account" value={typed} onChange={(e) => setTyped(e.target.value)}
            className="input-field !rounded-full !pl-12 !bg-white dark:!bg-surface-900" />
        </div>
        {accounts.length > 1 && (
          <select aria-label="Account" value={filters.account_id} onChange={(e) => filter({ account_id: e.target.value })} className="select-field !rounded-full !w-auto max-w-full max-sm:!w-full !bg-white dark:!bg-surface-900">
            <option value="">All accounts</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        )}
        <div ref={views} role="group" aria-label="Show" className="seg">
          {VIEWS.map(([key, label]) => (
            <button key={key} type="button" aria-pressed={filters.view === key} onClick={() => filter({ view: key })} className={cn(filters.view === key ? 'seg-item-active' : 'seg-item', 'flex-shrink-0')}>
              {label}{key === 'review' && !!summary?.to_review && ` (${summary.to_review.toLocaleString()})`}
            </button>
          ))}
        </div>
      </div>

      {failed && !data ? <LoadFailed onRetry={load} /> : !data ? <LoadingSpinner /> : items.length === 0 ? (
        <div className="card px-6 py-14 text-center">
          <h2 className="card-title">{filters.view === 'review' && !filters.search ? "You're all caught up" : filtered ? 'Nothing matches' : 'No transactions yet'}</h2>
          <p className="mt-1 mb-5 text-[15px] text-surface-500 dark:text-surface-400">
            {filters.view === 'review' && !filters.search ? 'Every transaction here has a category.' : filtered ? 'Try another word, or show everything.' : 'Add your first one, or import a file from your bank.'}
          </p>
          {filtered ? <button type="button" onClick={clear} className="btn-secondary">Show all transactions</button>
            : <button type="button" onClick={() => setDraft('expense')} className="btn-primary"><Plus aria-hidden="true" className="w-4 h-4" /> Add transaction</button>}
        </div>
      ) : (
        <div className="card overflow-hidden">
          <table className="hidden md:table w-full table-fixed text-[15px]">
            <thead>
              <tr className="text-left text-sm text-surface-500 dark:text-surface-400 [&>th]:font-semibold [&>th]:py-3.5 [&>th]:px-3">
                <th className="!pl-5 w-[32%]">Name</th><th className="w-[23%]">Category</th><th className="w-[15%]">Date</th><th className="w-[15%]">Account</th><th className="!pr-5 w-[15%] !text-right">Amount</th>
              </tr>
            </thead>
            <tbody>
              {items.map((t) => {
                const amount = amountText(t, filters.account_id);
                return (
                  <tr key={t.id} onClick={() => setDraft(t)} className="border-t border-surface-200 dark:border-surface-700 cursor-pointer hover:bg-surface-50 dark:hover:bg-surface-800 [&>td]:py-2 [&>td]:px-3">
                    <td className="!pl-5">
                      <button type="button" onClick={(e) => { e.stopPropagation(); setDraft(t); }} title={title(t)} className="flex items-center gap-3 max-w-full min-h-[44px] text-left rounded-xl">
                        <TransactionIcon txn={t} />
                        <span className="min-w-0"><span className="block truncate font-semibold">{title(t)}</span>
                          {t.merchant && t.merchant !== title(t) && <span className="block truncate text-sm text-surface-500 dark:text-surface-400">{t.merchant}</span>}</span>
                      </button>
                    </td>
                    <td onClick={needsCategory(t) ? (e) => e.stopPropagation() : undefined}>{category(t)}</td>
                    <td className="text-surface-500 dark:text-surface-400">{dayText(t.date)}</td>
                    <td className="text-surface-500 dark:text-surface-400 break-words">{accountText(t)}</td>
                    <td className={cn('!pr-5 text-right font-semibold tabular-nums', amount.className)}>{amount.text}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <div className="md:hidden px-4 pb-2">
            {days.map(([day, list]) => (
              <section key={day} aria-label={dayText(day)}>
                <h2 className="pt-4 text-sm font-semibold text-surface-500 dark:text-surface-400">{dayText(day)}</h2>
                <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                  {list.map((t) => {
                    const amount = amountText(t, filters.account_id);
                    const note = needsCategory(t) ? t.account_name : t.type === 'transfer' ? accountText(t) : `${t.splits?.length ? `Split: ${splitLabel(t.splits)}` : t.category_name || 'No category'} · ${t.account_name}`;
                    return (
                      <li key={t.id} className="py-1">
                        <button type="button" onClick={() => setDraft(t)} className="w-full flex items-center gap-3 py-2 text-left rounded-xl">
                          <TransactionIcon txn={t} />
                          <span className="flex-1 min-w-0">
                            <span className="block font-semibold break-words line-clamp-2">{title(t)}</span>
                            <span className="block text-sm text-surface-500 dark:text-surface-400">{note}</span>
                          </span>
                          <span className={cn('font-semibold tabular-nums whitespace-nowrap', amount.className)}>{amount.text}</span>
                        </button>
                        {needsCategory(t) && <div className="pl-[54px] pb-2">{category(t)}</div>}
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </div>

          {data.total_pages > 1 && (
            <nav aria-label="Pages" className="flex items-center justify-between gap-3 px-5 py-2.5 border-t border-surface-200 dark:border-surface-700">
              <span className="text-sm text-surface-500 dark:text-surface-400">{(data.page - 1) * PAGE_SIZE + 1}–{(data.page - 1) * PAGE_SIZE + items.length} of {data.total.toLocaleString()}</span>
              <span className="flex gap-2">
                <button type="button" aria-label="Newer transactions" disabled={data.page === 1} onClick={() => goTo(data.page - 1)} className="btn-soft !px-3"><ChevronLeft aria-hidden="true" className="w-5 h-5" /></button>
                <button type="button" aria-label="Older transactions" disabled={data.page === data.total_pages} onClick={() => goTo(data.page + 1)} className="btn-soft !px-3"><ChevronRight aria-hidden="true" className="w-5 h-5" /></button>
              </span>
            </nav>
          )}
        </div>
      )}

      <TransactionModal draft={draft} accounts={accounts} categories={categories} onClose={() => setDraft(null)} onSaved={load} />
      {importing && <ImportModal onClose={() => { setImporting(false); load(); loadChoices(); }} />}
    </section>
  );
}

function CategoryName({ txn }: { txn: Transaction }) {
  const splits = txn.splits || [];
  const name = txn.type === 'transfer' ? 'Transfer' : splits.length ? `Split: ${splitLabel(splits)}` : txn.category_name || 'No category';
  const color = (splits.length ? splits[0].category_color : txn.category_color) || '#78847F';
  return (
    <span title={name} className="inline-flex items-center gap-2 max-w-full px-3 py-1 rounded-full text-sm font-semibold bg-surface-100 dark:bg-surface-800">
      <span aria-hidden="true" className="w-2.5 h-2.5 flex-shrink-0 rounded-full" style={{ backgroundColor: color }} />
      <span className="truncate">{name}</span>
    </span>
  );
}

/** Puts a transaction in a category straight from the list. */
function CategoryPicker({ txn, categories, onPick }: { txn: Transaction; categories: Category[]; onPick: (category: Category) => Promise<void> }) {
  const [saving, setSaving] = useState(false);
  const choices = categories.filter((c) => c.type === txn.type);
  return (
    <select aria-label={`Choose a category for ${title(txn)}`} value="" disabled={saving}
      onChange={async (e) => {
        const picked = choices.find((c) => c.id === e.target.value);
        if (!picked) return;
        setSaving(true);
        await onPick(picked);
        setSaving(false);
      }}
      className="appearance-none cursor-pointer max-w-full min-h-[44px] px-4 rounded-full border-0 text-sm font-semibold bg-primary-50 dark:bg-primary-900 text-primary-700 dark:text-primary-300 hover:bg-primary-100 dark:hover:bg-primary-800 disabled:opacity-50">
      <option value="">Choose a category</option>
      {choices.map((c) => <option key={c.id} value={c.id}>{c.icon || ''} {c.name}</option>)}
    </select>
  );
}
