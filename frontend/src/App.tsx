import { useEffect } from 'react';
import { Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuthStore } from './store/authStore';
import { ErrorBoundary } from './components/ErrorBoundary';
import { DashboardLayout } from './components/layout/DashboardLayout';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { ResetPasswordPage } from './pages/ResetPasswordPage';
import { DashboardPage } from './pages/DashboardPage';
import { TransactionsPage } from './pages/TransactionsPage';
import { AccountsPage } from './pages/AccountsPage';
import { CategoriesPage } from './pages/CategoriesPage';
import { PlanPage } from './pages/PlanPage';
import { UpcomingPage } from './pages/UpcomingPage';
import { RecurringPage } from './pages/RecurringPage';
import { InsightsPage } from './pages/InsightsPage';
import { NetWorthPage } from './pages/NetWorthPage';
import { CalendarPage } from './pages/CalendarPage';
import { CopilotPage } from './pages/CopilotPage';
import { AlertsPage } from './pages/AlertsPage';
import { SettingsPage } from './pages/SettingsPage';
import { MorePage } from './pages/MorePage';
import { AdminPage } from './pages/AdminPage';

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoading } = useAuthStore();
  const location = useLocation();
  if (isLoading) return <div className="flex h-screen items-center justify-center"><div className="animate-spin rounded-full h-8 w-8 border-2 border-t-transparent border-primary-600 animate-spin" /></div>;
  if (!isAuthenticated) return <Navigate to="/login" replace state={{ from: location }} />;
  return <>{children}</>;
}

function AdminRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoading, user } = useAuthStore();
  const location = useLocation();
  if (isLoading) return <div className="flex h-screen items-center justify-center"><div className="animate-spin rounded-full h-8 w-8 border-2 border-t-transparent border-primary-600 animate-spin" /></div>;
  if (!isAuthenticated) return <Navigate to="/login" replace state={{ from: location }} />;
  if (!user?.is_admin) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export default function App() {
  const { isAuthenticated, loadUser, tokens } = useAuthStore();
  const tokenKey = tokens?.access_token ?? null;

  useEffect(() => {
    if (tokenKey) loadUser(); else useAuthStore.setState({ isLoading: false });
  }, [tokenKey]);

  return (
    <ErrorBoundary>
      <Routes>
        <Route path="/login" element={!isAuthenticated ? <LoginPage /> : <Navigate to="/" replace />} />
        <Route path="/register" element={!isAuthenticated ? <RegisterPage /> : <Navigate to="/" replace />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/" element={<ProtectedRoute><DashboardLayout /></ProtectedRoute>}>
          <Route index element={<DashboardPage />} />
          <Route path="transactions" element={<TransactionsPage />} />
          <Route path="accounts" element={<AccountsPage />} />
          <Route path="categories" element={<CategoriesPage />} />
          <Route path="budgets" element={<PlanPage />} />
          <Route path="goals" element={<Navigate to="/budgets" replace />} />
          <Route path="bills" element={<UpcomingPage />} />
          <Route path="recurring" element={<RecurringPage />} />
          <Route path="analysis" element={<InsightsPage />} />
          <Route path="reports" element={<NetWorthPage />} />
          <Route path="cashflow" element={<Navigate to="/bills" replace />} />
          <Route path="calendar" element={<CalendarPage />} />
          <Route path="copilot" element={<CopilotPage />} />
          <Route path="alerts" element={<AlertsPage />} />
          <Route path="more" element={<MorePage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="admin" element={<AdminRoute><AdminPage /></AdminRoute>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </ErrorBoundary>
  );
}
