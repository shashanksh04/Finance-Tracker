import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, Mic, Search } from 'lucide-react';
import { VoiceQuickAdd } from '../VoiceQuickAdd';
import { Brand } from './Brand';
import { CommandBar } from './CommandBar';

const isMac = /Mac|iPhone|iPad/.test(navigator.platform);

export function TopBar({ unreadCount }: { unreadCount: number }) {
  const [searching, setSearching] = useState(false);
  const [showVoiceAdd, setShowVoiceAdd] = useState(false);
  const closeVoiceAdd = useCallback(() => setShowVoiceAdd(false), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearching((open) => !open);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  return (
    <>
      <header className="pt-safe flex-shrink-0">
        <div className="w-full max-w-7xl mx-auto flex items-center gap-2.5 px-4 sm:px-6 lg:px-8 pt-3 pb-2 lg:pt-5">
          <Link to="/" className="lg:hidden mr-auto inline-flex items-center min-h-[44px] rounded-xl"><Brand /></Link>
          <button type="button" onClick={() => setSearching(true)}
            className="hidden lg:flex items-center gap-3 w-full max-w-md min-h-[46px] mr-auto pl-4 pr-2.5 rounded-full bg-white dark:bg-surface-900 shadow-soft dark:shadow-soft-dark text-[15px] text-surface-500 dark:text-surface-400">
            <Search aria-hidden="true" className="w-[18px] h-[18px]" />
            <span className="flex-1 text-left">Search or ask Copilot</span>
            <kbd className="px-2 py-0.5 rounded-lg bg-surface-100 dark:bg-surface-800 font-sans text-[13px]">{isMac ? '⌘K' : 'Ctrl K'}</kbd>
          </button>
          <button type="button" onClick={() => setSearching(true)} aria-label="Search or ask Copilot" className="icon-btn lg:hidden">
            <Search aria-hidden="true" className="w-5 h-5" />
          </button>
          <button type="button" onClick={() => setShowVoiceAdd(true)} aria-label="Add by voice" title="Add by voice" className="icon-btn">
            <Mic aria-hidden="true" className="w-5 h-5" />
          </button>
          <Link to="/alerts" aria-label={unreadCount ? `Alerts, ${unreadCount} new` : 'Alerts'} title="Alerts" className="icon-btn">
            <Bell aria-hidden="true" className="w-5 h-5" />
            {unreadCount > 0 && <span className="absolute top-2 right-2.5 w-2.5 h-2.5 rounded-full bg-red-600 dark:bg-red-400" />}
          </Link>
        </div>
      </header>
      {searching && <CommandBar onClose={() => setSearching(false)} />}
      {showVoiceAdd && <VoiceQuickAdd onClose={closeVoiceAdd} />}
    </>
  );
}
