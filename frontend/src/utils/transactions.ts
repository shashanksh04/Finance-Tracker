import { Transaction } from '../types';

type AmountInfo = Pick<Transaction, 'type'> & { to_account_id?: string | null; account_id?: string };

/**
 * Sign and colour for a transaction's amount. A transfer is neither income nor
 * spending, so it is neutral, and only has a direction when looking at one of
 * its two accounts.
 */
export function amountStyle(txn: AmountInfo, viewingAccountId?: string): { sign: string; className: string } {
  if (txn.type === 'income') return { sign: '+', className: 'text-emerald-600 dark:text-emerald-400' };
  if (txn.type === 'expense') return { sign: '-', className: 'text-red-600 dark:text-red-400' };
  const sign = !viewingAccountId ? '' : viewingAccountId === txn.to_account_id ? '+' : '-';
  return { sign, className: 'text-surface-600 dark:text-surface-300' };
}
