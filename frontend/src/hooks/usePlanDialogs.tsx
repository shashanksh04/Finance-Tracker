import { useState } from 'react';
import toast from 'react-hot-toast';
import { BillModal } from '../components/BillModal';
import { PayAccountModal } from '../components/PayAccountModal';
import { PayBillModal } from '../components/PayBillModal';
import { RecurringModal } from '../components/RecurringModal';
import { TransactionDraft, TransactionModal } from '../components/TransactionModal';
import { accountsApi, billsApi, categoriesApi, recurringApi, toList, transactionsApi } from '../services/api';
import type { Account, Bill, Category, RecurringTransaction, UpcomingItem } from '../types';
import { getErrorMessage } from '../utils/format';

type Kind = 'bill' | 'pay' | 'recurring' | 'transaction' | 'card';
type Open =
  | { kind: 'bill'; value: Bill | 'new' } | { kind: 'pay'; value: Bill } | { kind: 'recurring'; value: RecurringTransaction | 'new' | 'transfer' | 'income' }
  | { kind: 'transaction'; value: TransactionDraft } | { kind: 'card'; value: Account };

/** The forms behind bills, repeating items, transactions and card payments, for pages that list them together. */
export function usePlanDialogs(onChanged: () => void) {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [current, setCurrent] = useState<Open | null>(null);
  const close = () => setCurrent(null);
  const value = <K extends Kind>(kind: K) => (current?.kind === kind ? current.value as Extract<Open, { kind: K }>['value'] : null);

  /** Without an id, opens an empty form; "transfer" and "income" are repeating ones. Always reads the latest, so an old list cannot undo a newer change. */
  const open = async (kind: Kind, id?: string) => {
    const blank = id === 'transfer' || id === 'income' ? id : 'new';
    try {
      const [accountData, categoryData, item] = await Promise.all([
        accountsApi.getAll(), categoriesApi.getAll(),
        !id || blank !== 'new' || kind === 'card' ? null : (kind === 'recurring' ? recurringApi : kind === 'transaction' ? transactionsApi : billsApi).getById(id),
      ]);
      const list = toList(accountData.data) as Account[];
      setAccounts(list);
      setCategories(toList(categoryData.data));
      const card = kind === 'card' && list.find((a) => a.id === id);
      if (kind === 'card' && !card) return;
      setCurrent({ kind, value: card || item?.data || (kind === 'transaction' ? 'expense' : blank) } as Open);
    } catch (err) { toast.error(getErrorMessage(err, 'Could not open it')); }
  };

  const openItem = (item: UpcomingItem) => {
    if (item.bill_id) open('bill', item.bill_id);
    else if (item.recurring_id) open('recurring', item.recurring_id);
    else if (item.transaction_id) open('transaction', item.transaction_id);
    else if (item.card_id) open('card', item.card_id);
  };

  const done = () => { close(); onChanged(); };
  const dialogs = (
    <>
      <BillModal bill={value('bill')} categories={categories} onClose={close} onSaved={onChanged} onPay={(bill) => setCurrent({ kind: 'pay', value: bill })} />
      <PayBillModal bill={value('pay')} accounts={accounts} onClose={close} onPaid={done} />
      <RecurringModal item={value('recurring')} accounts={accounts} categories={categories} onClose={close} onSaved={onChanged} />
      <TransactionModal draft={value('transaction')} accounts={accounts} categories={categories} onClose={close} onSaved={onChanged} />
      <PayAccountModal account={value('card')} onClose={close} onPaid={done} />
    </>
  );
  return { open, openItem, dialogs };
}
