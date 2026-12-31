import { CalendarClock, ChartColumn, CreditCard, Flag, PieChart, RefreshCw, Sparkles, Wallet, type LucideIcon } from 'lucide-react';

interface AlertKind { label: string; note: string; icon: LucideIcon; color: string; to: string; linkText: string }

/** Every alert there is, in the order Settings lists them. */
export const ALERT_KINDS: Record<string, AlertKind> = {
  bill_due: { label: 'Bill due', note: 'A week before each bill, and again if it is late', icon: CalendarClock, color: '#7A5AF5', to: '/bills', linkText: 'See bills' },
  card_due: { label: 'Card payment due', note: 'A week before a card payment is due', icon: CreditCard, color: '#E5569A', to: '/accounts', linkText: 'See cards' },
  account_low: { label: 'Low balance', note: 'When a checking account drops below', icon: Wallet, color: '#D1442B', to: '/bills', linkText: "See what's ahead" },
  budget_exceeded: { label: 'Over budget', note: 'When a budget is nearly used, and when you pass it', icon: PieChart, color: '#E8A33D', to: '/budgets', linkText: 'See budgets' },
  unusual_spending: { label: 'Unusual spending', note: 'When a purchase is far above your usual', icon: Sparkles, color: '#2B8CDE', to: '/transactions', linkText: 'See transactions' },
  goal_milestone: { label: 'Goal reached', note: "When you've saved the full amount", icon: Flag, color: '#17B47E', to: '/budgets', linkText: 'See goals' },
  recurring_failed: { label: 'Paused repeating payment', note: "When one couldn't be added", icon: RefreshCw, color: '#D1442B', to: '/recurring', linkText: 'Fix it' },
  monthly_summary: { label: 'Monthly summary', note: 'In the first days of each month', icon: ChartColumn, color: '#17B47E', to: '/analysis', linkText: 'See Insights' },
};
