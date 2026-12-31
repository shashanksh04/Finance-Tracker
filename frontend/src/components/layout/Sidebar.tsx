import { Link, useLocation } from 'react-router-dom';
import { useAuthStore } from '../../store/authStore';
import type { Account } from '../../types';
import { getInitials } from '../../utils/format';
import { Balances } from './Balances';
import { Brand } from './Brand';
import { sectionOf, sections, settingsSection } from './nav';

/** The menu on wide screens. Phones and tablets use BottomNav. */
export function Sidebar({ accounts }: { accounts: Account[] | null }) {
  const user = useAuthStore((s) => s.user);
  const current = sectionOf(useLocation().pathname);
  return (
    <aside className="hidden lg:flex w-64 flex-shrink-0 flex-col gap-5 px-3.5 pt-6 pb-4 border-r border-surface-200 dark:border-surface-700">
      <Link to="/" className="px-3 rounded-xl"><Brand /></Link>
      <div className="flex-1 min-h-0 overflow-y-auto -mx-1.5 px-1.5 py-1 space-y-5">
        <nav aria-label="Main" className="space-y-1">
          {sections.map((s) => (
            <Link key={s.to} to={s.to} aria-current={s === current ? 'page' : undefined}
              className={s === current ? 'sidebar-link-active' : 'sidebar-link-inactive'}>
              <s.icon aria-hidden="true" className="w-5 h-5" /> {s.label}
            </Link>
          ))}
        </nav>
        <Balances accounts={accounts} />
      </div>
      <Link to="/settings" aria-label={`Settings for ${user?.full_name || 'your account'}`} aria-current={current === settingsSection ? 'page' : undefined}
        className={current === settingsSection ? 'sidebar-link-active' : 'sidebar-link-inactive'}>
        <span className="w-9 h-9 flex-shrink-0 rounded-full bg-primary-100 dark:bg-primary-900 text-primary-700 dark:text-primary-300 flex items-center justify-center text-sm font-bold">
          {user ? getInitials(user.full_name) : '?'}
        </span>
        <span className="flex-1 truncate">{user?.full_name}</span>
        <settingsSection.icon aria-hidden="true" className="w-4 h-4 flex-shrink-0 text-surface-500 dark:text-surface-400" />
      </Link>
    </aside>
  );
}
