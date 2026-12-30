import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface ThemeState {
  darkMode: boolean;
  toggleDarkMode: () => void;
  setDarkMode: (on: boolean) => void;
}

/** Also colours the iPhone status bar to match the top bar. */
export function applyTheme(dark: boolean) {
  document.documentElement.classList.toggle('dark', dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0f172a' : '#ffffff');
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      darkMode: false,
      toggleDarkMode: () => set((s) => {
        const next = !s.darkMode;
        applyTheme(next);
        return { darkMode: next };
      }),
      setDarkMode: (on) => {
        applyTheme(on);
        set({ darkMode: on });
      },
    }),
    { name: 'theme-storage', partialize: (s) => ({ darkMode: s.darkMode }) }
  )
);
