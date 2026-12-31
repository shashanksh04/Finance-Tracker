import { useCallback, useEffect, useId, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Banknote, CalendarClock, Check, Pencil, Plus, Wallet } from 'lucide-react';
import toast from 'react-hot-toast';
import { usePlanDialogs } from '../hooks/usePlanDialogs';
import { accountsApi, authApi, billsApi, onboardingApi, recurringApi, toList } from '../services/api';
import { useAuthStore } from '../store/authStore';
import type { Account, Bill, RecurringTransaction } from '../types';
import { CURRENCIES, formatCurrency, getErrorMessage } from '../utils/format';
import { AccountModal } from './AccountModal';
import { AuthCard } from './AuthCard';
import { CategoryIcon } from './CategoryIcon';
import { LoadingSpinner } from './ui/LoadingSpinner';

const REGIONS: Record<string, string> = {
  US: 'USD', IN: 'INR', GB: 'GBP', JP: 'JPY', CA: 'CAD', AU: 'AUD', SG: 'SGD', CH: 'CHF', CN: 'CNY',
  AT: 'EUR', BE: 'EUR', DE: 'EUR', ES: 'EUR', FI: 'EUR', FR: 'EUR', GR: 'EUR', IE: 'EUR', IT: 'EUR', NL: 'EUR', PT: 'EUR',
};
const STEPS = [
  ['Which currency do you use?', 'Your totals are shown in it. You can still add accounts in others.'],
  ['Where do you keep your money?', 'Add each account with its balance today. Everything else is worked out from there.'],
  ["What's coming up?", "Add your pay and your bills, and Home can show what you'll have left. You can also do this later."],
];

/** Three short steps after signing up: currency, accounts, then pay and bills. */
export function FirstSetup({ onDone }: { onDone: () => void }) {
  const id = useId();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const [step, setStep] = useState(0);
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [recurring, setRecurring] = useState<RecurringTransaction[]>([]);
  const [bills, setBills] = useState<Bill[]>([]);
  const [failed, setFailed] = useState(false);
  const [currency, setCurrency] = useState<string>();
  const [editing, setEditing] = useState<Account | 'new' | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [a, r, b] = await Promise.all([accountsApi.getAll(), recurringApi.getAll(true), billsApi.getAll(true)]);
      setAccounts(toList(a.data));
      setRecurring(toList(r.data));
      setBills(toList(b.data));
      setFailed(false);
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const { open, dialogs } = usePlanDialogs(load);

  // Signing up creates one empty Cash account. Until it is used, its currency is only a guess.
  const untouched = accounts?.length === 1 && Number(accounts[0].balance) === 0 && accounts[0].type === 'cash' ? accounts[0] : null;
  const saved = user?.settings?.currency || 'INR';
  const guess = REGIONS[new Intl.Locale(navigator.language).region || ''];
  const chosen = currency || (untouched && guess) || saved;

  const saveCurrency = async () => {
    setBusy(true);
    try {
      const { data } = await authApi.updateProfile({ settings: { currency: chosen } });
      if (untouched && untouched.currency !== chosen) await accountsApi.update(untouched.id, { currency: chosen });
      useAuthStore.setState({ user: data });
      await load();
      setStep(1);
    } catch (err) { toast.error(getErrorMessage(err, 'Could not save the currency')); } finally { setBusy(false); }
  };
  const finish = async () => {
    setBusy(true);
    try {
      const { data } = await onboardingApi.complete();
      useAuthStore.setState({ user: data });
    } catch { toast.error("Setup couldn't be saved, so you may see it again next time."); }
    navigate('/', { replace: true });
    onDone();
  };

  const pay = recurring.filter((r) => r.type === 'income');
  const planned = [...recurring.filter((r) => r.type === 'expense').map((r) => r.description), ...bills.map((b) => b.name)];
  const row = 'w-full flex items-center gap-3 p-3 text-left rounded-2xl bg-surface-100 dark:bg-surface-800';
  const note = 'block text-sm text-surface-500 dark:text-surface-400';

  return (
    <AuthCard wide title={step === 0 && user ? `Hi ${user.full_name.split(' ')[0]}. ${STEPS[0][0]}` : STEPS[step][0]} note={STEPS[step][1]}>
      <p className="sr-only" role="status">Step {step + 1} of {STEPS.length}</p>
      <div aria-hidden="true" className="flex gap-1.5 mb-6">
        {STEPS.map(([name], i) => <span key={name} className={`h-1.5 flex-1 rounded-full ${i <= step ? 'bg-primary-600 dark:bg-primary-400' : 'bg-surface-200 dark:bg-surface-700'}`} />)}
      </div>
      {!accounts ? (failed ? <p role="alert">This couldn't load. <button type="button" onClick={load} className="text-link">Try again</button></p> : <LoadingSpinner />) : (
        <>
          {step === 0 && (
            <>
              <label htmlFor={`${id}-currency`} className="input-label">Main currency</label>
              <select id={`${id}-currency`} value={chosen} onChange={(e) => setCurrency(e.target.value)} className="select-field">
                {CURRENCIES.map((c) => <option key={c.code} value={c.code}>{c.name} ({c.symbol})</option>)}
              </select>
              <div className="flex justify-end mt-6"><button type="button" disabled={busy} onClick={saveCurrency} className="btn-primary">Continue</button></div>
            </>
          )}
          {step === 1 && (
            <ul className="space-y-2">
              {accounts.map((a) => (
                <li key={a.id}>
                  <button type="button" onClick={() => setEditing(a)} className={row}>
                    <CategoryIcon icon={a.type === 'cash' ? Banknote : Wallet} color="#17B47E" />
                    <span className="flex-1 min-w-0"><b className="block break-words">{a.name}</b><span className={note}>Tap to change</span></span>
                    <b className="tabular-nums">{formatCurrency(a.balance, a.currency)}</b>
                    <Pencil aria-hidden="true" className="w-4 h-4 text-surface-500 dark:text-surface-400" />
                  </button>
                </li>
              ))}
              <li><button type="button" onClick={() => setEditing('new')} className="btn-soft w-full !min-h-[52px]"><Plus aria-hidden="true" className="w-4 h-4" /> Add an account or card</button></li>
            </ul>
          )}
          {step === 2 && (
            <ul className="space-y-2">
              {([
                ['Your pay', pay.map((r) => r.description), 'Salary or other money that comes in regularly', Banknote, '#17B47E', () => open('recurring', 'income')],
                ['Your bills', planned, 'Rent, power, phone and so on', CalendarClock, '#7A5AF5', () => open('bill')],
              ] as const).map(([name, added, hint, icon, color, add]) => (
                <li key={name} className={row}>
                  <CategoryIcon icon={added.length ? Check : icon} color={color} />
                  <span className="flex-1 min-w-0"><b className="block">{name}</b><span className={`${note} break-words`}>{added.join(', ') || hint}</span></span>
                  <button type="button" onClick={add} aria-label={`Add ${name.toLowerCase()}`} className="btn-secondary">{added.length ? 'Add more' : 'Add'}</button>
                </li>
              ))}
            </ul>
          )}
          {step > 0 && (
            <div className="flex justify-between gap-3 mt-6">
              <button type="button" onClick={() => setStep(step - 1)} className="btn-ghost">Back</button>
              {step === 1 ? <button type="button" onClick={() => setStep(2)} className="btn-primary">Continue</button> : <button type="button" disabled={busy} onClick={finish} className="btn-primary">Go to Home</button>}
            </div>
          )}
        </>
      )}
      <AccountModal account={editing} onClose={() => setEditing(null)} onSaved={load} />
      {dialogs}
    </AuthCard>
  );
}
