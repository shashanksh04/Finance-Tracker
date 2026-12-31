import { differenceInCalendarDays, format, parseISO } from 'date-fns';
import { useAuthStore } from '../store/authStore';

const CURRENCY_LOCALE: Record<string, string> = {
  INR: 'en-IN',
  USD: 'en-US',
  EUR: 'de-DE',
  GBP: 'en-GB',
  JPY: 'ja-JP',
  CAD: 'en-CA',
  AUD: 'en-AU',
  SGD: 'en-SG',
  CHF: 'de-CH',
  CNY: 'zh-CN',
};

const ZERO_DECIMAL = new Set(['JPY','KRW','VND']);
export function formatCurrency(amount: number, currency?: string): string {
  const cur = currency || getDefaultCurrency();
  const locale = CURRENCY_LOCALE[cur] || 'en-US';
  const frac = ZERO_DECIMAL.has(cur) ? 0 : 2;
  try {
    return new Intl.NumberFormat(locale, {
      style: 'currency',
      currency: cur,
      minimumFractionDigits: frac,
      maximumFractionDigits: frac,
    }).format(amount);
  } catch {
    return `${cur} ${amount.toFixed(frac)}`;
  }
}

/** Without cents, for headline figures. */
export function formatWhole(amount: number, currency?: string): string {
  const cur = currency || getDefaultCurrency();
  try {
    return new Intl.NumberFormat(CURRENCY_LOCALE[cur] || 'en-US', { style: 'currency', currency: cur, maximumFractionDigits: 0 }).format(amount);
  } catch {
    return `${cur} ${Math.round(amount)}`;
  }
}

/** Short enough for a calendar square on a phone: "$45", "$1.5K". */
export function formatShort(amount: number, currency?: string): string {
  const cur = currency || getDefaultCurrency();
  try {
    return new Intl.NumberFormat('en', {
      style: 'currency', currency: cur, currencyDisplay: 'narrowSymbol', minimumFractionDigits: 0,
      maximumFractionDigits: Math.abs(amount) < 1000 ? 0 : 1, notation: 'compact',
    }).format(amount);
  } catch {
    return `${Math.round(amount)}`;
  }
}

/** formatDay for the middle of a sentence: "Paid today". */
export function formatDayInText(value: string): string {
  return formatDay(value).replace(/^(Today|Tomorrow|Yesterday)$/, (word) => word.toLowerCase());
}

/** "Today", "Yesterday", "Tomorrow" or "Wed, Dec 30"; other years are written out. */
export function formatDay(dateStr: string): string {
  const days = daysUntil(dateStr);
  if (days === 0) return 'Today';
  if (days === -1) return 'Yesterday';
  if (days === 1) return 'Tomorrow';
  return formatDate(dateStr, Math.abs(days) < 300 ? 'EEE, MMM d' : 'MMM d, yyyy');
}

/** The signed-in user's currency. Read each time, so a change in Settings shows straight away. */
export function getDefaultCurrency(): string {
  return useAuthStore.getState().user?.settings?.currency || 'INR';
}

/** The currency to total in: the chosen one, or the one most accounts use when none are in it. */
export function mainCurrency(accounts: { currency: string }[]): string {
  const preferred = getDefaultCurrency();
  const count = (c: string) => accounts.filter((a) => a.currency === c).length;
  if (!accounts.length || count(preferred)) return preferred;
  return accounts.map((a) => a.currency).reduce((best, c) => (count(c) > count(best) ? c : best));
}

export const CURRENCIES = [
  { code: 'INR', symbol: '₹', name: 'Indian Rupee' },
  { code: 'USD', symbol: '$', name: 'US Dollar' },
  { code: 'EUR', symbol: '€', name: 'Euro' },
  { code: 'GBP', symbol: '£', name: 'British Pound' },
  { code: 'JPY', symbol: '¥', name: 'Japanese Yen' },
  { code: 'CAD', symbol: 'CA$', name: 'Canadian Dollar' },
  { code: 'AUD', symbol: 'A$', name: 'Australian Dollar' },
  { code: 'SGD', symbol: 'S$', name: 'Singapore Dollar' },
  { code: 'CHF', symbol: 'Fr', name: 'Swiss Franc' },
  { code: 'CNY', symbol: '¥', name: 'Chinese Yuan' },
] as const;

export function formatDate(dateStr: string, fmt = 'MMM dd, yyyy'): string {
  try {
    return format(parseISO(dateStr), fmt);
  } catch {
    return dateStr;
  }
}

/** Today where the user is, as YYYY-MM-DD. `toISOString()` gives the UTC day, which can differ. */
export function todayISO(): string {
  return format(new Date(), 'yyyy-MM-dd');
}

/** Whole days from today until a YYYY-MM-DD date: 0 is today, negative is past. */
export function daysUntil(dateStr: string): number {
  return differenceInCalendarDays(parseISO(dateStr), new Date());
}

export function formatPercentage(value: number): string {
  return `${Math.round(value)}%`;
}

export function cn(...classes: (string | boolean | undefined | null)[]): string {
  return classes.filter(Boolean).join(' ');
}

export function getInitials(name: string): string {
  return name
    .split(' ')
    .map((n) => n[0])
    .join('')
    .toUpperCase()
    .slice(0, 2);
}

/** An amount as it should start out in a form field: 300, but 82.40. */
export function inputAmount(amount: number): string {
  return Number.isInteger(amount) ? String(amount) : amount.toFixed(2);
}

export function getErrorMessage(err: any, fallback = 'Something went wrong'): string {
  if (!err) return fallback;
  const data = err?.response?.data ?? err?.data;
  if (data?.detail) {
    const detail = data.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d: any) => (typeof d === 'string' ? d : d?.msg || JSON.stringify(d)))
        .join('; ');
    }
    if (typeof detail === 'object') return detail.msg || JSON.stringify(detail);
  }
  if (typeof data === 'string') return data;
  if (err?.message) return err.message;
  return fallback;
}
