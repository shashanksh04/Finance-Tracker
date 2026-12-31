import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export type Theme = 'light' | 'dark' | 'device';

const device = window.matchMedia('(prefers-color-scheme: dark)');

interface ThemeState {
  /** What is on screen now. */
  darkMode: boolean;
  /** Follow the device instead of a fixed choice. */
  matchDevice: boolean;
  setTheme: (theme: Theme) => void;
}

/** Also colours the iPhone status bar to match the top bar. */
export function applyTheme(dark: boolean) {
  document.documentElement.classList.toggle('dark', dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0D1012' : '#F8FBFA');
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      darkMode: false,
      matchDevice: false,
      setTheme: (theme) => {
        const matchDevice = theme === 'device';
        const darkMode = matchDevice ? device.matches : theme === 'dark';
        applyTheme(darkMode);
        set({ darkMode, matchDevice });
      },
    }),
    { name: 'theme-storage', partialize: (s) => ({ darkMode: s.darkMode, matchDevice: s.matchDevice }) }
  )
);

/** Before the first paint, and again whenever the device switches. */
export function startTheme() {
  const follow = () => { if (useThemeStore.getState().matchDevice) useThemeStore.getState().setTheme('device'); };
  applyTheme(useThemeStore.getState().darkMode);
  follow();
  device.addEventListener('change', follow);
}
