export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_admin: boolean;
  is_verified: boolean;
  onboarding_completed: boolean;
  created_at: string;
  settings?: Record<string, unknown> & { currency?: string };
}

export interface DailyLoginCount {
  date: string;
  count: number;
}

export interface AdminUser {
  id: string;
  full_name: string;
  email: string;
}

export interface AdminStats {
  total_users: number;
  today_logins: number;
  daily_logins: DailyLoginCount[];
}

export interface CardStatement {
  date: string;
  due_date: string;
  balance: number;
  min_payment: number;
  paid: number;
  amount_due: number;
  min_due: number;
  is_entered: boolean;
}

export interface Account {
  id: string;
  name: string;
  type: 'checking' | 'savings' | 'credit' | 'investment' | 'cash' | 'loan' | 'other';
  balance: number;
  currency: string;
  icon?: string;
  color?: string;
  is_archived: boolean;
  credit_limit?: number | null;
  statement_day?: number | null;
  due_days: number;
  min_payment_percent: number;
  statement?: CardStatement | null;
  created_at: string;
  updated_at?: string;
}

export interface AccountSummary extends Account {
  transaction_count: number;
  total_income: number;
  total_expenses: number;
}

export interface Category {
  id: string;
  name: string;
  icon?: string;
  color?: string;
  type: 'income' | 'expense';
  parent_id?: string;
  sort_order: number;
  created_at: string;
}

/** This month so far, by category id, in one currency. */
export interface CategoryMonthTotals {
  currency: string;
  totals: Record<string, { amount: number; count: number }>;
}

export interface CategoryRule {
  id: string;
  category_id: string;
  category_name: string;
  contains_keyword?: string;
  merchant_name?: string;
  min_amount?: number;
  max_amount?: number;
  priority: number;
  is_active: boolean;
  created_at: string;
}

export interface SplitShare {
  category_id?: string | null;
  category_name?: string | null;
  category_icon?: string | null;
  category_color?: string | null;
  amount: number;
}

export interface Transaction {
  id: string;
  account_id: string;
  account_name: string;
  /** The account's currency, which `amount` is in. */
  currency?: string | null;
  /** Where a transfer's money went; account_id is where it came from. */
  to_account_id?: string | null;
  to_account_name?: string | null;
  category_id?: string;
  category_name?: string;
  category_icon?: string;
  category_color?: string;
  amount: number;
  type: 'income' | 'expense' | 'transfer';
  description: string;
  merchant?: string;
  date: string;
  is_recurring: boolean;
  /** The categories of a split transaction, which has no category_id; empty otherwise. */
  splits: SplitShare[];
  notes?: string;
  tags?: string[];
  created_at: string;
  updated_at?: string;
}

// Payload accepted by the "create" endpoint. Mirrors backend TransactionCreate.
export interface TransactionCreate {
  account_id: string;
  to_account_id?: string | null;
  category_id?: string | null;
  auto_rule_id?: string | null;
  amount: number;
  type: 'income' | 'expense' | 'transfer';
  description?: string;
  merchant?: string | null;
  date?: string | null;
  notes?: string | null;
  tags?: string[];
  splits?: SplitShare[];
}

export interface PaginatedTransactions {
  items: Transaction[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface Budget {
  id: string;
  category_id?: string;
  category_name?: string;
  category_icon?: string;
  category_color?: string;
  amount: number;
  currency: string;
  period: 'weekly' | 'monthly' | 'quarterly' | 'yearly';
  /** The period that spent, remaining and percentage are about. */
  period_start: string;
  period_end: string;
  start_date: string;
  end_date?: string;
  is_active: boolean;
  rollover: boolean;
  carried_over: number;
  available: number;
  created_at: string;
  updated_at?: string;
  spent: number;
  remaining: number;
  percentage: number;
}

export interface RecurringTransaction {
  id: string;
  account_id: string;
  account_name: string;
  /** Where a transfer goes; account_id is where it comes from. */
  to_account_id?: string | null;
  to_account_name?: string | null;
  category_id?: string;
  category_name?: string;
  amount: number;
  /** A card payment for its amount due; `amount` is then what is due now. */
  pays_amount_due: boolean;
  type: 'income' | 'expense' | 'transfer';
  description: string;
  merchant?: string;
  frequency: 'daily' | 'weekly' | 'biweekly' | 'monthly' | 'quarterly' | 'yearly';
  interval_value: number;
  next_date: string;
  end_date?: string;
  is_active: boolean;
  splits: SplitShare[];
  created_at: string;
  updated_at?: string;
}

export interface Goal {
  id: string;
  name: string;
  target_amount: number;
  current_amount: number;
  deadline?: string;
  category_id?: string;
  category_name?: string;
  icon?: string;
  color?: string;
  status: 'active' | 'completed' | 'cancelled';
  monthly_contribution?: number;
  notes?: string;
  progress_percentage: number;
  days_remaining?: number;
  suggested_monthly?: number;
  created_at: string;
  updated_at?: string;
}

export interface Alert {
  id: string;
  type: string;
  title: string;
  message: string;
  severity: 'info' | 'warning' | 'critical';
  category_id?: string;
  related_amount?: number;
  is_read: boolean;
  is_dismissed: boolean;
  created_at: string;
}

export interface AlertPreference {
  id: string;
  alert_type: string;
  enabled: boolean;
  threshold?: number | null;
  /** The amount used until the user picks one; only for alerts that have an amount. */
  default_threshold?: number | null;
}

export interface Bill {
  id: string;
  name: string;
  amount: number;
  due_date: string;
  file_path?: string;
  ocr_text?: string;
  is_paid: boolean;
  paid_date?: string;
  /** The account, when paying it was recorded as a transaction. */
  paid_from?: string | null;
  category_id?: string;
  category_name?: string;
  notes?: string;
  created_at: string;
  updated_at?: string;
  extracted_amount?: number;
  extracted_due_date?: string;
  extracted_merchant?: string;
  confidence?: number;
}

export interface FinancialMemory {
  id: string;
  key: string;
  value: string;
  context?: string;
  memory_type: string;
  importance: number;
  created_at: string;
  updated_at?: string;
}

export interface HomeBudget {
  id: string;
  name: string;
  icon?: string | null;
  color?: string | null;
  limit: number;
  left: number;
  percentage: number;
}

export interface HomeData {
  /** Every total is in this currency; accounts in `other_currencies` are left out. */
  currency: string;
  other_currencies: string[];
  /** Null without a checking, savings or cash account. */
  covered: {
    account_names: string[];
    balance_now: number;
    until: string;
    lowest: { date: string; balance: number };
    has_plans: boolean;
    points: { date: string; balance: number }[];
  } | null;
  review: {
    bills: { id: string; name: string; amount: number; due_date: string }[];
    cards: { account_id: string; name: string; amount: number; due_date: string }[];
    budgets: HomeBudget[];
    uncategorized: number;
  };
  spending: { total: number; last_month_by_now: number; categories: { name: string; color?: string | null; amount: number }[] };
  months: { month: string; total: number }[];
  next_month: { month: string; planned: number };
  budgets: HomeBudget[];
  upcoming: { date: string; name: string; amount: number; kind: 'income' | 'expense' | 'transfer' | 'bill' }[];
  recent: Transaction[];
}

/** One known movement of money; exactly one of the ids says where it comes from. */
export interface UpcomingItem {
  date: string;
  name: string;
  /** Negative takes money out. */
  amount: number;
  kind: 'income' | 'expense' | 'transfer' | 'bill' | 'card';
  /** What is left after it. */
  balance?: number | null;
  currency?: string | null;
  bill_id?: string | null;
  recurring_id?: string | null;
  transaction_id?: string | null;
  card_id?: string | null;
  account_name?: string | null;
  to_account_id?: string | null;
  to_account_name?: string | null;
  frequency?: RecurringTransaction['frequency'] | null;
  interval_value?: number | null;
  pays_amount_due: boolean;
}

export interface UpcomingData {
  currency: string;
  other_currencies: string[];
  /** Empty, with no balance, without a checking, savings or cash account. */
  account_names: string[];
  until: string;
  balance_now: number | null;
  lowest: { date: string; balance: number } | null;
  points: { date: string; balance: number }[];
  coming_in: number;
  going_out: number;
  items: UpcomingItem[];
}

/** This month so far, in one currency. */
export interface MonthSummary {
  currency: string;
  other_currencies: string[];
  money_in: number;
  money_out: number;
  kept: number;
  to_review: number;
}

/** A month, quarter or year of spending next to the one before it, in one currency. */
export interface InsightsData {
  currency: string;
  other_currencies: string[];
  period: InsightsPeriod;
  start: string;
  end: string;
  is_current: boolean;
  last_start: string;
  bars: { start: string; money_in: number; money_out: number }[];
  /** `last_by_now` is the period before up to the same day, `last_total` all of it. */
  categories: { category_id?: string | null; name: string; icon?: string | null; color?: string | null; amount: number; last_total: number; last_by_now: number }[];
  merchants: { merchant: string; icon?: string | null; color?: string | null; total: number; count: number }[];
  /** What changed in regular spending. */
  patterns: {
    price_rises: { name: string; icon?: string | null; color?: string | null; amount: number; before: number; date: string }[];
    new_charges: { name: string; icon?: string | null; color?: string | null; amount: number; since: string }[];
    climbing: { category_id: string; name: string; icon?: string | null; color?: string | null; first_month: string; first_amount: number; last_month: string; last_amount: number }[];
  };
}
export type InsightsPeriod = 'monthly' | 'quarterly' | 'yearly';

export interface AuthTokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export type ProposedActionType =
  | 'create_transaction'
  | 'update_transaction'
  | 'delete_transaction'
  | 'create_budget'
  | 'create_goal'
  | 'create_category'
  | 'create_account'
  | 'mark_bill_paid';

export interface ProposedAction {
  id: string;
  action_type: ProposedActionType;
  summary: string;
  payload: Record<string, any>;
  /** What to show before asking for a yes. */
  title: string;
  amount?: string | null;
  details: { label: string; value: string }[];
  icon?: string | null;
  color?: string | null;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface NetWorthPoint {
  month: string;
  label: string;
  net_worth: number;
  assets: number;
  liabilities: number;
  /** Null for the first month on record. */
  change: number | null;
}

export interface NetWorthTrend {
  months: number;
  currency: string;
  other_currencies: string[];
  accounts: { id: string; name: string; type: Account['type']; balance: number }[];
  series: NetWorthPoint[];
}
