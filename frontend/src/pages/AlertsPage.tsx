import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, Check, RefreshCw, X } from 'lucide-react';
import toast from 'react-hot-toast';
import { CategoryIcon } from '../components/CategoryIcon';
import { HomeCard } from '../components/home/SpendingCards';
import { LoadFailed } from '../components/ui/LoadFailed';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { PageHeader } from '../components/ui/PageHeader';
import { usePlanDialogs } from '../hooks/usePlanDialogs';
import { useWebSocket } from '../hooks/useWebSocket';
import { alertsApi, billsApi, toList } from '../services/api';
import type { Alert, AlertPreference, Bill } from '../types';
import { ALERT_KINDS } from '../utils/alerts';
import { formatDay, getErrorMessage } from '../utils/format';

const round = 'inline-flex items-center justify-center w-11 h-11 flex-shrink-0 rounded-full bg-surface-100 dark:bg-surface-800 hover:bg-surface-200 dark:hover:bg-surface-700';

/** The server's times are in UTC but don't say so. */
function dayOf(createdAt: string): string {
  const time = new Date(/Z|[+-]\d\d:\d\d$/.test(createdAt) ? createdAt : `${createdAt}Z`);
  return formatDay((time > new Date() ? new Date() : time).toISOString());
}

export function AlertsPage() {
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [bills, setBills] = useState<Bill[]>([]);
  const [prefs, setPrefs] = useState<AlertPreference[]>([]);
  const [failed, setFailed] = useState(false);
  const [onlyNew, setOnlyNew] = useState(false);
  const [checking, setChecking] = useState(false);

  const load = useCallback(async () => {
    billsApi.getAll(true).then(({ data }) => setBills(toList(data))).catch(() => {});
    alertsApi.getPreferences().then(({ data }) => setPrefs(data)).catch(() => {});
    try {
      const { data } = await alertsApi.getAll();
      setAlerts(toList(data));
      setFailed(false);
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useWebSocket({ alerts_updated: load, alert_read: load, alert_dismissed: load, dashboard_updated: load });
  const { open, dialogs } = usePlanDialogs(load);

  const change = async (work: () => Promise<unknown>, next: (all: Alert[]) => Alert[], problem: string) => {
    try {
      await work();
      setAlerts((all) => all && next(all));
    } catch (err) { toast.error(getErrorMessage(err, problem)); }
  };
  const read = (id: string) => change(() => alertsApi.markRead(id), (all) => all.map((a) => (a.id === id ? { ...a, is_read: true } : a)), 'Could not mark it as read');
  const readAll = () => change(alertsApi.markAllRead, (all) => all.map((a) => ({ ...a, is_read: true })), 'Could not mark them as read');
  const dismiss = (id: string) => change(() => alertsApi.dismiss(id), (all) => all.filter((a) => a.id !== id), 'Could not remove it');
  const check = async () => {
    setChecking(true);
    try {
      const { data } = await alertsApi.generate();
      toast.success(data.count ? `${data.count} new ${data.count === 1 ? 'alert' : 'alerts'}` : 'Nothing new');
      await load();
    } catch (err) { toast.error(getErrorMessage(err, 'Could not check for alerts')); } finally { setChecking(false); }
  };

  const all = alerts || [];
  const fresh = all.filter((a) => !a.is_read);
  const shown = onlyNew ? fresh : all;
  const known = prefs.filter((p) => ALERT_KINDS[p.alert_type]);
  const billFor = (a: Alert) => (a.type === 'bill_due' ? bills.find((b) => a.title === `${b.name} is due` || a.title === `${b.name} is overdue`) : undefined);

  return (
    <section className="page-container">
      <PageHeader title="Alerts" subtitle="What needs your attention" />
      {!alerts ? (failed ? <LoadFailed onRetry={load} /> : <LoadingSpinner />) : (
        <div className="grid items-start gap-4 lg:gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="card p-5 sm:p-6 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
              <div role="group" aria-label="Show" className="seg">
                {([[false, `All (${all.length})`], [true, `New (${fresh.length})`]] as const).map(([value, label]) => <button key={label} type="button" aria-pressed={onlyNew === value} onClick={() => setOnlyNew(value)} className={onlyNew === value ? 'seg-item-active' : 'seg-item'}>{label}</button>)}
              </div>
              {fresh.length > 0 && <button type="button" onClick={readAll} className="btn-soft"><Check aria-hidden="true" className="w-4 h-4" /> Mark all as read</button>}
            </div>
            {!shown.length ? (
              <div className="py-12 text-center">
                <CategoryIcon icon={Bell} color="#17B47E" />
                <h2 className="card-title mt-3">You're all caught up</h2>
                <p className="mt-1 text-[15px] text-surface-500 dark:text-surface-400">New alerts will show up here.</p>
              </div>
            ) : (
              <ul className="divide-y divide-surface-200 dark:divide-surface-700">
                {shown.map((a) => {
                  const kind = ALERT_KINDS[a.type];
                  const bill = billFor(a);
                  return (
                    <li key={a.id} className="flex flex-wrap items-center gap-x-3.5 gap-y-1 py-3.5">
                      <CategoryIcon icon={kind?.icon || Bell} color={a.severity === 'critical' ? '#D1442B' : kind?.color} />
                      <div className="flex-1 min-w-[10rem]">
                        <h2 className="font-bold break-words">{a.title}{!a.is_read && <span className="inline-block w-2 h-2 ml-2 rounded-full align-middle bg-red-600 dark:bg-red-400"><span className="sr-only">New</span></span>}</h2>
                        <p className="text-[15px] break-words text-surface-600 dark:text-surface-300">{a.message}</p>
                        <p className="text-sm text-surface-500 dark:text-surface-400">{dayOf(a.created_at)}</p>
                      </div>
                      <div className="flex items-center gap-2 max-sm:w-full max-sm:pl-14">
                        {bill ? <button type="button" onClick={() => open('pay', bill.id)} className="btn-soft">Mark paid</button> : kind && <Link to={kind.to} className="btn-soft">{kind.linkText}</Link>}
                        {!a.is_read && <button type="button" onClick={() => read(a.id)} aria-label={`Mark "${a.title}" as read`} title="Mark as read" className={round}><Check aria-hidden="true" className="w-4 h-4" /></button>}
                        <button type="button" onClick={() => dismiss(a.id)} aria-label={`Remove "${a.title}"`} title="Remove" className={round}><X aria-hidden="true" className="w-4 h-4" /></button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          <HomeCard title="What you hear about">
            <p className="text-[15px] text-surface-500 dark:text-surface-400">{known.length > 0 && `${known.filter((p) => p.enabled).length} of ${known.length} alerts are on. `}Choose which ones you get, such as bills, budgets and low balances.</p>
            <div className="flex flex-wrap gap-2 mt-3">
              <Link to="/settings#alerts" className="btn-soft">Alert settings</Link>
              <button type="button" onClick={check} disabled={checking} className="btn-soft"><RefreshCw aria-hidden="true" className={`w-4 h-4 ${checking ? 'animate-spin' : ''}`} /> Check now</button>
            </div>
          </HomeCard>
        </div>
      )}
      {dialogs}
    </section>
  );
}
