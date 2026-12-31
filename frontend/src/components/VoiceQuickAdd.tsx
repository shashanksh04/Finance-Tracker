import { useEffect, useState } from 'react';
import { AlertCircle, Check, Mic } from 'lucide-react';
import { toast } from 'react-hot-toast';
import { accountsApi, categoriesApi, toList, transactionsApi, voiceApi } from '../services/api';
import { useVoiceInput } from '../hooks/useVoiceInput';
import { cn, getErrorMessage, todayISO } from '../utils/format';
import type { Account, Category, TransactionCreate } from '../types';
import { Modal } from './ui/Modal';

const LABEL = 'input-label';

export function VoiceQuickAdd({ onClose }: { onClose: () => void }) {
  const [transcript, setTranscript] = useState('');
  const [draft, setDraft] = useState<TransactionCreate | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);

  useEffect(() => {
    Promise.all([accountsApi.getAll(), categoriesApi.getAll()])
      .then(([a, c]) => { setAccounts(toList(a.data)); setCategories(toList(c.data)); })
      .catch((err) => setError(getErrorMessage(err, 'Could not load your accounts.')));
  }, []);

  const parse = async (text: string) => {
    setTranscript(text);
    setDraft(null);
    setError('');
    setBusy(true);
    try {
      const { data } = await voiceApi.parse(text, todayISO());
      setDraft(data.transaction);
    } catch (err) {
      setError(getErrorMessage(err, 'Could not understand that. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const { state, toggle } = useVoiceInput({ onText: parse, onError: setError, maxSeconds: 30 });
  const recording = state === 'recording';
  const working = busy || state === 'starting' || state === 'transcribing';

  const record = () => {
    if (!recording) { setError(''); setDraft(null); setTranscript(''); }
    toggle();
  };

  const edit = (changes: Partial<TransactionCreate>) => setDraft((prev) => prev && { ...prev, ...changes });

  const save = async () => {
    if (!draft) return;
    if (!draft.account_id) { setError('Choose an account.'); return; }
    if (!(draft.amount > 0)) { setError('Enter an amount above 0.'); return; }
    if (!draft.date) { setError('Choose a date.'); return; }
    setBusy(true);
    setError('');
    try {
      await transactionsApi.create(draft);
      toast.success('Transaction added');
      onClose();
    } catch (err) {
      setError(getErrorMessage(err, 'Could not save the transaction.'));
      setBusy(false);
    }
  };

  return (
    <Modal isOpen onClose={onClose} title="Add by voice">
      <div className="flex flex-col items-center gap-4">
        <button type="button" onClick={record} disabled={working} aria-label={recording ? 'Stop recording' : 'Start recording'}
          className={cn('w-20 h-20 rounded-full flex items-center justify-center transition-all shadow-lg text-white disabled:opacity-60',
            recording ? 'bg-red-600 scale-110 animate-pulse' : 'bg-primary-600 hover:bg-primary-700 dark:bg-primary-400 dark:text-primary-950 dark:hover:bg-primary-300')}>
          {recording ? <span className="w-6 h-6 bg-white rounded-sm" />
            : working ? <span className="w-8 h-8 border-4 border-white/40 border-t-white rounded-full animate-spin" />
            : <Mic className="w-8 h-8" />}
        </button>
        <p className="text-sm text-center text-surface-500 dark:text-surface-400" aria-live="polite">
          {recording ? "Listening. Say something like 'Spent 10 on coffee', then tap to stop"
            : state === 'starting' ? 'Waiting for the microphone'
            : state === 'transcribing' ? 'Writing down what you said'
            : busy && !draft ? 'Working out the details'
            : draft ? 'Check the details, or tap to record again'
            : 'Tap the mic and describe one transaction'}
        </p>

        {error && (
          <div role="alert" className="w-full flex items-center gap-2 p-3 rounded-xl bg-red-50 dark:bg-red-900/20 text-red-600 dark:text-red-400 text-sm">
            <AlertCircle className="w-4 h-4 flex-shrink-0" /> {error}
          </div>
        )}

        {transcript && (
          <form className="w-full" onSubmit={(e) => { e.preventDefault(); if (transcript.trim()) parse(transcript.trim()); }}>
            <label htmlFor="voice-text" className={LABEL}>What I heard</label>
            <div className="flex gap-2">
              <input id="voice-text" value={transcript} maxLength={1000} disabled={busy}
                onChange={(e) => setTranscript(e.target.value)} className="input-field flex-1" />
              <button type="submit" disabled={working || !transcript.trim()} className="btn-secondary">Redo</button>
            </div>
          </form>
        )}

        {draft && (
          <form className="w-full grid grid-cols-2 gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
            <div>
              <label htmlFor="voice-amount" className={LABEL}>Amount</label>
              <input id="voice-amount" type="number" step="0.01" min="0" value={draft.amount || ''}
                onChange={(e) => edit({ amount: parseFloat(e.target.value) || 0 })} className="input-field" />
            </div>
            <div>
              <label htmlFor="voice-type" className={LABEL}>Type</label>
              <select id="voice-type" value={draft.type} className="select-field"
                onChange={(e) => edit({ type: e.target.value as TransactionCreate['type'], category_id: null })}>
                <option value="expense">Expense</option>
                <option value="income">Income</option>
              </select>
            </div>
            <div className="col-span-2">
              <label htmlFor="voice-description" className={LABEL}>Description</label>
              <input id="voice-description" value={draft.description || ''} maxLength={500}
                onChange={(e) => edit({ description: e.target.value })} className="input-field" />
            </div>
            <div>
              <label htmlFor="voice-merchant" className={LABEL}>Store</label>
              <input id="voice-merchant" value={draft.merchant || ''} maxLength={120}
                onChange={(e) => edit({ merchant: e.target.value })} className="input-field" />
            </div>
            <div>
              <label htmlFor="voice-date" className={LABEL}>Date</label>
              <input id="voice-date" type="date" value={draft.date || ''}
                onChange={(e) => edit({ date: e.target.value })} className="input-field" />
            </div>
            <div>
              <label htmlFor="voice-account" className={LABEL}>Account</label>
              <select id="voice-account" value={draft.account_id} className="select-field"
                onChange={(e) => edit({ account_id: e.target.value })}>
                <option value="">Choose an account</option>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="voice-category" className={LABEL}>Category</label>
              <select id="voice-category" value={draft.category_id || ''} className="select-field"
                onChange={(e) => edit({ category_id: e.target.value || null })}>
                <option value="">Choose for me</option>
                {categories.filter((c) => c.type === draft.type).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
            <div className="col-span-2 flex justify-end gap-3 pt-2">
              <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
              <button type="submit" disabled={working || recording} className="btn-primary inline-flex items-center gap-2">
                <Check className="w-4 h-4" /> Add
              </button>
            </div>
          </form>
        )}
      </div>
    </Modal>
  );
}
