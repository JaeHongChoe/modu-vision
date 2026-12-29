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
import { useCheckingAction } from '../api/useOnePress';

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

/* ---------- 알림의 자리: 사진 위에 놓지 않는다 ---------- */

/** 사진이 놓이는 상자. 알림은 이 위에 뜨지 않는다. */
const PHOTOS = '.zs-viewport, [data-photo-box]';
/** 사진을 피해 옮길 때 함께 비켜 가는 것: 확정 단추와 그 안내, 방금 확정한 줄. 늘 있는 키 안내는 잠시 가려도 된다. */
const KEEP_CLEAR =
  '.review-opinion, .review-decide, .decide-definition, .review-info :is(a, button, label), .review-last:not(.no-last), .review-side form, .decide-armed, .decide-buttons, .decide-status, [data-keep-clear]';
/** 사진 옆 칸이 이보다 좁으면 알림을 두지 않는다 */
const MIN_STRIP = 240;

export interface NoticeBox {
  left: number;
  top: number;
  right: number;
  bottom: number;
}
/** 화면 끝에서의 간격 (CSS left, right, bottom) */
export interface NoticeSpot {
  left: number;
  right: number;
  bottom: number;
}

const overlap = (a: NoticeBox, b: NoticeBox) =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

/**
 * 알림을 둘 자리. 늘 쓰던 오른쪽 아래가 사진과 겹치지 않으면 그대로 두고, 겹치면 사진의 오른쪽, 왼쪽, 위, 아래 차례로
 * 사진과 확정 단추를 모두 피하는 첫 자리를 고른다. measure는 그 너비로 그렸을 때의 알림 크기, base는 높이에 따른
 * 아래 여백(아래 막대를 피한 값)이다. 피할 곳이 없으면 사진을 가장 적게 가리는 자리를 쓴다.
 */
export function noticeSpot(
  win: { width: number; height: number },
  measure: (width: number) => { width: number; height: number },
  photos: readonly NoticeBox[],
  clear: readonly NoticeBox[],
  base: (height: number) => number,
): NoticeSpot {
  const usual = { left: BASE_GAP, right: BASE_GAP };
  const place = (side: { left: number; right: number }, at: (height: number) => number) => {
    const size = measure(win.width - side.left - side.right);
    const bottom = at(size.height);
    const right = win.width - side.right;
    const foot = win.height - bottom;
    const box = { left: right - size.width, right, top: foot - size.height, bottom: foot };
    return { spot: { ...side, bottom }, box };
  };
  const first = place(usual, base);
  const covered = (box: NoticeBox) => photos.reduce((sum, p) => sum + overlap(box, p), 0);
  const inside = (box: NoticeBox) => box.top >= BAR_GAP && box.bottom <= win.height - BAR_GAP;
  const free = (box: NoticeBox) => !clear.some((c) => overlap(box, c));
  if (covered(first.box) === 0 && free(first.box)) return first.spot;
  // 사진을 아직 읽지 못한 동안에도 사유와 마감 단추를 비켜 간다.
  const photo = (photos.length ? photos : clear).reduce((a, b) => ({
    left: Math.min(a.left, b.left),
    top: Math.min(a.top, b.top),
    right: Math.max(a.right, b.right),
    bottom: Math.max(a.bottom, b.bottom),
  }));
  const tries = [first];
  for (const side of [
    { left: photo.right + BAR_GAP, right: BASE_GAP },
    { left: BASE_GAP, right: win.width - photo.left + BAR_GAP },
  ]) {
    if (win.width - side.left - side.right < MIN_STRIP) continue;
    tries.push(place(side, base));
    // 그 칸의 아래쪽에 확정 단추가 있으면 단추 바로 위. 거기에도 비켜 갈 것이 있으면 그 위로 하나씩 올라간다.
    for (const top of clear.map((c) => c.top).sort((a, b) => b - a))
      tries.push(place(side, () => win.height - top + BAR_GAP));
  }
  tries.push(place(usual, () => win.height - photo.top + BAR_GAP));
  tries.push(place(usual, (height) => win.height - photo.bottom - BAR_GAP - height));
  // 옆 칸 전체가 판정 양식이면 그 왼쪽 위도 살핀다. 사진과 단추를 함께 피할 수
  // 없을 때도 누를 곳과 두 번째 누름의 안내를 먼저 남긴다.
  if (clear.length) {
    const right = win.width - Math.min(...clear.map((c) => c.left)) + BAR_GAP;
    if (win.width - right - BASE_GAP >= MIN_STRIP)
      tries.push(place({ left: BASE_GAP, right }, (h) => win.height - BAR_GAP - h));
    tries.push(place(usual, (h) => win.height - BAR_GAP - h));
  }
  const apart = tries.filter((t) => inside(t.box) && free(t.box));
  return (
    apart.find((t) => covered(t.box) === 0) ??
    (apart.length ? apart : tries).reduce((a, b) =>
      inside(b.box) && covered(b.box) < covered(a.box) ? b : a,
    )
  ).spot;
}

/** 지금 창 안에 보이는 상자들. 위에 뜨는 창(dialog) 안의 사진은 알림보다 위에 있으므로 세지 않는다. */
function visibleBoxes(selector: string): NoticeBox[] {
  const out: NoticeBox[] = [];
  for (const el of document.querySelectorAll<HTMLElement>(selector)) {
    if (!el.matches('.dialog-base') && el.closest('[role="dialog"], [role="alertdialog"]'))
      continue;
    const r = el.getBoundingClientRect();
    const box = {
      left: Math.max(0, r.left),
      top: Math.max(0, r.top),
      right: Math.min(document.documentElement.clientWidth, r.right),
      bottom: Math.min(window.innerHeight, r.bottom),
    };
    if (box.right > box.left && box.bottom > box.top) out.push(box);
  }
  return out;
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
  const checking = useCheckingAction();
  const tray = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const node = tray.current;
    if (!node || (!checking && (!toast || toast.announce))) return;
    const notices = Array.from(node.querySelectorAll('.toast'));
    // 가져오기 알림 뒤에 다음 단계 막대가 생겨도 첫 화면부터 단추를 가리지 않는다.
    // 위치만 바뀌므로 다시 렌더링을 기다리지 않고 그리기 전에 맞춘다.
    // 서랍에서 시작한 작업의 접수 안내도 서랍 뒤에 숨지 않도록 한다.
    const keepClear = checking ? `${KEEP_CLEAR}, .dialog-base` : KEEP_CLEAR;
    const watched = new Set<Element>();
    const size = new ResizeObserver(() => place());
    const place = () => {
      const measure = (width: number) => {
        node.style.left = 'auto';
        node.style.right = '0';
        node.style.width = `${width}px`;
        return {
          width: Math.max(...notices.map((notice) => notice.getBoundingClientRect().width)),
          height: node.getBoundingClientRect().height,
        };
      };
      const spot = noticeSpot(
        { width: document.documentElement.clientWidth, height: window.innerHeight },
        measure,
        visibleBoxes(PHOTOS),
        visibleBoxes(keepClear),
        toastBottom,
      );
      node.style.width = 'auto';
      node.style.left = `${spot.left}px`;
      node.style.right = `${spot.right}px`;
      node.style.bottom = `${spot.bottom}px`;
      // 사진 칸의 크기만 바뀌어도 자리를 다시 고른다
      for (const el of document.querySelectorAll(`${PHOTOS}, ${keepClear}`))
        if (!watched.has(el)) {
          watched.add(el);
          size.observe(el);
        }
    };
    place();
    const content = new MutationObserver(place);
    content.observe(document.body, { childList: true, subtree: true });
    size.observe(document.body);
    size.observe(node);
    // 한 줄인 채로 글만 길어지면 바깥 칸의 크기는 그대로다
    for (const notice of notices) size.observe(notice);
    // 옆 칸처럼 안쪽에서 스크롤되는 곳도 확정 단추를 옮긴다
    window.addEventListener('scroll', place, { passive: true, capture: true });
    window.addEventListener('resize', place);
    return () => {
      content.disconnect();
      size.disconnect();
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [toast, checking]);
  const value = useMemo(() => show, [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        className="toasts"
        data-checking={checking ? '' : undefined}
        aria-live="polite"
        ref={tray}
      >
        {checking && (
          <div className="toast" role="status" data-over-photo="">
            {checking}
          </div>
        )}
        {toast && (
          <div
            key={toast.id}
            className={toast.announce ? 'sr' : 'toast'}
            role="status"
            // 피할 곳이 없어 사진을 덮으면 그 자리는 본 것으로 세지 않는다
            data-over-photo={toast.announce ? undefined : ''}
          >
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
