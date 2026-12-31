import { useEffect, useState } from 'react';
import { Bell, BellOff, Send, Share, SquarePlus } from 'lucide-react';
import toast from 'react-hot-toast';
import { pushApi } from '../services/api';
import { disablePush, enablePush, isPushOn, pushBlocker } from '../services/push';
import { getErrorMessage } from '../utils/format';

const TEXT = 'text-sm text-surface-500 dark:text-surface-400';

export function PushSettings() {
  const [blocker, setBlocker] = useState(pushBlocker);
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => { isPushOn().then(setOn).catch(() => {}); }, []);

  const run = async (action: () => Promise<void>, failure: string) => {
    setBusy(true);
    try { await action(); } catch (err) { toast.error(getErrorMessage(err, failure)); } finally {
      setBlocker(pushBlocker());
      setOn(await isPushOn().catch(() => false));
      setBusy(false);
    }
  };

  const turnOn = () => run(async () => {
    if (await enablePush()) toast.success('Notifications are on');
    else toast.error('Notifications were not allowed');
  }, 'Could not turn on notifications');

  return (
    <section aria-labelledby="on-this-device" className="card p-5 sm:p-6">
      <h2 id="on-this-device" className="card-title">Notifications on this device</h2>
      <p className={`${TEXT} mt-1 mb-4`}>Get the alerts you turned on, even when Finance is closed.</p>

      {blocker === 'install' && (
        <div className={TEXT}>
          <p className="font-medium text-surface-700 dark:text-surface-300 mb-2">First add this app to your Home Screen:</p>
          <ol className="space-y-2">
            <li className="flex items-center gap-2"><Share className="w-4 h-4 flex-shrink-0" /> In Safari, open the page menu and tap Share</li>
            <li className="flex items-center gap-2"><SquarePlus className="w-4 h-4 flex-shrink-0" /> Tap Add to Home Screen (it may be under View More)</li>
            <li className="flex items-center gap-2"><Bell className="w-4 h-4 flex-shrink-0" /> Open Finance from there, sign in, and come back to this page</li>
          </ol>
          <p className="mt-3">Needs iOS 16.4 or later.</p>
        </div>
      )}
      {blocker === 'unsupported' && <p className={TEXT}>This browser can't receive notifications. They need a secure (https) page.</p>}
      {blocker === 'denied' && <p className={TEXT}>Notifications are blocked. Allow them for Finance in your device's settings, then come back.</p>}

      {!blocker && (on ? (
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={() => run(async () => { await pushApi.test(); }, 'Could not send a test')} disabled={busy} className="btn-primary">
            <Send className="w-4 h-4" /> Send a test
          </button>
          <button type="button" onClick={() => run(disablePush, 'Could not turn off notifications')} disabled={busy} className="btn-secondary">
            <BellOff className="w-4 h-4" /> Turn off
          </button>
        </div>
      ) : (
        <button type="button" onClick={turnOn} disabled={busy} className="btn-primary"><Bell className="w-4 h-4" /> Turn on</button>
      ))}
    </section>
  );
}
