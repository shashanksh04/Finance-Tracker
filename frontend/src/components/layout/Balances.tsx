import { Link } from 'react-router-dom';
import { Banknote, CreditCard, HandCoins, Landmark, Plus, TrendingUp, Wallet, type LucideIcon } from 'lucide-react';
import type { Account } from '../../types';
import { formatCurrency } from '../../utils/format';

const icons: Record<Account['type'], LucideIcon> = {
  checking: Landmark, savings: Wallet, credit: CreditCard, investment: TrendingUp, cash: Banknote, loan: HandCoins, other: Wallet,
};
const SHOWN = 5;

/** Account balances in the sidebar. Different currencies are never added together. */
export function Balances({ accounts }: { accounts: Account[] | null }) {
  if (!accounts) return null;
  const cents = new Map<string, number>();
  for (const a of accounts) cents.set(a.currency, (cents.get(a.currency) || 0) + Math.round(Number(a.balance) * 100));
  const row = 'flex justify-between gap-3 px-3.5 text-[15px]';
  return (
    <section aria-label="Balances">
      {accounts.length > 0 && (
        <div className={`${row} pb-1.5`}>
          <span className="font-semibold text-surface-500 dark:text-surface-400">Balances</span>
          <span className="text-right font-bold tabular-nums">
            {[...cents].map(([currency, total]) => <span key={currency} className="block">{formatCurrency(total / 100, currency)}</span>)}
          </span>
        </div>
      )}
      {accounts.slice(0, SHOWN).map((a) => {
        const Icon = icons[a.type] || Wallet;
        return (
          <Link key={a.id} to="/accounts" className={`${row} items-center min-h-[36px] rounded-xl hover:bg-white/70 dark:hover:bg-surface-800`}>
            <span className="flex items-center gap-2.5 min-w-0">
              <Icon aria-hidden="true" className="w-4 h-4 flex-shrink-0 text-surface-500 dark:text-surface-400" />
              <span className="truncate">{a.name}</span>
            </span>
            <span className="tabular-nums text-surface-500 dark:text-surface-400">{formatCurrency(Number(a.balance), a.currency)}</span>
          </Link>
        );
      })}
      <Link to="/accounts" className="flex items-center gap-2.5 min-h-[44px] px-3.5 text-[15px] font-semibold text-primary-700 dark:text-primary-300">
        {accounts.length > SHOWN ? `See all ${accounts.length} accounts` : accounts.length ? 'Manage accounts' : <><Plus aria-hidden="true" className="w-4 h-4" /> Add an account</>}
      </Link>
    </section>
  );
}
