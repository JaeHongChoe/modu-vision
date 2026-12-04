import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

type ShowToast = (message: string) => void;
const ToastContext = createContext<ShowToast>(() => undefined);

export const useToast = (): ShowToast => useContext(ToastContext);

/** 알림은 한 번에 하나만, 3.2초 뒤 사라진다. 읽기 프로그램에는 aria-live로 알린다. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ id: number; message: string } | null>(null);
  const seq = useRef(0);
  const show = useCallback<ShowToast>((message) => {
    seq.current += 1;
    setToast({ id: seq.current, message });
  }, []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3200);
    return () => clearTimeout(t);
  }, [toast]);
  const value = useMemo(() => show, [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite">
        {toast && (
          <div key={toast.id} className="toast" role="status">
            {toast.message}
          </div>
        )}
      </div>
    </ToastContext.Provider>
  );
}
