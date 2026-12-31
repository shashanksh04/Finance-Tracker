import {
  ArrowLeftRight, BarChart3, CalendarDays, Home, Landmark, MessageSquare, PieChart, SlidersHorizontal,
  type LucideIcon,
} from 'lucide-react';

export interface NavTab { to: string; label: string; adminOnly?: boolean; /** Other words that find it in search. */ words?: string }
export interface NavSection { to: string; label: string; icon: LucideIcon; note: string; words?: string; tabs?: NavTab[] }

/** The main menu. Pages that answer the same question share a section and show as tabs in it. */
export const sections: NavSection[] = [
  { to: '/', label: 'Home', icon: Home, note: 'Your money at a glance' },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight, note: 'Money in, out and between accounts' },
  {
    to: '/bills', label: 'Upcoming', icon: CalendarDays, note: 'Bills, paychecks and card payments',
    tabs: [
      { to: '/bills', label: 'Timeline', words: 'bills cashflow forecast' }, { to: '/calendar', label: 'Calendar' },
      { to: '/recurring', label: 'Repeating', words: 'recurring paychecks subscriptions' },
    ],
  },
  { to: '/budgets', label: 'Plan', icon: PieChart, note: 'Budgets and goals', words: 'budgets goals' },
  {
    to: '/analysis', label: 'Insights', icon: BarChart3, note: 'Where your money goes',
    tabs: [{ to: '/analysis', label: 'Spending', words: 'analysis categories merchants' }, { to: '/reports', label: 'Net worth', words: 'worth reports' }],
  },
  { to: '/accounts', label: 'Accounts', icon: Landmark, note: 'Balances and cards' },
  { to: '/copilot', label: 'Copilot', icon: MessageSquare, note: 'Ask about your money' },
];

/** Opened from your name, so it isn't in the main menu. */
export const settingsSection: NavSection = {
  to: '/settings', label: 'Settings', icon: SlidersHorizontal, note: 'Profile, alerts and categories',
  tabs: [
    { to: '/settings', label: 'Settings' }, { to: '/categories', label: 'Categories' },
    { to: '/admin', label: 'Admin', adminOnly: true },
  ],
};

export const sectionOf = (pathname: string): NavSection | undefined =>
  [...sections, settingsSection].find((s) => s.to === pathname || s.tabs?.some((t) => t.to === pathname));

/** Phones show these three beside Add and More. */
export const phoneSections = sections.slice(0, 3);
export const moreSections = [...sections.slice(3), settingsSection];
