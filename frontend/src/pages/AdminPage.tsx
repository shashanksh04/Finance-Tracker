import { useCallback, useEffect, useState } from 'react';
import { CalendarDays, KeyRound, UserRound } from 'lucide-react';
import { CategoryIcon } from '../components/CategoryIcon';
import { HomeCard } from '../components/home/SpendingCards';
import { ResetLinks } from '../components/ResetLinks';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { adminApi } from '../services/api';
import type { AdminStats } from '../types';
import { cn, formatDate } from '../utils/format';

/** Who uses this site. Only admins can open it. */
export function AdminPage() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    setFailed(false);
    adminApi.getStats().then(({ data }) => setStats(data)).catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);

  const days = stats?.daily_logins || [];
  const top = Math.max(1, ...days.map((d) => d.count));
  const average = Math.round((days.reduce((sum, d) => sum + d.count, 0) / Math.max(1, days.length)) * 10) / 10;

  return (
    <section className="page-container">
      <PageHeader title="Admin" subtitle="Accounts and sign-ins" />
      {!stats ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : (
        <div className="space-y-4 lg:space-y-5">
          <dl className="grid gap-4 lg:gap-5 sm:grid-cols-3">
            {([['People with accounts', stats.total_users, UserRound, '#7A5AF5'], ['Sign-ins today', stats.today_logins, KeyRound, '#17B47E'], ['Daily average', average, CalendarDays, '#E8A33D']] as const).map(([label, value, icon, color]) => (
              <div key={label} className="card flex items-center gap-4 p-5">
                <CategoryIcon icon={icon} color={color} />
                <div><dt className="text-[15px] text-surface-500 dark:text-surface-400">{label}</dt><dd className="text-2xl font-extrabold tabular-nums">{value}</dd></div>
              </div>
            ))}
          </dl>
          <HomeCard title="Sign-ins" note="Last 7 days">
            <ul className="grid grid-cols-7 gap-2 mt-2">
              {days.map((d, i) => (
                <li key={d.date} className="flex flex-col items-center">
                  <span className="flex flex-col items-center justify-end h-44 w-full">
                    <b className="mb-1 tabular-nums">{d.count}</b>
                    <span aria-hidden="true" className={cn('w-full max-w-[52px] rounded-lg', i === days.length - 1 ? 'bg-primary-600 dark:bg-primary-400' : 'bg-primary-200 dark:bg-primary-800')} style={{ height: `${Math.max(2, (d.count / top) * 82)}%` }} />
                  </span>
                  <span className={cn('mt-2 text-sm', i === days.length - 1 && 'font-bold')}>{i === days.length - 1 ? 'Today' : formatDate(d.date, 'EEE')}</span>
                </li>
              ))}
            </ul>
          </HomeCard>
          <ResetLinks />
          <p className="text-sm text-surface-500 dark:text-surface-400">Only admins can see this page.</p>
        </div>
      )}
    </section>
  );
}
