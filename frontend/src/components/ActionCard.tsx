import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check } from 'lucide-react';
import toast from 'react-hot-toast';
import { accountsApi, billsApi, budgetsApi, categoriesApi, goalsApi, toList, transactionsApi } from '../services/api';
import type { Account, Bill, ProposedAction, ProposedActionType } from '../types';
import { getErrorMessage } from '../utils/format';
import { CategoryIcon } from './CategoryIcon';
import { PayBillModal } from './PayBillModal';

interface Look { button: string; done: string; to: string; page: string; run?: (payload: ProposedAction['payload']) => Promise<unknown> }

const LOOKS: Record<ProposedActionType, Look> = {
  create_transaction: { button: 'Add it', done: 'Added to', to: '/transactions', page: 'Transactions', run: (p) => transactionsApi.create(p) },
  update_transaction: { button: 'Change it', done: 'Changed in', to: '/transactions', page: 'Transactions', run: (p) => transactionsApi.update(p.id, p.data) },
  delete_transaction: { button: 'Delete it', done: 'Deleted from', to: '/transactions', page: 'Transactions', run: (p) => transactionsApi.delete(p.id) },
  create_budget: { button: 'Add it', done: 'Added to', to: '/budgets', page: 'Plan', run: (p) => budgetsApi.create(p) },
  create_goal: { button: 'Add it', done: 'Added to', to: '/budgets', page: 'Plan', run: (p) => goalsApi.create(p) },
  create_category: { button: 'Add it', done: 'Added to', to: '/categories', page: 'Categories', run: (p) => categoriesApi.create(p) },
  create_account: { button: 'Add it', done: 'Added to', to: '/accounts', page: 'Accounts', run: (p) => accountsApi.create(p) },
  // Paying asks which account the money comes from, as everywhere else.
  mark_bill_paid: { button: 'Mark paid', done: 'Marked as paid in', to: '/bills', page: 'Upcoming' },
};

interface ActionCardProps {
  action: ProposedAction;
  state: 'open' | 'done' | 'discarded';
  onSettle: (state: 'done' | 'discarded') => void;
}

/** A change Copilot suggests. Nothing happens until the user says yes here. */
export function ActionCard({ action, state, onSettle }: ActionCardProps) {
  const look = LOOKS[action.action_type];
  const [busy, setBusy] = useState(false);
  const [paying, setPaying] = useState<{ bill: Bill; accounts: Account[] } | null>(null);
  if (!look) return null;

  const accept = async () => {
    setBusy(true);
    try {
      if (look.run) {
        await look.run(action.payload);
        onSettle('done');
      } else {
        const [bill, accounts] = await Promise.all([billsApi.getById(action.payload.id), accountsApi.getAll()]);
        if (bill.data.is_paid) onSettle('done'); else setPaying({ bill: bill.data, accounts: toList(accounts.data) });
      }
    } catch (err) { toast.error(getErrorMessage(err, 'That did not work. Nothing was changed.')); } finally { setBusy(false); }
  };

  return (
    <section aria-label={action.summary} className="w-full max-w-md rounded-3xl border border-surface-200 dark:border-surface-700 p-4 sm:p-5">
      <div className="flex items-center gap-3">
        <CategoryIcon icon={action.icon || (action.title || '?').charAt(0).toUpperCase()} color={action.color} />
        <b className="flex-1 min-w-0 text-[17px] break-words">{action.title}</b>
        {action.amount && <b className="text-[17px] tabular-nums">{action.amount}</b>}
      </div>
      {action.details.length > 0 && (
        <dl className="mt-3 divide-y divide-surface-200 dark:divide-surface-700 text-[15px]">
          {action.details.map((d) => (
            <div key={d.label} className="flex justify-between gap-4 py-2">
              <dt className="text-surface-500 dark:text-surface-400">{d.label}</dt><dd className="min-w-0 text-right font-semibold break-words">{d.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <div role="status" className="mt-3">
        {state === 'done' && <p className="flex items-center gap-2 font-semibold text-primary-700 dark:text-primary-300"><Check aria-hidden="true" className="w-4 h-4" /> <span>{look.done} <Link to={look.to} className="underline">{look.page}</Link></span></p>}
        {state === 'discarded' && <p className="text-surface-500 dark:text-surface-400">Discarded. Nothing was changed.</p>}
      </div>
      {state === 'open' && (
        <div className="flex gap-2">
          <button type="button" onClick={accept} disabled={busy} className={action.action_type === 'delete_transaction' ? 'btn-danger' : 'btn-primary'}>{look.button}</button>
          <button type="button" onClick={() => onSettle('discarded')} disabled={busy} className="btn-soft">Discard</button>
        </div>
      )}
      <PayBillModal bill={paying?.bill || null} accounts={paying?.accounts || []} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); onSettle('done'); }} />
    </section>
  );
}
