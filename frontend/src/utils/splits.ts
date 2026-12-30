import { SplitShare } from '../types';

/** One row of the split form. The amount stays text while it is being typed. */
export interface SplitRow {
  category_id: string;
  amount: string;
  category_name?: string | null;
  category_icon?: string | null;
}

const cents = (n: number) => Math.round(n * 100);

/** What is still to be assigned out of `total`; negative when the rows add up to too much. */
export function leftToSplit(rows: SplitRow[], total: number): number {
  return (cents(total || 0) - rows.reduce((sum, r) => sum + cents(Number(r.amount) || 0), 0)) / 100;
}

/** The shares to save, or what is wrong. A single row left blank takes whatever is left. */
export function resolveSplit(rows: SplitRow[], total: number): { shares: SplitShare[] } | { error: string } {
  const left = leftToSplit(rows, total);
  const blank = rows.filter((r) => r.amount.trim() === '').length;
  if (blank > 1) return { error: 'Enter an amount for each category' };
  if (left < 0) return { error: 'The split adds up to more than the amount' };
  if (blank === 1 && left === 0) return { error: 'Nothing is left for the category without an amount' };
  if (blank === 0 && left > 0) return { error: 'The split adds up to less than the amount' };
  const shares = rows.map((r) => ({ category_id: r.category_id || null, amount: r.amount.trim() === '' ? left : Number(r.amount) }));
  if (shares.some((s) => !(s.amount > 0))) return { error: 'Each amount must be more than 0' };
  return { shares };
}

export function splitLabel(splits: { category_name?: string | null }[]): string {
  return splits.map((s) => s.category_name || 'Uncategorized').join(', ');
}
