import { Transaction } from '../types';
import { formatCurrency } from './format';

type AmountInfo = Pick<Transaction, 'type' | 'amount'> & { to_account_id?: string | null; currency?: string | null };

/**
 * A transaction's amount as shown in lists. A transfer is neither income nor
 * spending, so it is neutral, and only has a direction when looking at one of
 * its two accounts.
 */
export function amountText(txn: AmountInfo, viewingAccountId?: string): { text: string; className: string } {
  const money = formatCurrency(txn.amount, txn.currency || undefined);
  if (txn.type === 'income') return { text: `+${money}`, className: 'text-emerald-600 dark:text-emerald-400' };
  if (txn.type === 'expense') return { text: `−${money}`, className: 'text-surface-900 dark:text-surface-100' };
  const sign = !viewingAccountId ? '' : viewingAccountId === txn.to_account_id ? '+' : '−';
  return { text: `${sign}${money}`, className: 'text-surface-500 dark:text-surface-400' };
}

/** Income or spending nobody has put in a category yet. */
export const needsCategory = (t: Transaction) => t.type !== 'transfer' && !t.category_id && !t.splits?.length;
