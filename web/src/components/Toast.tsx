import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useLocation } from 'react-router-dom';

/** 알림 옆의 단추 하나 (예: 되돌리기). 단추가 있으면 알림이 더 오래 남는다. */
export interface ToastAction {
  label: string;
  run: () => void;
}

type ShowToast = (message: string, action?: ToastAction, scope?: 'announce' | 'page') => void;

/**
 * 화면 아래에 붙는 막대(다음 단계 막대, 선택한 사진 막대, 둘을 함께 담은 받침). 알림이 이 막대의 글자를 가리지 않게 그 위에 띄운다.
 * 편집기(박스·마스크)의 다음 단계 막대는 붙어 있지 않아도 편집기가 화면 높이를 채워 화면 아래에 닿으므로 함께 본다.
 */
const BOTTOM_BARS = '.footdock, .footbar, .selbar, [data-bottom-bar]';
/** 알림의 기본 아래 여백과 막대 위 간격 (tokens.css의 --s-5, --s-2) */
const BASE_GAP = 24;
const BAR_GAP = 8;

/** 지금 화면 아래쪽에 보이는 막대 중 가장 높은 막대의 윗변에서 BAR_GAP만큼 띄운 아래 여백 */
export function toastBottom(height = 0): number {
  const h = window.innerHeight;
  let bottom = BASE_GAP;
  for (const bar of document.querySelectorAll<HTMLElement>(BOTTOM_BARS)) {
    const r = bar.getBoundingClientRect();
    // 창 끝에 닿지 않아도 알림 높이 안에 들어오는 막대가 있다.
    if (r.height === 0 || r.top >= h || r.bottom < h - BASE_GAP - height - BAR_GAP) continue;
    bottom = Math.max(bottom, h - r.top + BAR_GAP);
  }
  return Math.ceil(bottom);
}

type ShowDismissibleToast = (...args: Parameters<ShowToast>) => () => void;
const ToastContext = createContext<ShowDismissibleToast>(() => () => undefined);

/** 자신이 띄운 알림만 지운다. 그 뒤에 뜬 오류나 다른 작업의 알림에는 영향이 없다. */
export const useDismissibleToast = (): ShowDismissibleToast => useContext(ToastContext);

export const useToast = (): ShowToast => useContext(ToastContext);

/** 사진을 저장했을 때의 안내가 다음 학습 화면에 남지 않도록 한다. */
export function usePageToast() {
  const show = useToast();
  return useCallback(
    (message: string, action?: ToastAction) => show(message, action, 'page'),
    [show],
  );
}

/** 알림은 한 번에 하나만, 3.2초(단추가 있으면 8초) 뒤 사라진다. 읽기 프로그램에는 aria-live로 알린다. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const [visible, setToast] = useState<{
    id: number;
    message: string;
    action?: ToastAction;
    page?: string;
    announce: boolean;
  } | null>(null);
  const toast = visible?.page && visible.page !== pathname ? null : visible;
  const seq = useRef(0);
  const show = useCallback<ShowDismissibleToast>(
    (message, action, scope) => {
      const id = ++seq.current;
      setToast({
        id,
        message,
        action,
        page: scope === 'page' ? pathname : undefined,
        announce: scope === 'announce',
      });
      return () => setToast((current) => (current?.id === id ? null : current));
    },
    [pathname],
  );
  useEffect(() => {
    if (visible && !toast) setToast(null);
  }, [visible, toast]);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.action ? 8000 : 3200);
    return () => clearTimeout(t);
  }, [toast]);
  const tray = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const node = tray.current;
    if (!toast || toast.announce || !node) return;
    // 가져오기 알림 뒤에 다음 단계 막대가 생겨도 첫 화면부터 단추를 가리지 않는다.
    // 위치만 바뀌므로 다시 렌더링을 기다리지 않고 그리기 전에 맞춘다.
    const place = () => {
      node.style.bottom = `${toastBottom(node.offsetHeight)}px`;
    };
    place();
    const content = new MutationObserver(place);
    content.observe(document.body, { childList: true, subtree: true });
    const size = new ResizeObserver(place);
    size.observe(document.body);
    size.observe(node);
    window.addEventListener('scroll', place, { passive: true });
    window.addEventListener('resize', place);
    return () => {
      content.disconnect();
      size.disconnect();
      window.removeEventListener('scroll', place);
      window.removeEventListener('resize', place);
    };
  }, [toast]);
  const value = useMemo(() => show, [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite" ref={tray}>
        {toast && (
          <div key={toast.id} className={toast.announce ? 'sr' : 'toast'} role="status">
            {toast.message}
            {toast.action && (
              <button
                type="button"
                className="toast-action"
                onClick={() => {
                  toast.action?.run();
                  setToast(null);
                }}
              >
                {toast.action.label}
              </button>
            )}
          </div>
        )}
      </div>
    </ToastContext.Provider>
  );
}
