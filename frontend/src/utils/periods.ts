import { addMonths, format, getQuarter, parseISO } from 'date-fns';
import type { InsightsPeriod } from '../types';

const MONTHS: Record<InsightsPeriod, number> = { monthly: 1, quarterly: 3, yearly: 12 };

/** The first day of the period `by` steps away from the one starting on `start`. */
export const movePeriod = (period: InsightsPeriod, start: string, by: number) => format(addMonths(parseISO(start), MONTHS[period] * by), 'yyyy-MM-dd');

/** "December", "Q4", "2026"; with the year, "December 2026" and "Q4 2026". */
export function periodName(period: InsightsPeriod, start: string, year = false): string {
  const day = parseISO(start);
  if (period === 'yearly') return format(day, 'yyyy');
  return (period === 'monthly' ? format(day, 'MMMM') : `Q${getQuarter(day)}`) + (year ? format(day, ' yyyy') : '');
}

/** Short, for under a bar. */
export const periodShort = (period: InsightsPeriod, start: string) => (period === 'monthly' ? format(parseISO(start), 'MMM') : periodName(period, start));
