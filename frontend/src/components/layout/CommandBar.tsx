import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, MessageSquare, Plus, Search, type LucideIcon } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';
import { cn } from '../../utils/format';
import { sections, settingsSection } from './nav';

interface Command { id: string; label: string; icon: LucideIcon; run: () => void }

/** One box to search transactions, ask Copilot or jump to a page. */
export function CommandBar({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const isAdmin = useAuthStore((s) => s.user?.is_admin);
  const [text, setText] = useState('');
  const [active, setActive] = useState(0);
  const listRef = useRef<HTMLUListElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onCloseRef.current(); };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); before?.focus(); };
  }, []);

  const query = text.trim();
  const words = query.toLowerCase();
  const pages = [
    ...[...sections, settingsSection].flatMap((s) => [
      { to: s.to, label: s.label, find: `${s.label} ${s.words || ''}` },
      ...(s.tabs || []).filter((t) => t.label !== s.label && (!t.adminOnly || isAdmin))
        .map((t) => ({ to: t.to, label: `${s.label}: ${t.label}`, find: `${t.label} ${s.label} ${t.words || ''}` })),
    ]),
    { to: '/alerts', label: 'Alerts', find: 'Alerts notifications' },
  ].filter((p) => !words || p.find.toLowerCase().split(' ').some((w) => w.startsWith(words)))
    .map((p): Command => ({ id: p.label, label: p.label, icon: ArrowRight, run: () => navigate(p.to) }));

  const commands: Command[] = query
    ? [
      ...pages,
      { id: 'search', label: `Search transactions for “${query}”`, icon: Search, run: () => navigate(`/transactions?search=${encodeURIComponent(query)}`) },
      { id: 'ask', label: `Ask Copilot “${query}”`, icon: MessageSquare, run: () => navigate('/copilot', { state: { ask: query } }) },
    ]
    : [{ id: 'add', label: 'Add a transaction', icon: Plus, run: () => navigate('/transactions?new=1') }, ...pages];

  const choose = (c?: Command) => { if (c) { onClose(); c.run(); } };
  const move = (to: number) => {
    const next = (to + commands.length) % commands.length;
    setActive(next);
    listRef.current?.children[next]?.scrollIntoView({ block: 'nearest' });
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/40 dark:bg-black/60 backdrop-blur-sm flex justify-center items-start px-4"
      style={{ paddingTop: 'calc(env(safe-area-inset-top) + min(12vh, 6rem))' }} onClick={onClose} role="presentation">
      <div role="dialog" aria-modal="true" aria-label="Search or ask Copilot" onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl rounded-3xl bg-white dark:bg-surface-900 shadow-xl overflow-hidden animate-scale-in">
        <div className="flex items-center gap-3 px-5 border-b border-surface-200 dark:border-surface-700">
          <Search aria-hidden="true" className="w-5 h-5 flex-shrink-0 text-surface-500 dark:text-surface-400" />
          <input autoFocus value={text} placeholder="Search or ask Copilot" aria-label="Search or ask Copilot"
            role="combobox" aria-expanded="true" aria-controls="command-list" aria-activedescendant={`command-${active}`} autoComplete="off"
            onChange={(e) => { setText(e.target.value); setActive(0); }}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === 'ArrowDown') { e.preventDefault(); move(active + 1); }
              else if (e.key === 'ArrowUp') { e.preventDefault(); move(active - 1); }
              else if (e.key === 'Enter') { e.preventDefault(); choose(commands[active]); }
            }}
            className="flex-1 min-w-0 h-[60px] bg-transparent text-base outline-none focus-visible:outline-none placeholder-surface-500 dark:placeholder-surface-400" />
          <button type="button" onClick={onClose} className="min-h-[44px] px-2 text-sm font-semibold text-surface-500 dark:text-surface-400">Close</button>
        </div>
        <ul id="command-list" role="listbox" aria-label="Results" ref={listRef} className="max-h-[50vh] overflow-y-auto p-2">
          {commands.map((c, i) => (
            <li key={c.id} id={`command-${i}`} role="option" aria-selected={i === active} onClick={() => choose(c)} onMouseMove={() => setActive(i)}
              className={cn('flex items-center gap-3 min-h-[46px] px-3.5 rounded-2xl text-[15px] font-medium cursor-pointer', i === active && 'bg-surface-100 dark:bg-surface-800')}>
              <c.icon aria-hidden="true" className="w-[18px] h-[18px] flex-shrink-0 text-surface-500 dark:text-surface-400" />
              <span className="truncate">{c.label}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
