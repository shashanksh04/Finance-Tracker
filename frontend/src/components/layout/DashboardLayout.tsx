import { useEffect, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { refreshPush } from '../../services/push';
import { useAuthStore } from '../../store/authStore';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { OnboardingOverlay } from '../onboarding/OnboardingOverlay';

export function DashboardLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [onboardingDismissed, setOnboardingDismissed] = useState(false);
  const { user, isAuthenticated } = useAuthStore();
  const showOnboarding = isAuthenticated && user && !user.onboarding_completed && !onboardingDismissed;

  const navigate = useNavigate();
  const { pathname } = useLocation();

  useEffect(() => { setSidebarOpen(false); }, [pathname]);

  useEffect(() => {
    refreshPush();
    // A tapped notification asks the already open app to show its page.
    const onMessage = (e: MessageEvent) => {
      if (e.data?.type === 'open' && typeof e.data.path === 'string') navigate(e.data.path);
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onMessage);
  }, []);

  return (
    <div className="app-height flex bg-surface-50 dark:bg-surface-950">
      {showOnboarding && <OnboardingOverlay onClose={() => setOnboardingDismissed(true)} />}
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="flex-1 flex flex-col overflow-hidden min-w-0">
        <TopBar onMenuClick={() => setSidebarOpen(true)} />
        <main className="flex-1 overflow-y-auto pb-safe">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
