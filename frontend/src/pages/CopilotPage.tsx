import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ArrowUp, CalendarDays, Flag, MessageCircle, Mic, PieChart, Plus, Square, TrendingUp, type LucideIcon } from 'lucide-react';
import toast from 'react-hot-toast';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { ActionCard } from '../components/ActionCard';
import { CategoryIcon } from '../components/CategoryIcon';
import { HomeCard } from '../components/home/SpendingCards';
import { PageHeader } from '../components/ui/PageHeader';
import { Switch } from '../components/ui/Switch';
import { useVoiceInput } from '../hooks/useVoiceInput';
import { isVoiceSupported } from '../services/voice';
import { useCopilotStore } from '../store/copilotStore';
import { cn, formatDate, todayISO } from '../utils/format';
import { cancelSpeech, isTtsSupported, speak } from '../utils/tts';

const IDEAS: [string, string, string, LucideIcon, string][] = [
  ['Analyze my spending', "Where this month's money went", 'Analyze my spending this month and give me insights', TrendingUp, '#17B47E'],
  ['Budget advice', 'Ways to stay under your limits', 'Give me advice on how to improve my budget', PieChart, '#E8A33D'],
  ['Goal planning', 'What to save, and by when', 'Help me plan for my financial goals', Flag, '#7A5AF5'],
  ['Monthly review', `A short look back at ${formatDate(todayISO(), 'MMMM')}`, 'Give me a monthly financial review', CalendarDays, '#2B8CDE'],
];
const BUBBLE = 'min-w-0 max-w-[85%] rounded-3xl px-4 py-3 text-[15px] leading-relaxed break-words';
const PROSE = 'prose prose-sm dark:prose-invert max-w-none text-[15px] text-inherit prose-headings:text-inherit prose-strong:text-inherit prose-p:my-2 first:prose-p:mt-0 last:prose-p:mb-0 prose-table:block prose-table:overflow-x-auto';

function Reply({ children }: { children: string }) {
  return (
    <div className="flex gap-2.5">
      <CategoryIcon icon={MessageCircle} color="#17B47E" className="!w-9 !h-9" />
      <div className={cn(BUBBLE, PROSE, 'bg-surface-100 dark:bg-surface-800')}>
        {/* No pictures: loading one could tell another site what the answer says. */}
        <ReactMarkdown remarkPlugins={[remarkGfm]} disallowedElements={['img']}>{children}</ReactMarkdown>
      </div>
    </div>
  );
}

export function CopilotPage() {
  const { items, busy, status, partial, voice, readAloud, send, settle, startOver } = useCopilotStore();
  const [input, setInput] = useState('');
  const logRef = useRef<HTMLDivElement>(null);
  const here = useRef(true);
  const canSpeak = isTtsSupported();

  useEffect(() => { if (items.length) logRef.current?.scrollTo({ top: logRef.current.scrollHeight }); }, [items, partial, status]);
  useEffect(() => {
    here.current = true;
    return () => { here.current = false; cancelSpeech(); };
  }, []);

  const ask = useCallback(async (text: string) => {
    cancelSpeech();
    const reply = await send(text);
    const now = useCopilotStore.getState();
    // The settings may have changed meanwhile, and an answer must not be read out on another page.
    if (reply && here.current && now.voice && now.readAloud) speak(reply);
  }, [send]);

  const { state: mic, toggle: toggleMic, cancel: cancelMic } = useVoiceInput({ onText: ask, onError: (message) => toast.error(message) });
  const recording = mic === 'recording';

  const setVoice = (on: boolean) => {
    if (on && !isVoiceSupported()) { toast.error('Speaking needs a secure (https) page and a browser that can record sound.'); return; }
    cancelMic();
    cancelSpeech();
    useCopilotStore.setState({ voice: on });
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || !input.trim()) return;
    ask(input);
    setInput('');
  };

  // A question typed in the top bar. Cleared at once, so going back doesn't ask it again.
  const location = useLocation();
  const navigate = useNavigate();
  const question = (location.state as { ask?: string } | null)?.ask;
  useEffect(() => {
    if (!question) return;
    const timer = setTimeout(() => {
      if (useCopilotStore.getState().busy) setInput(question); else ask(question);
      navigate('/copilot', { replace: true, state: null });
    });
    return () => clearTimeout(timer);
  }, [location.key]);

  const ideas = (className: string) => IDEAS.map(([label, note, prompt, icon, color]) => (
    <button key={label} type="button" disabled={busy} onClick={() => ask(prompt)} className={cn('flex items-center gap-3 p-2.5 text-left rounded-2xl hover:bg-surface-100 dark:hover:bg-surface-800 disabled:opacity-50', className)}>
      <CategoryIcon icon={icon} color={color} />
      <span className="min-w-0"><b className="block text-[15px]">{label}</b><span className="block text-sm text-surface-500 dark:text-surface-400">{note}</span></span>
    </button>
  ));

  return (
    <section className="page-container lg:h-full lg:flex lg:flex-col">
      <PageHeader title="Copilot" subtitle="Ask about your money"
        action={items.length > 0 && <button type="button" onClick={() => { cancelSpeech(); startOver(); }} className="btn-secondary"><Plus aria-hidden="true" className="w-4 h-4" /> New chat</button>} />
      <div className="grid gap-4 lg:gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] lg:flex-1 lg:min-h-0">
        <div className="card flex flex-col min-w-0 h-[calc(100dvh-17rem)] min-h-[24rem] lg:h-auto lg:min-h-0 p-4 sm:p-5">
          <div ref={logRef} role="log" aria-label="Chat" tabIndex={0} className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden space-y-4 rounded-2xl px-1">
            {!items.length && !busy && (
              <div className="min-h-full flex flex-col items-center justify-center py-4 text-center">
                <CategoryIcon icon={MessageCircle} color="#17B47E" className="!w-14 !h-14 max-lg:hidden" />
                <h2 className="card-title lg:mt-4">What would you like to know?</h2>
                <p className="mt-1 text-[15px] text-surface-500 dark:text-surface-400">Ask about your spending, budgets, goals or upcoming bills.</p>
                <div className="grid sm:grid-cols-2 gap-1 w-full mt-4 lg:hidden">{ideas('')}</div>
              </div>
            )}
            {items.map((item) => (item.role === 'user' ? (
              <div key={item.id} className="flex justify-end"><p className={cn(BUBBLE, 'whitespace-pre-wrap bg-primary-600 text-white dark:bg-primary-400 dark:text-primary-950')}><span className="sr-only">You: </span>{item.content}</p></div>
            ) : item.role === 'assistant' ? <Reply key={item.id}>{item.content}</Reply> : (
              <div key={item.id} className="sm:pl-[46px]"><ActionCard action={item.action} state={item.state} onSettle={(state) => settle(item.action.id, state)} /></div>
            )))}
            {busy && (partial ? <Reply>{partial}</Reply> : <p className="flex items-center gap-2.5 text-[15px] text-surface-500 dark:text-surface-400"><CategoryIcon icon={MessageCircle} color="#17B47E" className="!w-9 !h-9 animate-pulse" /> {status || 'Thinking'}…</p>)}
          </div>
          <form onSubmit={submit} className="flex items-center gap-2 mt-4">
            <input type="text" value={input} onChange={(e) => setInput(e.target.value)} aria-label="Ask about your money" placeholder={recording ? 'Listening…' : mic === 'transcribing' ? 'Writing down what you said…' : 'Ask about your money'} maxLength={2000} enterKeyHint="send" autoComplete="off" className="input-field !rounded-full !px-5 min-w-0" />
            {voice && (
              <button type="button" onClick={toggleMic} disabled={busy || mic === 'starting' || mic === 'transcribing'} aria-label={recording ? 'Stop and send' : 'Speak'}
                className={cn('inline-flex items-center justify-center w-[46px] h-[46px] flex-shrink-0 rounded-full disabled:opacity-50', recording ? 'bg-red-600 text-white' : 'bg-surface-100 dark:bg-surface-800 hover:bg-surface-200 dark:hover:bg-surface-700')}>
                {recording ? <Square aria-hidden="true" className="w-4 h-4 fill-current" /> : <Mic aria-hidden="true" className={cn('w-5 h-5', mic !== 'idle' && 'animate-pulse')} />}
              </button>
            )}
            <button type="submit" disabled={busy || !input.trim()} aria-label="Send" className="btn-primary !w-[46px] !h-[46px] !p-0 flex-shrink-0"><ArrowUp aria-hidden="true" className="w-5 h-5" /></button>
          </form>
          <p className="mt-2.5 text-center text-sm text-surface-500 dark:text-surface-400">Copilot can make mistakes. It always asks before changing anything.</p>
        </div>
        <div className="space-y-4 lg:space-y-5 min-w-0 lg:overflow-y-auto lg:p-5 lg:-m-5">
          <HomeCard title="Try asking" className="max-lg:hidden"><div className="-mx-2.5">{ideas('w-full')}</div></HomeCard>
          <HomeCard title="Voice">
            <Switch label="Speak to Copilot" note="Adds a microphone button" checked={voice} onChange={setVoice} />
            {canSpeak && <Switch label="Read replies aloud" note="Only when voice is on" checked={readAloud} onChange={(on) => { cancelSpeech(); useCopilotStore.setState({ readAloud: on }); }} />}
            {voice && <p className="mt-2 text-sm text-surface-500 dark:text-surface-400">Voice is on. Tap the microphone and speak.</p>}
          </HomeCard>
        </div>
      </div>
    </section>
  );
}
