import { useCallback, useLayoutEffect, useRef, useState, type RefObject } from 'react';

/**
 * 편집기 양옆 칸(왼쪽 사진 띠, 오른쪽 편집 칸)을 접고 펴는 상태.
 *
 * 사진 칸은 창 폭의 PHOTO_SHARE 이상이어야 한다(1366×768에서 도우미 창을 열어도). 사람이 정하지 않았으면 편집기 폭으로
 * 정한다: 두 칸을 다 펴도 사진 칸이 충분하면 펴고, 아니면 오른쪽 칸부터 접어 좁은 띠(rail)로 둔다. 사람이 단추로 바꾸면
 * 그 선택을 이 브라우저에 기억한다. 선택이 자동으로 정해지는 값과 같아지면 기억을 지워 다시 자동을 따른다.
 */
export type PanelState = 'open' | 'closed';
export type PanelChoice = PanelState | null;

/** 사진 칸이 차지해야 하는 창 폭의 비율 */
export const PHOTO_SHARE = 0.55;
/** 이 폭 이하에서는 칸이 위아래로 쌓이므로 접지 않는다 (workscreen.css의 1061px 경계) */
export const STACKED_BELOW = 1061;
/** 접힌 칸(rail)의 폭과 칸 사이 간격 (editor-frame.css와 맞춘다) */
export const RAIL = 44;
export const GAP = 16;

export type PanelWidths = (viewport: number) => { strip: number; side: number };

/** 박스·마스크 편집기의 펼친 칸 폭 (editor-frame.css와 맞춘다) */
export const panelWidths: PanelWidths = (viewport) =>
  viewport >= 1600 ? { strip: 168, side: 340 } : { strip: 148, side: 320 };

/** 문자 읽기 편집기: 사진 띠가 없고 오른쪽 칸만 있다 */
export const readingWidths: PanelWidths = (viewport) => ({
  strip: 0,
  side: viewport >= 1600 ? 400 : 360,
});

/** 사람이 정하지 않았을 때의 상태. width: 편집기(.det) 폭, viewport: 창 폭. */
export function autoPanels(
  width: number,
  viewport: number,
  widths: PanelWidths = panelWidths,
): { strip: PanelState; side: PanelState } {
  if (viewport < STACKED_BELOW || width <= 0) return { strip: 'open', side: 'open' };
  const { strip, side } = widths(viewport);
  const need = PHOTO_SHARE * viewport;
  const photo = (s: number, d: number) => width - s - d - (s > 0 ? GAP : 0) - (d > 0 ? GAP : 0);
  if (photo(strip, side) >= need) return { strip: 'open', side: 'open' };
  if (photo(strip, RAIL) >= need || strip === 0) return { strip: 'open', side: 'closed' };
  return { strip: 'closed', side: 'closed' };
}

const KEY = 'mv-editor-panels';
type Stored = { strip?: PanelState; side?: PanelState };

function readStored(key: string): Stored {
  try {
    const v = JSON.parse(localStorage.getItem(key) ?? '{}') as Stored;
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}
function writeStored(key: string, v: Stored) {
  try {
    if (!v.strip && !v.side) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(v));
  } catch {
    /* 저장소를 못 쓰면 이번 화면에서만 따른다 */
  }
}

/** 단추를 눌렀을 때 새로 기억할 값: 자동과 같아지면 기억을 지운다 */
export function nextChoice(current: PanelState, auto: PanelState): PanelChoice {
  const next: PanelState = current === 'open' ? 'closed' : 'open';
  return next === auto ? null : next;
}

/**
 * ref: 편집기 전체(.det) 요소. widths·key를 주면 다른 편집기(문자 읽기)가 같은 규칙을 쓴다.
 */
export function useEditorPanels(
  ref: RefObject<HTMLElement>,
  { widths = panelWidths, key = KEY }: { widths?: PanelWidths; key?: string } = {},
) {
  const [size, setSize] = useState({ width: 0, viewport: 0 });
  const [stored, setStored] = useState<Stored>(() => readStored(key));

  // 편집기 요소는 사진 목록을 받은 뒤에야 생길 수 있다. 렌더마다 요소가 바뀌었는지 보고 다시 잰다.
  const watched = useRef<{ el: HTMLElement; stop: () => void } | null>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (watched.current?.el === el) return;
    watched.current?.stop();
    watched.current = null;
    if (!el) return;
    const measure = () => {
      const next = { width: el.getBoundingClientRect().width, viewport: window.innerWidth };
      setSize((s) => (s.width === next.width && s.viewport === next.viewport ? s : next));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    window.addEventListener('resize', measure);
    watched.current = {
      el,
      stop: () => {
        ro.disconnect();
        window.removeEventListener('resize', measure);
      },
    };
  });
  useLayoutEffect(
    () => () => {
      watched.current?.stop();
      watched.current = null;
    },
    [],
  );

  const auto = autoPanels(size.width, size.viewport, widths);
  const stacked = size.viewport > 0 && size.viewport < STACKED_BELOW;
  const strip: PanelState = stacked ? 'open' : (stored.strip ?? auto.strip);
  const side: PanelState = stacked ? 'open' : (stored.side ?? auto.side);

  const toggle = useCallback(
    (which: 'strip' | 'side') => {
      setStored((s) => {
        const current = s[which] ?? auto[which];
        const choice = nextChoice(current, auto[which]);
        const next: Stored = { ...s };
        if (choice) next[which] = choice;
        else delete next[which];
        writeStored(key, next);
        return next;
      });
    },
    [auto, key],
  );

  return {
    strip,
    side,
    /** 칸이 위아래로 쌓이는 좁은 화면이면 접기 단추를 보이지 않는다 */
    collapsible: !stacked,
    toggleStrip: () => toggle('strip'),
    toggleSide: () => toggle('side'),
  };
}
