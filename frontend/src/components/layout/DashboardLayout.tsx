import { useCallback, useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useWebSocket } from '../../hooks/useWebSocket';
import { accountsApi, alertsApi, toList } from '../../services/api';
import { refreshPush } from '../../services/push';
import { useAuthStore } from '../../store/authStore';
import type { Account } from '../../types';
import { FirstSetup } from '../FirstSetup';
import { BottomNav } from './BottomNav';
import { SectionTabs } from './SectionTabs';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';

export function DashboardLayout() {
  const [setupDone, setSetupDone] = useState(false);
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const { user, isAuthenticated } = useAuthStore();

  const navigate = useNavigate();
  const { pathname } = useLocation();
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => { mainRef.current?.scrollTo(0, 0); }, [pathname]);

  const loadAccounts = useCallback(() => {
    accountsApi.getAll().then(({ data }) => setAccounts(toList(data))).catch(() => {});
  }, []);
  const loadUnread = useCallback(() => {
    alertsApi.getAll(true, 50).then(({ data }) => setUnreadCount(toList(data).length)).catch(() => {});
  }, []);

  useEffect(() => { loadAccounts(); loadUnread(); }, [loadAccounts, loadUnread]);

  useWebSocket({
    dashboard_updated: loadAccounts,
    alerts_updated: loadUnread,
    alert_read: loadUnread,
    alert_dismissed: loadUnread,
  });

  useEffect(() => {
    refreshPush();
    // A tapped notification asks the already open app to show its page.
    const onMessage = (e: MessageEvent) => {
      if (e.data?.type === 'open' && typeof e.data.path === 'string') navigate(e.data.path);
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onMessage);
  }, []);

  if (isAuthenticated && user && !user.onboarding_completed && !setupDone) return <FirstSetup onDone={() => { setSetupDone(true); loadAccounts(); }} />;

  return (
    <div className="app-height app-wash px-safe flex">
      <Sidebar accounts={accounts} />
      <div className="flex-1 flex flex-col min-w-0">
        <TopBar unreadCount={unreadCount} />
        <SectionTabs />
        <main ref={mainRef} className="relative flex-1 min-h-0 overflow-y-auto">
          <Outlet />
        </main>
        <BottomNav />
      </div>
    </div>
  );
}
