import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

export type ThemeMode = 'auto' | 'light' | 'dark';
const KEY = 'mv-theme';

interface ThemeValue {
  mode: ThemeMode;
  cycle: () => void;
}
const ThemeContext = createContext<ThemeValue>({ mode: 'auto', cycle: () => undefined });
export const useTheme = (): ThemeValue => useContext(ThemeContext);

function readStored(): ThemeMode {
  try {
    const v = localStorage.getItem(KEY);
    if (v === 'light' || v === 'dark' || v === 'auto') return v;
  } catch {
    /* 저장소를 못 쓰면 자동으로 */
  }
  return 'auto';
}

/** 화면 밝기: 자동 → 밝게 → 어둡게. html의 data-theme로 토큰을 바꾼다. */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<ThemeMode>(readStored);
  useEffect(() => {
    const root = document.documentElement;
    if (mode === 'auto') root.removeAttribute('data-theme');
    else root.setAttribute('data-theme', mode);
    try {
      localStorage.setItem(KEY, mode);
    } catch {
      /* 무시 */
    }
  }, [mode]);
  const cycle = useCallback(
    () => setMode((m) => (m === 'auto' ? 'light' : m === 'light' ? 'dark' : 'auto')),
    [],
  );
  const value = useMemo(() => ({ mode, cycle }), [mode, cycle]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}
