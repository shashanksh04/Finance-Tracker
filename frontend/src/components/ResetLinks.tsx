import { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { adminApi } from '../services/api';
import { useAuthStore } from '../store/authStore';
import type { AdminUser } from '../types';
import { getErrorMessage } from '../utils/format';
import { HomeCard } from './home/SpendingCards';
import { Modal } from './ui/Modal';

/** Everyone with an account, and a link for anyone who forgot their password. */
export function ResetLinks() {
  const me = useAuthStore((s) => s.user?.id);
  const [people, setPeople] = useState<AdminUser[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<{ person: AdminUser; url: string; minutes: number } | null>(null);
  useEffect(() => { adminApi.getUsers().then(({ data }) => setPeople(data)).catch(() => setFailed(true)); }, []);

  const make = async (person: AdminUser) => {
    setBusy(true);
    try {
      const { data } = await adminApi.createResetLink(person.id);
      setMade({ person, url: `${window.location.origin}/reset-password#${data.token}`, minutes: data.minutes });
    } catch (err) { toast.error(getErrorMessage(err, 'Could not make the link')); } finally { setBusy(false); }
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(made!.url); toast.success('Link copied'); } catch { toast.error('Could not copy. Select the link and copy it.'); }
  };

  return (
    <HomeCard title="People" note="Make a link for someone who forgot their password">
      {failed && <p className="text-[15px]">Couldn't load the list. Reload the page to try again.</p>}
      <ul className="divide-y divide-surface-200 dark:divide-surface-700">
        {people?.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
            <span className="flex-1 min-w-[180px]">
              <span className="block font-semibold">{p.full_name}</span>
              <span className="block text-sm break-all text-surface-500 dark:text-surface-400">{p.email}</span>
            </span>
            {p.id === me ? <span className="text-sm text-surface-500 dark:text-surface-400">You</span>
              : <button type="button" disabled={busy} onClick={() => make(p)} aria-label={`Reset password for ${p.full_name}`} className="btn-secondary">Reset password</button>}
          </li>
        ))}
      </ul>
      <Modal isOpen={!!made} onClose={() => setMade(null)} title="Reset link">
        <div className="space-y-4 text-[15px]">
          <p>Send this to {made?.person.full_name}. It works once, for {made?.minutes} minutes. Their password stays the same until they use it.</p>
          <input readOnly aria-label="Reset link" value={made?.url || ''} onFocus={(e) => e.target.select()} className="input-field" />
          <p>Anyone with this link can get into the account, so send it privately.</p>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setMade(null)} className="btn-secondary">Close</button>
            <button type="button" onClick={copy} className="btn-primary">Copy link</button>
          </div>
        </div>
      </Modal>
    </HomeCard>
  );
}
