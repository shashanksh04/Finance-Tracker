import { useCallback, useEffect, useId, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ChartColumn, ChevronRight, Lock, Plus } from 'lucide-react';
import toast from 'react-hot-toast';
import { CategoryIcon } from '../components/CategoryIcon';
import { CategoryModal } from '../components/CategoryModal';
import { HomeCard } from '../components/home/SpendingCards';
import { PasswordModal } from '../components/PasswordModal';
import { PushSettings } from '../components/PushSettings';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { Switch } from '../components/ui/Switch';
import { alertsApi, authApi, categoriesApi, toList } from '../services/api';
import { useAuthStore } from '../store/authStore';
import { Theme, useThemeStore } from '../store/themeStore';
import type { AlertPreference, Category } from '../types';
import { ALERT_KINDS } from '../utils/alerts';
import { CURRENCIES, getErrorMessage } from '../utils/format';

const THEMES: [Theme, string][] = [['light', 'Light'], ['dark', 'Dark'], ['device', 'Match device']];
const NOTE = 'text-sm text-surface-500 dark:text-surface-400';

function Profile() {
  const id = useId();
  const user = useAuthStore((s) => s.user);
  const [name, setName] = useState(user?.full_name || '');
  const [busy, setBusy] = useState(false);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await authApi.updateProfile({ full_name: name.trim() });
      useAuthStore.setState({ user: data });
      toast.success('Name saved');
    } catch (err) { toast.error(getErrorMessage(err, 'Could not save your name')); } finally { setBusy(false); }
  };
  return (
    <HomeCard title="Profile">
      <form onSubmit={save} className="space-y-4">
        <div>
          <label htmlFor={`${id}-name`} className="input-label">Name</label>
          <input id={`${id}-name`} type="text" autoComplete="name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} className="input-field" />
        </div>
        <div><span className="input-label">Email</span><p className="break-words">{user?.email}</p></div>
        <button type="submit" disabled={busy || !name.trim() || name.trim() === user?.full_name} className="btn-primary">Save</button>
      </form>
    </HomeCard>
  );
}

function Appearance() {
  const id = useId();
  const { darkMode, matchDevice, setTheme } = useThemeStore();
  const theme = matchDevice ? 'device' : darkMode ? 'dark' : 'light';
  const currency = useAuthStore((s) => s.user?.settings?.currency) || 'INR';
  const [busy, setBusy] = useState(false);
  const choose = async (code: string) => {
    setBusy(true);
    try {
      const { data } = await authApi.updateProfile({ settings: { currency: code } });
      useAuthStore.setState({ user: data });
      toast.success(`Totals are now in ${CURRENCIES.find((c) => c.code === code)?.name}`);
    } catch (err) { toast.error(getErrorMessage(err, 'Could not change the currency')); } finally { setBusy(false); }
  };
  return (
    <HomeCard title="Appearance">
      <div role="group" aria-label="Theme" className="seg">
        {THEMES.map(([value, label]) => <button key={value} type="button" aria-pressed={theme === value} onClick={() => setTheme(value)} className={theme === value ? 'seg-item-active' : 'seg-item'}>{label}</button>)}
      </div>
      <div className="mt-5 pt-4 border-t border-surface-200 dark:border-surface-700">
        <label htmlFor={`${id}-currency`} className="input-label">Main currency</label>
        <select id={`${id}-currency`} value={currency} disabled={busy} onChange={(e) => choose(e.target.value)} className="select-field">
          {CURRENCIES.map((c) => <option key={c.code} value={c.code}>{c.name} ({c.symbol})</option>)}
        </select>
        <p className={`mt-2 ${NOTE}`}>Changes how totals are shown. It doesn't convert amounts or change your accounts.</p>
      </div>
    </HomeCard>
  );
}

function Alerts() {
  const id = useId();
  const [prefs, setPrefs] = useState<AlertPreference[] | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    setFailed(false);
    alertsApi.getPreferences().then(({ data }) => setPrefs(data)).catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);

  const save = async (pref: AlertPreference, change: Partial<AlertPreference>) => {
    const put = (next: Partial<AlertPreference>) => setPrefs((all) => all && all.map((p) => (p.alert_type === pref.alert_type ? { ...p, ...next } : p)));
    put(change);
    try {
      await alertsApi.updatePreference(pref.alert_type, { enabled: change.enabled ?? pref.enabled, ...(change.threshold != null && { threshold: change.threshold }) });
    } catch (err) {
      put(pref);
      toast.error(getErrorMessage(err, 'Could not change the alert'));
    }
  };

  return (
    <HomeCard title="Alerts">
      {!prefs ? (failed ? <p className={NOTE}>Your alerts couldn't load. <button type="button" onClick={load} className="text-link">Try again</button></p> : <LoadingSpinner />) : (
        <ul className="divide-y divide-surface-200 dark:divide-surface-700">
          {prefs.filter((p) => ALERT_KINDS[p.alert_type]).map((p) => (
            <li key={p.alert_type}>
              <Switch label={ALERT_KINDS[p.alert_type].label} note={ALERT_KINDS[p.alert_type].note} checked={p.enabled} onChange={(enabled) => save(p, { enabled })} />
              {p.default_threshold != null && p.enabled && (
                <div className="pb-3">
                  <label htmlFor={`${id}-${p.alert_type}`} className="sr-only">Amount for {ALERT_KINDS[p.alert_type].label}</label>
                  <input id={`${id}-${p.alert_type}`} type="number" inputMode="decimal" min="0" step="any" defaultValue={p.threshold ?? p.default_threshold} key={p.threshold ?? p.default_threshold}
                    onBlur={(e) => {
                      const amount = e.target.valueAsNumber;
                      if (Number.isNaN(amount) || amount < 0) e.target.value = String(p.threshold ?? p.default_threshold);
                      else if (amount !== (p.threshold ?? p.default_threshold)) save(p, { threshold: amount });
                    }}
                    onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }} className="input-field !w-36" />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </HomeCard>
  );
}

function Categories() {
  const [categories, setCategories] = useState<Category[]>([]);
  const [editing, setEditing] = useState<Category | 'expense' | null>(null);
  const load = useCallback(() => { categoriesApi.getAll().then(({ data }) => setCategories(toList(data))).catch(() => {}); }, []);
  useEffect(load, [load]);
  const chip = 'inline-flex items-center gap-2 min-h-[44px] pl-1.5 pr-4 rounded-full text-sm font-semibold';
  return (
    <HomeCard title="Categories" to="/categories" linkText="Manage">
      <div className="flex flex-wrap gap-2">
        {categories.map((c) => (
          <button key={c.id} type="button" onClick={() => setEditing(c)} className={`${chip} bg-surface-100 dark:bg-surface-800 hover:bg-surface-200 dark:hover:bg-surface-700`}>
            <CategoryIcon icon={c.icon || c.name.charAt(0).toUpperCase()} color={c.color} className="!w-8 !h-8 !text-base" /> {c.name}
          </button>
        ))}
        <button type="button" onClick={() => setEditing('expense')} className={`${chip} !pl-4 bg-primary-50 dark:bg-primary-900 text-primary-700 dark:text-primary-300`}><Plus aria-hidden="true" className="w-4 h-4" /> Add</button>
      </div>
      <CategoryModal category={editing} categories={categories} onClose={() => setEditing(null)} onSaved={load} />
    </HomeCard>
  );
}

export function SettingsPage() {
  const { user, logout } = useAuthStore();
  const navigate = useNavigate();
  const { hash } = useLocation();
  const [changingPassword, setChangingPassword] = useState(false);

  // "Alert settings" on the Alerts page leads straight to them.
  useEffect(() => { if (hash) document.getElementById(hash.slice(1))?.scrollIntoView(); }, [hash]);

  return (
    <section className="page-container">
      <PageHeader title="Settings" subtitle="Your profile, alerts and categories" />
      <div className="grid items-start gap-4 lg:gap-5 lg:grid-cols-2">
        {/* On phones both columns join into one, with security and admin last. */}
        <div className="max-lg:contents lg:space-y-5 min-w-0">
          <Profile />
          <Appearance />
          <HomeCard title="Security" className="max-lg:order-1">
            <div className="flex flex-wrap gap-3">
              <button type="button" onClick={() => setChangingPassword(true)} className="btn-secondary"><Lock aria-hidden="true" className="w-4 h-4" /> Change password</button>
              <button type="button" onClick={() => { logout(); navigate('/login'); }} className="btn-ghost !text-red-600 dark:!text-red-400 bg-red-50 dark:bg-red-900/30">Sign out</button>
            </div>
          </HomeCard>
          {user?.is_admin && (
            <Link to="/admin" className="card flex items-center gap-4 p-5 max-lg:order-1">
              <CategoryIcon icon={ChartColumn} color="#7A5AF5" />
              <span className="flex-1 min-w-0"><span className="card-title block">Admin</span><span className={`block ${NOTE}`}>Accounts and sign-ins. Only admins see this.</span></span>
              <ChevronRight aria-hidden="true" className="w-5 h-5 text-surface-500 dark:text-surface-400" />
            </Link>
          )}
        </div>
        <div className="max-lg:contents lg:space-y-5 min-w-0">
          <div id="alerts" className="scroll-mt-4"><Alerts /></div>
          <PushSettings />
          <Categories />
        </div>
      </div>
      <PasswordModal isOpen={changingPassword} onClose={() => setChangingPassword(false)} />
    </section>
  );
}
