import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { copilotApi } from '../services/api';
import type { ProposedAction } from '../types';
import { useAuthStore } from './authStore';

export type ChatItem =
  | { id: number; role: 'user'; content: string }
  | { id: number; role: 'assistant'; content: string }
  | { id: number; role: 'action'; action: ProposedAction; state: 'open' | 'done' | 'discarded' };

interface CopilotState {
  items: ChatItem[];
  sessionId?: string;
  busy: boolean;
  /** What Copilot is doing before the first words arrive. */
  status: string;
  /** The answer so far. */
  partial: string;
  voice: boolean;
  readAloud: boolean;
  /** Resolves with the answer, or null if there was none. Goes on while other pages are open. */
  send: (text: string) => Promise<string | null>;
  settle: (actionId: string, state: 'done' | 'discarded') => void;
  startOver: () => void;
}

const EMPTY = { items: [], sessionId: undefined, busy: false, status: '', partial: '' };
const LOST = "I couldn't connect just now. Nothing was changed. Please try again.";
const NOTHING = "I couldn't find an answer to that. Try asking in another way.";
let running: AbortController | null = null;
let nextId = 1;

/** The chat, kept while moving between pages and forgotten on reload or sign-out. */
export const useCopilotStore = create<CopilotState>()(persist((set, get) => ({
  ...EMPTY,
  voice: false,
  readAloud: true,
  send: (text) => new Promise((resolve) => {
    const message = text.trim();
    if (!message || get().busy) { resolve(null); return; }
    set((s) => ({ items: [...s.items, { id: nextId++, role: 'user', content: message }], busy: true, status: '', partial: '' }));
    let actions: ProposedAction[] = [];
    let ended = false;
    let mine: AbortController | null = null;
    const isOld = () => mine !== null && mine !== running;
    const end = (content: string, answered: boolean) => {
      if (ended || isOld()) { resolve(null); return; }
      ended = true;
      running = null;
      set((s) => ({
        items: [...s.items, { id: nextId++, role: 'assistant', content }, ...actions.map((action): ChatItem => ({ id: nextId++, role: 'action', action, state: 'open' }))],
        busy: false, status: '', partial: '',
      }));
      resolve(answered ? content : null);
    };
    const finish = () => end(get().partial || (actions.length ? "Here's what I'll do. Is this right?" : NOTHING), !!get().partial);
    mine = running = copilotApi.chatStream({ message, session_id: get().sessionId },
      ({ type, content }) => {
        if (ended || isOld()) return;
        if (type === 'session_id') set({ sessionId: content });
        else if (type === 'status') set({ status: content });
        else if (type === 'token') set((s) => ({ partial: s.partial + content }));
        else if (type === 'reply') set({ partial: content });
        else if (type === 'actions' && Array.isArray(content)) actions = content;
        else if (type === 'error') end(content, false);
        else if (type === 'done') finish();
      },
      // Closed without "done": whatever arrived may be cut off.
      () => end(LOST, false),
      () => end(LOST, false),
    );
  }),
  settle: (actionId, state) => set((s) => ({ items: s.items.map((i) => (i.role === 'action' && i.action.id === actionId ? { ...i, state } : i)) })),
  startOver: () => {
    running?.abort();
    running = null;
    set(EMPTY);
  },
}), { name: 'copilot-voice', partialize: (s) => ({ voice: s.voice, readAloud: s.readAloud }) }));

// The next person on this device must not see this chat.
useAuthStore.subscribe((now, before) => { if (now.user?.id !== before.user?.id) useCopilotStore.getState().startOver(); });
