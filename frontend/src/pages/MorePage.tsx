import { Link, useNavigate } from 'react-router-dom';
import { ChevronRight, LogOut } from 'lucide-react';
import { PageHeader } from '../components/ui/PageHeader';
import { moreSections } from '../components/layout/nav';
import { useAuthStore } from '../store/authStore';

/** The rest of the menu on phones and tablets. */
export function MorePage() {
  const { user, logout } = useAuthStore();
  const navigate = useNavigate();
  return (
    <section className="page-container">
      <PageHeader title="More" subtitle={user?.full_name} />
      <nav aria-label="More pages" className="max-w-xl space-y-3">
        {moreSections.map((s) => (
          <Link key={s.to} to={s.to} className="card flex items-center gap-4 px-4 py-3.5">
            <span className="w-12 h-12 flex-shrink-0 rounded-full flex items-center justify-center bg-primary-50 dark:bg-primary-900 text-primary-700 dark:text-primary-300">
              <s.icon aria-hidden="true" className="w-[22px] h-[22px]" />
            </span>
            <span className="flex-1 min-w-0">
              <span className="block text-[17px] font-bold">{s.label}</span>
              <span className="block text-sm text-surface-500 dark:text-surface-400">{s.note}</span>
            </span>
            <ChevronRight aria-hidden="true" className="w-5 h-5 text-surface-500 dark:text-surface-400" />
          </Link>
        ))}
        <button type="button" onClick={() => { logout(); navigate('/login'); }} className="btn-ghost text-red-600 dark:text-red-400">
          <LogOut aria-hidden="true" className="w-4 h-4" /> Sign out
        </button>
      </nav>
    </section>
  );
}
