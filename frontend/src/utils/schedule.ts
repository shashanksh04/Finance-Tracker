import type { RecurringTransaction } from '../types';

const UNITS: Record<RecurringTransaction['frequency'], [number, 'day' | 'week' | 'month' | 'year']> = {
  daily: [1, 'day'], weekly: [1, 'week'], biweekly: [2, 'week'], monthly: [1, 'month'], quarterly: [3, 'month'], yearly: [1, 'year'],
};

/** "Monthly", "Every 2 weeks". */
export function repeatText(frequency: RecurringTransaction['frequency'], interval = 1): string {
  const [size, unit] = UNITS[frequency];
  const count = size * (interval || 1);
  if (count === 1) return { day: 'Daily', week: 'Weekly', month: 'Monthly', year: 'Yearly' }[unit];
  return `Every ${count} ${unit}s`;
}

const PER_MONTH = { day: 365 / 12, week: 365 / 84, month: 1, year: 1 / 12 };

/** What something that repeats comes to in an average month. */
export function perMonth(amount: number, frequency: RecurringTransaction['frequency'], interval = 1): number {
  const [size, unit] = UNITS[frequency];
  return (amount * PER_MONTH[unit]) / (size * (interval || 1));
}
