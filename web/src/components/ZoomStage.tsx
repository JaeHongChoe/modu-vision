import { pageCovered } from '../domain/reviewKeys';
import {
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type Ref,
} from 'react';
import '../styles/zoom.css';
import * as Z from '../domain/zoom';
import * as V from '../domain/stageView';
import { MoveCount } from '../domain/moveCount';
import { keyName } from '../domain/reviewKeys';
import {
  blockOf,
  cachedBlock,
  imagePixels,
  loadBlock,
  valueIn,
  type PixelSource,
} from '../domain/pixels';
import { stage as S } from '../messages.stage';
import { viewer as M } from '../messages.viewer';
import { pixel as PX } from '../messages.workscreen';
import { Button } from './Button';
import { lookAt, newNet, type Look } from './stageLook';

/* ---------- 같은 사진을 다른 편집 칸으로 바꿔 열 때 보던 배율·위치를 이어 간다 ---------- */

/** 바로 앞에 닫은 칸의 것만 둔다: 다른 사진을 열면 잊으므로, 돌아온 사진도 맞춤으로 열린다. */
let handedOver: { key: string; view: Z.View; vp: Z.Size } | null = null;

/* ---------- 사람이 마지막으로 쓴 배율·자리 (화면 이름마다 하나). 스스로 적용하지 않고 청할 때만 쓴다. ---------- */

const lastPlaces = new Map<string, V.Place>();

/* ---------- 뷰어 ---------- */

export interface ZoomTiles {
  grid: Z.TileGrid;
  url: (tile: Z.Tile) => string;
}

/** 화면이 부를 수 있는 사진 보기의 함수와 값 (`stageRef`) */
export interface StageHandle {
  /** 지금 이 순간의 값. 확정을 누른 순간에 읽는다. askedScale을 주지 않으면 needed의 배율로 답한다. */
  values: (askedScale?: number) => V.StageValues;
  /**
   * 사람이 사진을 움직이거나 배율을 바꿀 때마다 달라지는 번호 (goTo처럼 화면이 부른 것도 든다). 칸의 크기가 달라지거나
   * 원본 크기를 알게 되어 사진을 다시 놓은 것은 들지 않는다. 다른 사진 보기의 번호와는 같아지지 않는다.
   */
  moves: () => number;
  /** 정한 배율로 간다. 배율은 values()와 같은 뜻이라 브라우저를 50%로 보면 화면에는 두 배로 보인다. 자리(원본 픽셀)를 주면 그 가운데로, 아니면 사진 가운데로. 원본 크기를 모르면 false */
  goTo: (scale: number, area?: V.Box | null) => boolean;
  /** 이 화면에서 마지막으로 쓴 배율과 자리로 간다. 쓴 적이 없으면 false */
  backToLast: () => boolean;
  /** 지금 배율로 다음 부분을 보인다. 마지막 부분 다음에는 맞춤으로 돌아간다. 맞춤에서는 아무것도 하지 않는다. */
  nextPart: () => 'part' | 'fitted' | 'none';
  fit: () => void;
  /**
   * 이 사진에서 받지 못한 원본(조각이나 원본 사진)을 지금 어디를 보든 모두 다시 청한다. 청할 것이 있었으면 true.
   * 받지 못했던 부분이 다 오면 originalNotSeen이 풀리고, 또 받지 못하면 그대로다.
   */
  retryOriginal: () => boolean;
  /**
   * 이 배율에 필요한 해상도의 그림이 더 올 것이 없다: 그려진 그림이 모자라는데 받을 원본이 없거나, 받은 원본도 모자란다.
   * 이 배율로는 기다려도 본 것으로 세지 않는다. 받지 못한 원본은 values()의 originalNotSeen이 말한다.
   */
  nothingSharper: () => boolean;
  /**
   * 아직 답이 없는 원본 사진을 청한 때 (performance.now). 청하지 않았거나 답이 왔으면 null이다.
   * 조각으로 받는 원본은 청한 때가 조각마다 달라 null이다.
   */
  originalAskedAt: () => number | null;
}

export interface ZoomStageProps {
  /** 원본 픽셀 크기. 모르면 null이고, 바탕 사진의 크기를 쓴다. */
  image: Z.Size | null;
  /** 크기를 모르는 바탕 사진이 원본 해상도의 무손실 사진일 때만 사용한다. */
  losslessSource?: boolean;
  /** 원본 크기는 알지만 이 화면에는 미리 보기만 제공되는 사진. */
  previewOnly?: boolean;
  /** 처음 열 때 확대할 영역. 사용자가 맞춤을 누르면 사진 전체를 보여 준다. */
  initialFrame?: Z.Size & { x: number; y: number };
  /** 바탕 사진. 없으면 children이 사진까지 그린다 (예: 이상 영역 겹침). */
  src?: string;
  /** 색 표시 사본은 바탕과 원본 조각을 그대로 둔 채 겹친다. */
  paintSrc?: string;
  paintTile?: ZoomTiles['url'];
  /** 바탕 사진의 긴 변 픽셀 (줄인 사진이면 원본보다 작다). 모르면 원본과 같다고 본다. */
  baseLongSide?: number;
  /** 원본 해상도 사진: 바탕보다 고운 배율이 되면 위에 겹친다. */
  detailSrc?: string;
  /** 원본 해상도 조각: 바탕보다 고운 배율이 되면 보이는 자리만 받는다. */
  tiles?: ZoomTiles | null;
  alt: string;
  /** 화면 읽기 프로그램이 읽는 사진 이름 */
  name: string;
  /**
   * view: 끌면 이동한다. editor: 끌기는 그리기이므로 스페이스를 누른 채 끌거나 가운데 단추로 끌어야 이동한다.
   */
  mode?: 'view' | 'editor';
  /** 이 값이 바뀌면 (다른 사진) 맞춤으로 돌아간다 */
  resetKey?: string;
  /** 화면 이름. 마지막으로 쓴 배율·자리를 이 이름으로 둔다. 밝기·대비는 어디에도 두지 않는다. */
  adjustScope: string;
  /** 부모 높이를 채운다 (크게 보기, 한 장씩 확인). 아니면 사진 비율로 높이를 정한다. */
  fill?: boolean;
  /** 사진 위에 겹치는 것 (박스, 표시). 원본 좌표를 백분율로 놓으면 어느 배율에서나 맞는다. */
  children?: ReactNode;
  /** 이동·핀치가 시작됐다 (편집기는 그리던 것을 취소한다) */
  onGestureStart?: () => void;
  onImageError?: () => void;
  /** 바탕 사진을 받았다 */
  onImageLoad?: () => void;
  /** 도구 막대 오른쪽 끝에 붙는 것 */
  toolbarEnd?: ReactNode;
  className?: string;
  /** 도구 막대 아래 줄에 쓰는 사진 설명 */
  caption?: ReactNode;
  /** 포인터 아래 원본 픽셀 값을 읽는 방법 (없으면 좌표만 보인다) */
  pixels?: PixelSource | null;
  /**
   * 같은 키의 뷰어가 다시 열리면 보던 가운데와 배율을 이어 간다 (예: 편집기 ↔ 보조 도구).
   * 사진마다 다른 키를 준다. 손대지 않은 맞춤 상태는 기억하지 않는다.
   */
  rememberKey?: string;
  /**
   * 편집기: 사진 칸 크기가 바뀌지 않게 한다. 밝기·대비 칸과 조정 표시는 사진 위에 겹쳐 뜨고,
   * notice(안내 줄)도 사진 아래쪽에 겹친다. 표시를 숨기거나 안내가 바뀌어도 사진이 움직이지 않는다.
   */
  stable?: boolean;
  /** stable일 때 사진 아래쪽에 겹치는 짧은 안내 (누르기를 가로막지 않는다) */
  notice?: ReactNode;
  stageRef?: Ref<StageHandle>;
  /** 필요한 배율(원본 픽셀 하나의 브라우저 픽셀)과, 있으면 모델이 표시한 자리(원본 픽셀). G 키가 쓴다. */
  needed?: { scale: number; area?: V.Box | null } | null;
  /**
   * 화면에 늘 보이는 표시를 위한 알림: 값이 바뀌고 0.1초 동안 움직임이 없으면 부른다.
   * 확정을 누른 순간의 값은 이것이 아니라 stageRef의 values()로 읽는다.
   */
  onValues?: (values: V.StageValues) => void;
}

const isTyping = (t: EventTarget | null) =>
  t instanceof HTMLElement &&
  (t.isContentEditable ||
    /^(TEXTAREA|SELECT)$/.test(t.tagName) ||
    (t instanceof HTMLInputElement &&
      !['checkbox', 'radio', 'range', 'button', 'submit'].includes(t.type)));

type Pt = { x: number; y: number };

/** 밝기·대비 막대가 스스로 쓰는 키. 나머지 키는 화면에 돌려준다. */
const SLIDER_KEYS = new Set([
  ...['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown'],
  ...['Tab', 'Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Fn'],
]);

const pixelRatio = () => window.devicePixelRatio || 1;
/** 장치 픽셀 비. 브라우저 확대가 바뀌면 창 크기도 바뀐 것으로 알린다. */
const usePixelRatio = () =>
  useSyncExternalStore(
    (notify) => {
      window.addEventListener('resize', notify);
      return () => window.removeEventListener('resize', notify);
    },
    pixelRatio,
    () => 1,
  );

/** 본 시간을 재는 간격 */
const LOOK_TICK_MS = 50;

/** 한 번에 더하는 시간의 한도. 늦게 온 눈금 하나가 보지 않은 시간을 채우지 않고, 0.4초가 되기 전에 가린 것을 여러 번 찾는다. */
const LOOK_MAX_MS = 100;
/** 도구 막대가 이보다 좁으면 원본 안내와 픽셀 값이 한 줄에 함께 들어가지 않는다 */
const TIGHT_TOOLBAR = 860;
/** 조각을 한 번에 이만큼만 청한다 (가운데에서 가까운 것부터) */
const TILES_AT_ONCE = 12;

/** 원본의 한 부분: 조각이면 단계와 자리로, 원본 사진 한 장이면 DETAIL로 안다. 주소는 표시를 켜고 끄면 바뀐다. */
const DETAIL = 'detail';
const partOf = (t: Z.Tile) => `${t.level}-${t.col}-${t.row}`;
/** 이 사진에서 받지 못한 부분 (조각은 자리까지)과, 그 가운데 다시 청해 둔 조각 */
interface Lost {
  photo: string;
  parts: ReadonlyMap<string, Z.Tile | null>;
  asking: ReadonlySet<string>;
}
const nothingLost = (photo: string): Lost => ({ photo, parts: new Map(), asking: new Set() });
const without = <T,>(set: ReadonlySet<T>, item: T) => new Set([...set].filter((x) => x !== item));

/**
 * 공통 사진 뷰어: 휠·끌기·핀치·키보드로 확대·이동하고, 밝기·대비(보기 전용)와 원본 픽셀 좌표를 보인다.
 * 사진은 원본 크기 × 배율로 배치하고 겹치는 것은 그 안에 백분율로 놓으므로, 화면 좌표 → 원본 좌표 변환이 배율과 무관하게
 * 정확하다. 확대하면 바탕보다 고운 원본(detailSrc) 또는 원본 조각(tiles)을 보이는 자리만 받는다.
 */
export function ZoomStage({
  image,
  losslessSource = false,
  previewOnly,
  initialFrame,
  src,
  paintSrc,
  paintTile,
  baseLongSide,
  detailSrc,
  tiles,
  alt,
  name,
  mode = 'view',
  resetKey,
  adjustScope,
  fill = false,
  children,
  onGestureStart,
  onImageError,
  onImageLoad,
  toolbarEnd,
  className,
  caption,
  pixels,
  rememberKey,
  stable = false,
  notice,
  stageRef,
  needed = null,
  onValues,
}: ZoomStageProps) {
  const viewportRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const [vp, setVp] = useState<Z.Size>({ width: 0, height: 0 });
  const [natural, setNatural] = useState<{ size: Z.Size; source: PixelSource | null } | null>(null);
  const size = image ?? natural?.size ?? null;
  const original = losslessSource ? size : image;
  /** 배율이 원본의 것인가. 아니면 배율을 %로 말하지 않는다. */
  const originalSizeKnown = Boolean(image) || losslessSource;
  /** 사진의 식별: 표시를 켜고 꺼 주소가 바뀌어도 같은 사진이다 */
  const photoKey = resetKey ?? src ?? '';
  const baseKey = `${resetKey ?? ''}:${src ?? ''}`;
  const pixelSource = image ? pixels : losslessSource ? natural?.source : null;
  const [view, setViewState] = useState<Z.View | null>(null);
  const viewRef = useRef<Z.View | null>(null);
  const sizeRef = useRef<Z.Size | null>(size);
  const vpRef = useRef(vp);
  sizeRef.current = size;
  vpRef.current = vp;
  /** 사용자가 배율·위치를 바꿨다 (창 크기가 바뀌어도 맞춤으로 돌아가지 않는다) */
  const touched = useRef(false);
  // 밝기·대비는 사진마다 원래대로 시작한다. 새 사진이 한 번이라도 앞 사진의 밝기로 그려지지 않게 그리는 중에 되돌린다.
  const [adjusting, setAdjusting] = useState({ photo: photoKey, value: Z.NEUTRAL });
  if (adjusting.photo !== photoKey) setAdjusting({ photo: photoKey, value: Z.NEUTRAL });
  const adjust = adjusting.photo === photoKey ? adjusting.value : Z.NEUTRAL;
  const setAdjust = (value: Z.Adjust) => setAdjusting({ photo: photoKey, value });
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [space, setSpace] = useState(false);
  const [panning, setPanning] = useState(false);
  /** 포인터가 사진 위에 있다 (스페이스 이동을 받을 때만 스페이스를 가로챈다) */
  const hover = useRef(false);
  const adjustId = useId();

  const rememberRef = useRef(rememberKey);
  rememberRef.current = rememberKey;
  const scopeRef = useRef(adjustScope);
  scopeRef.current = adjustScope;
  const corner = useRef<V.Corner>('bottom-right');
  /** 사진 아래쪽에 안내가 겹치는 화면에서는 전체 사진 그림을 왼쪽 아래에 두지 않는다 */
  const avoid = useRef<readonly V.Corner[]>([]);
  avoid.current = stable ? ['bottom-left'] : [];
  /** 다음 부분 보기의 차례. 배율이나 창 크기가 바뀌면 처음부터 다시 나눈다. */
  const tour = useRef<{ stops: V.TourStop[]; at: number; vp: Z.Size } | null>(null);
  const moves = useRef<MoveCount | null>(null);
  moves.current ??= new MoveCount();
  /** 사진을 놓는다. 사람이 한 일이 아니라 칸이나 사진의 크기가 달라져 다시 놓을 때만 바로 부른다. */
  const place = useCallback((next: Z.View, stop?: V.TourStop) => {
    const s = sizeRef.current;
    const box = vpRef.current;
    if (s && box.width > 0) {
      corner.current =
        stop?.corner ??
        V.overviewCorner(next, s, box, V.overviewSize(s, box), corner.current, avoid.current);
      // 차례로 넘긴 자리는 사람이 고른 자리가 아니므로 마지막 자리로 두지 않는다
      if (touched.current && !stop && V.isEnlarged(next, s, box))
        lastPlaces.set(scopeRef.current, V.placeOf(next, s, box));
    }
    viewRef.current = next;
    setViewState(next);
    const key = rememberRef.current;
    if (key) handedOver = touched.current ? { key, view: next, vp: box } : null;
  }, []);
  /** 사람이 사진을 움직였거나 배율을 바꿨다 */
  const setView = useCallback(
    (next: Z.View, stop?: V.TourStop) => {
      moves.current?.acted(viewRef.current, next);
      place(next, stop);
    },
    [place],
  );

  /* 보기 창 크기 */
  useLayoutEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    // clientHeight/Width는 소수점 아래를 반올림합니다. 맞춤에서 사진 가장자리가 잘리지 않게 실제 안쪽 크기를 씁니다.
    const read = () => {
      const { width, height } = el.getBoundingClientRect();
      setVp({ width, height });
    };
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  /* 다른 사진이면 맞춤으로, 원본 크기를 모르면 바탕 사진 크기를 다시 읽는다 */
  const lastReset = useRef(resetKey);
  useLayoutEffect(() => {
    if (lastReset.current === resetKey) return;
    lastReset.current = resetKey;
    touched.current = false;
    tour.current = null;
    corner.current = 'bottom-right';
    setNatural(null);
  }, [resetKey]);

  /* 크기가 정해지거나 창이 바뀌면: 손대지 않았으면 맞춤, 손댔으면 보던 가운데를 지킨다 */
  const lastVp = useRef<Z.Size | null>(null);
  const lastSize = useRef<Z.Size | null>(null);
  useLayoutEffect(() => {
    if (!size || vp.width <= 0 || vp.height <= 0) return;
    // 미리 보기로 연 뒤 원본 크기를 알게 되면 배율의 뜻이 바뀐다: 화면에 보이던 크기와 자리를 그대로 둔다.
    const was = lastSize.current;
    lastSize.current = size;
    if (was && was.width !== size.width && touched.current && viewRef.current)
      viewRef.current = {
        ...viewRef.current,
        scale: (viewRef.current.scale * was.width) / size.width,
      };
    const prev = viewRef.current;
    const before = lastVp.current;
    lastVp.current = vp;
    const kept = !prev && rememberKey && handedOver?.key === rememberKey ? handedOver : null;
    if (kept && kept.vp.width > 0) {
      // 다른 칸에서 보던 자리: 그 칸의 가운데가 이 칸의 가운데에 오도록 같은 배율로 놓는다.
      const c = Z.toImage(kept.view, { x: kept.vp.width / 2, y: kept.vp.height / 2 });
      touched.current = true;
      return place(
        Z.clampView(
          {
            scale: kept.view.scale,
            x: vp.width / 2 - c.x * kept.view.scale,
            y: vp.height / 2 - c.y * kept.view.scale,
          },
          size,
          vp,
        ),
      );
    }
    if (!prev && initialFrame) {
      touched.current = true;
      return place(Z.frameView(size, vp, initialFrame));
    }
    if (!touched.current || !prev) return place(Z.fitView(size, vp));
    if (before && (before.width !== vp.width || before.height !== vp.height)) {
      const c = Z.toImage(prev, { x: before.width / 2, y: before.height / 2 });
      return place(
        Z.clampView(
          {
            scale: prev.scale,
            x: vp.width / 2 - c.x * prev.scale,
            y: vp.height / 2 - c.y * prev.scale,
          },
          size,
          vp,
        ),
      );
    }
    place(Z.clampView(prev, size, vp));
    // resetKey가 바뀌면 touched가 풀려 맞춤으로 돌아간다.
  }, [size?.width, size?.height, vp.width, vp.height, resetKey, place]); // eslint-disable-line react-hooks/exhaustive-deps

  const fit = size && vp.width > 0 ? Z.fitScale(size, vp) : 1;

  const dpr = usePixelRatio();
  const dprRef = useRef(dpr);
  dprRef.current = dpr;
  const zoomTo = useCallback(
    (scale: number, at?: Pt) => {
      const s = sizeRef.current;
      const v = viewRef.current;
      const box = vpRef.current;
      if (!s || !v || box.width <= 0) return;
      touched.current = true;
      setView(Z.zoomTo(v, scale, at ?? { x: box.width / 2, y: box.height / 2 }, s, box));
    },
    [setView],
  );
  const zoomStep = useCallback(
    (direction: 1 | -1, at?: Pt) => {
      const v = viewRef.current;
      const s = sizeRef.current;
      if (!v || !s) return;
      // 도구 막대가 말하는 배율(본 것으로 치는 배율)이 100%, 150%처럼 딱 떨어지는 자리에 멈춘다
      const one = V.countedScale(1, dprRef.current);
      const fitted = Z.fitScale(s, vpRef.current) * one;
      zoomTo(Z.stepScale(v.scale * one, direction, fitted) / one, at);
    },
    [zoomTo],
  );
  const toFit = useCallback(() => {
    const s = sizeRef.current;
    if (!s || vpRef.current.width <= 0) return;
    touched.current = false;
    tour.current = null;
    setView(Z.fitView(s, vpRef.current));
  }, [setView]);
  /* 화면과 키가 함께 쓰는 함수 */
  const knownRef = useRef(originalSizeKnown);
  knownRef.current = originalSizeKnown;
  /** 100%로 보는 보기의 배율: goTo(1)과 같다. 원본 크기를 모르면 미리 보기 픽셀 하나가 브라우저 픽셀 하나인 배율이다. */
  const actualScale = useCallback(
    () => (knownRef.current ? 1 / V.countedScale(1, dprRef.current) : 1),
    [],
  );
  const toActual = useCallback((at?: Pt) => zoomTo(actualScale(), at), [zoomTo, actualScale]);
  const goTo = useCallback(
    (scale: number, area?: V.Box | null) => {
      const s = sizeRef.current;
      const box = vpRef.current;
      if (!s || !viewRef.current || box.width <= 0 || !knownRef.current || !(scale > 0))
        return false;
      const shown = scale / V.countedScale(1, dprRef.current);
      if (shown <= Z.fitScale(s, box)) toFit();
      else {
        touched.current = true;
        setView(V.viewAtScale(shown, area ?? null, s, box));
      }
      return true;
    },
    [setView, toFit],
  );
  const backToLast = useCallback(() => {
    const s = sizeRef.current;
    const box = vpRef.current;
    const place = lastPlaces.get(scopeRef.current);
    if (!s || !viewRef.current || box.width <= 0 || !place) return false;
    touched.current = true;
    setView(V.viewAtPlace(place, s, box));
    return true;
  }, [setView]);
  const nextPart = useCallback((): 'part' | 'fitted' | 'none' => {
    const s = sizeRef.current;
    const v = viewRef.current;
    const box = vpRef.current;
    if (!s || !v || box.width <= 0 || !V.isEnlarged(v, s, box)) return 'none';
    let t = tour.current;
    const same =
      t !== null &&
      t.vp.width === box.width &&
      t.vp.height === box.height &&
      Math.abs(t.stops[0]!.view.scale - v.scale) < v.scale * 1e-4;
    if (!t || !same) t = { stops: V.tourStops(s, box, v.scale), at: -1, vp: box };
    const stop = t.stops[t.at + 1];
    if (!stop) {
      toFit();
      return 'fitted';
    }
    tour.current = { ...t, at: t.at + 1 };
    touched.current = true;
    setView(stop.view, stop);
    return 'part';
  }, [setView, toFit]);

  /* 휠: 한 화면 그림마다 한 번만 반영한다 */
  const wheel = useRef<{ factor: number; at: Pt; dx: number } | null>(null);
  const frame = useRef(0);
  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const flush = () => {
      frame.current = 0;
      const w = wheel.current;
      wheel.current = null;
      const v = viewRef.current;
      const s = sizeRef.current;
      if (!w || !v || !s) return;
      touched.current = true;
      let next = v;
      if (w.factor !== 1) next = Z.zoomTo(next, next.scale * w.factor, w.at, s, vpRef.current);
      if (w.dx) next = Z.panBy(next, w.dx, 0, s, vpRef.current);
      setView(next);
    };
    const onWheel = (e: WheelEvent) => {
      if (!sizeRef.current || !viewRef.current) return;
      const t = e.target as HTMLElement | null;
      if (t?.closest('.zs-nav')) return;
      e.preventDefault();
      const r = el.getBoundingClientRect();
      const at = { x: e.clientX - r.left, y: e.clientY - r.top };
      const acc = wheel.current ?? { factor: 1, at, dx: 0 };
      // Shift+휠, 가로 휠(트랙패드 옆 밀기)은 가로 이동, 나머지는 포인터 자리를 중심으로 확대·축소
      const sideways = !e.ctrlKey && (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY));
      if (sideways) acc.dx -= e.shiftKey ? e.deltaY : e.deltaX;
      else acc.factor *= Z.wheelFactor(e.deltaY, e.deltaMode, e.ctrlKey, r.height);
      acc.at = at;
      wheel.current = acc;
      if (!frame.current) frame.current = requestAnimationFrame(flush);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => {
      el.removeEventListener('wheel', onWheel);
      cancelAnimationFrame(frame.current);
      frame.current = 0;
    };
  }, [setView]);

  /* 끌기 이동·두 손가락 핀치 (바깥에서 먼저 받아 그리기보다 앞선다) */
  const touches = useRef(new Map<number, Pt>());
  const pinch = useRef<{ start: Z.View; from: [Pt, Pt]; ids: [number, number] } | null>(null);
  const pan = useRef<{ id: number; from: Pt; start: Z.View } | null>(null);
  /** 핀치가 끝난 뒤 남은 손가락은 떼기 전까지 아무것도 하지 않는다 */
  const swallow = useRef(new Set<number>());
  const local = (e: { clientX: number; clientY: number }): Pt => {
    const r = viewportRef.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const ours = (t: EventTarget | null) =>
    t instanceof Element && (t.closest('.zs-nav') !== null || t.closest('.zs-toolbar') !== null);

  const onPointerDownCapture = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!viewRef.current || ours(e.target)) return;
    const p = local(e);
    if (e.pointerType === 'touch') {
      touches.current.set(e.pointerId, p);
      if (touches.current.size === 2) {
        const [a, b] = [...touches.current.entries()] as [[number, Pt], [number, Pt]];
        pinch.current = { start: viewRef.current, from: [a[1], b[1]], ids: [a[0], b[0]] };
        pan.current = null;
        onGestureStart?.();
        viewportRef.current?.setPointerCapture(e.pointerId);
        e.stopPropagation();
        e.preventDefault();
        return;
      }
      if (touches.current.size > 2) {
        e.stopPropagation();
        return;
      }
    }
    const wantsPan = e.button === 1 || (e.button === 0 && (mode === 'view' || space));
    if (!wantsPan) return;
    pan.current = { id: e.pointerId, from: p, start: viewRef.current };
    setPanning(true);
    if (mode === 'editor') onGestureStart?.();
    viewportRef.current?.setPointerCapture(e.pointerId);
    e.stopPropagation();
    if (e.button === 1) e.preventDefault();
  };

  const readout = useRef<((p: Pt | null) => void) | null>(null);
  // 방향키·확대·스크롤로 사진만 움직일 때도 같은 화면 위치에서 원본 픽셀을 다시 읽는다.
  const pointer = useRef<Pt | null>(null);
  const updateReadout = useCallback(() => {
    const p = pointer.current;
    if (!p || !readout.current) return;
    const c = contentRef.current;
    const s = sizeRef.current;
    const target = document.elementFromPoint(p.x, p.y);
    if (
      !c ||
      !s ||
      !target ||
      !viewportRef.current?.contains(target) ||
      target.closest('.zs-nav')
    ) {
      readout.current(null);
      return;
    }
    const r = c.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) {
      readout.current(null);
      return;
    }
    const x = ((p.x - r.left) / r.width) * s.width;
    const y = ((p.y - r.top) / r.height) * s.height;
    readout.current(
      x >= 0 && y >= 0 && x < s.width && y < s.height
        ? { x: Math.floor(x), y: Math.floor(y) }
        : null,
    );
  }, []);
  useLayoutEffect(updateReadout, [updateReadout, view, vp, resetKey, src, adjustOpen]);
  useEffect(() => {
    window.addEventListener('scroll', updateReadout, true);
    return () => window.removeEventListener('scroll', updateReadout, true);
  }, [updateReadout]);

  const onPointerMoveCapture = (e: ReactPointerEvent<HTMLDivElement>) => {
    pointer.current = { x: e.clientX, y: e.clientY };
    updateReadout();
    const s = sizeRef.current;
    if (!s) return;
    if (swallow.current.has(e.pointerId)) {
      e.stopPropagation();
      return;
    }
    if (e.pointerType === 'touch' && touches.current.has(e.pointerId)) {
      touches.current.set(e.pointerId, local(e));
      const g = pinch.current;
      if (g) {
        const a = touches.current.get(g.ids[0]);
        const b = touches.current.get(g.ids[1]);
        if (a && b) {
          touched.current = true;
          setView(Z.pinchView(g.start, g.from, [a, b], s, vpRef.current));
        }
        e.stopPropagation();
        return;
      }
    }
    const g = pan.current;
    if (g && g.id === e.pointerId) {
      const p = local(e);
      touched.current = true;
      setView(
        Z.clampView(
          { ...g.start, x: g.start.x + p.x - g.from.x, y: g.start.y + p.y - g.from.y },
          s,
          vpRef.current,
        ),
      );
      e.stopPropagation();
    }
  };

  const onPointerEndCapture = (e: ReactPointerEvent<HTMLDivElement>) => {
    let mine = false;
    if (swallow.current.delete(e.pointerId)) mine = true;
    if (touches.current.delete(e.pointerId) && pinch.current) {
      mine = true;
      if (pinch.current.ids.includes(e.pointerId)) {
        pinch.current = null;
        touches.current.forEach((_, id) => swallow.current.add(id));
      }
    }
    if (pan.current?.id === e.pointerId) {
      pan.current = null;
      setPanning(false);
      mine = true;
    }
    if (mine) e.stopPropagation();
  };

  /* 보기에서 두 번 누르면 맞춤 ↔ 100% (편집기는 두 번 누르기를 쓰지 않는다) */
  const onDoubleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (mode !== 'view' || ours(e.target) || !viewRef.current) return;
    if (viewRef.current.scale < actualScale() * (1 - 1e-3)) toActual(local(e));
    else toFit();
  };

  /*
   * 키: + − 배율, 0 맞춤, Shift+0 100%, N 다음 부분, L 마지막 배율·자리, G 필요한 배율(화면이 정해 준 때).
   * 편집기는 스페이스를 누른 채 끌어 이동하고, 글자 키는 편집기의 것이므로 N·L·G를 받지 않는다.
   */
  const letters = mode === 'view' && rememberKey === undefined;
  const neededRef = useRef(needed);
  neededRef.current = needed;
  useEffect(() => {
    const inScope = () => {
      const el = viewportRef.current;
      if (!el || !el.isConnected || el.offsetParent === null) return false;
      return !pageCovered(el);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return;
      if (!inScope()) return;
      const zero = e.code === 'Digit0' || e.code === 'Numpad0' || e.key === '0';
      if (e.key === '+' || e.key === '=' || e.code === 'NumpadAdd') zoomStep(1);
      else if (e.key === '-' || e.key === '_' || e.code === 'NumpadSubtract') zoomStep(-1);
      else if (zero && e.shiftKey) toActual();
      else if (zero) toFit();
      else if (e.key === ' ' && mode === 'editor' && hover.current) {
        e.preventDefault();
        if (!e.repeat) setSpace(true);
        return;
      } else {
        const letter = letters && !e.shiftKey ? keyName(e) : '';
        const want = neededRef.current;
        // 누르고 있으면 보지 않은 부분을 지나치므로 반복 입력은 받지 않는다
        if (letter === 'n') {
          if (!e.repeat) nextPart();
        } else if (letter === 'l') {
          if (!e.repeat) backToLast();
        } else if (letter === 'g' && want) {
          if (!e.repeat) goTo(want.scale, want.area);
        } else return;
      }
      e.preventDefault();
    };
    const onUp = (e: KeyboardEvent) => {
      if (e.key === ' ') setSpace(false);
    };
    const onBlur = () => setSpace(false);
    window.addEventListener('keydown', onKey);
    window.addEventListener('keyup', onUp);
    window.addEventListener('blur', onBlur);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('keyup', onUp);
      window.removeEventListener('blur', onBlur);
    };
  }, [zoomStep, toActual, toFit, mode, letters, nextPart, backToLast, goTo]);

  /* 보기 창에 초점이 있으면 방향키로 확대한 사진을 옮긴다 */
  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget || e.ctrlKey || e.metaKey || e.altKey) return;
    const v = viewRef.current;
    const s = sizeRef.current;
    if (!v || !s) return;
    const step = (e.shiftKey ? 0.5 : 0.1) * Math.min(vp.width, vp.height);
    const d: Record<string, [number, number]> = {
      ArrowLeft: [step, 0],
      ArrowRight: [-step, 0],
      ArrowUp: [0, step],
      ArrowDown: [0, -step],
    };
    const move = d[e.key];
    if (!move) return;
    const next = Z.panBy(v, move[0], move[1], s, vp);
    if (next.x === v.x && next.y === v.y) return; // 맞춤 상태: 사진 넘기기 키로 쓰게 둔다
    e.preventDefault();
    e.stopPropagation();
    touched.current = true;
    setView(next);
  };

  /* 원본 해상도: 필요해질 때 처음 받고, 같은 사진에서는 계속 둔다 */
  const baseSide = baseLongSide ?? (size ? Math.max(size.width, size.height) : 0);
  const needsDetail = Boolean(
    view && size && baseSide > 0 && Z.needsDetail(view.scale, dpr, size, baseSide),
  );
  /** 이 사진에서 받지 못한 부분. 보기나 표시가 바뀌어도 남고, 바로 그 부분이 와야 하나씩 풀린다. */
  const [lostState, setLost] = useState(() => nothingLost(photoKey));
  const lost = lostState.photo === photoKey ? lostState : nothingLost(photoKey);
  if (lost !== lostState) setLost(lost);
  const missing = lost.parts.size > 0;
  /** 원본의 한 부분이 왔거나(ok) 오지 못했다 */
  const onPart = (id: string, tile: Z.Tile | null, ok: boolean) =>
    setLost((s) => {
      if (s.photo !== photoKey || (ok && !s.parts.has(id))) return s;
      const parts = new Map(s.parts);
      if (ok) parts.delete(id);
      else parts.set(id, tile);
      return { ...s, parts, asking: without(s.asking, id) };
    });

  const detailKey = `${photoKey}|${detailSrc ?? ''}`;
  const [detail, setDetail] = useState<{
    key: string;
    state: 'loading' | 'ready' | 'failed';
    /** 받은 원본 사진의 긴 변 (원본보다 작을 수 있다) */
    side: number;
    /** 청한 때 (performance.now) */
    askedAt?: number;
  } | null>(null);
  const detailState = detail?.key === detailKey ? detail.state : 'idle';
  useEffect(() => {
    if (needsDetail && detailSrc && detailState === 'idle')
      setDetail({ key: detailKey, state: 'loading', side: 0, askedAt: performance.now() });
  }, [needsDetail, detailSrc, detailState, detailKey]);

  /* 조각: 움직임이 멈춘 뒤 보이는 자리만 받는다. 새 단계가 다 올 때까지 이전 단계를 아래에 둔다. */
  const [tileView, setTileView] = useState<Z.View | null>(null);
  useEffect(() => {
    if (!tiles || !view) return;
    // 맞춤에서 필요한 원본은 사진이 보이는 즉시 청한다.
    if (view.scale === fit) {
      setTileView(view);
      return;
    }
    const t = window.setTimeout(() => setTileView(view), 120);
    return () => window.clearTimeout(t);
  }, [tiles, view, fit]);
  useEffect(() => setTileView(null), [resetKey]);
  /** 화면에 올린 조각의 상태 (주소별). 조각이 화면에서 빠지면 잊으므로, 다시 필요해지면 다시 받는다. */
  const [tileState, setTileState] = useState<ReadonlyMap<string, 'ready' | 'failed'>>(
    () => new Map(),
  );
  const currentTiles = useMemo(() => {
    if (!tiles || !tileView || !size || vp.width <= 0) return [];
    if (!Z.needsDetail(tileView.scale, dpr, size, baseSide)) return [];
    const level = Z.tileLevel(tileView.scale, dpr, tiles.grid.maxLevel);
    return Z.visibleTiles(tileView, tiles.grid, vp, level).map((t) => ({
      ...t,
      url: tiles.url(t),
    }));
  }, [tiles, tileView, size, vp, dpr, baseSide]);
  const tileReady = (t: { url: string }) => tileState.get(t.url) === 'ready';
  const under = useRef<(Z.Tile & { url: string })[]>([]);
  const lastTiles = useRef(currentTiles);
  if (lastTiles.current !== currentTiles) {
    under.current = (lastTiles.current.every(tileReady) ? lastTiles.current : under.current).filter(
      tileReady,
    );
    lastTiles.current = currentTiles;
  }
  // 다른 사진이나 다른 표시의 조각을 새 조각 아래에 두지 않는다
  const tileSource = useRef({ photoKey, tiles });
  if (tileSource.current.photoKey !== photoKey || tileSource.current.tiles !== tiles) {
    tileSource.current = { photoKey, tiles };
    under.current = [];
  }
  const currentDone = currentTiles.every(tileReady);
  const waiting = currentTiles.filter((t) => !tileState.has(t.url));
  // 받지 못한 조각은 그리지 않는다: 그 자리에는 줄인 사진이 보인다
  const tileLayer = currentDone
    ? currentTiles
    : [
        ...under.current.filter((u) => !currentTiles.some((c) => c.url === u.url)),
        ...currentTiles.filter(tileReady),
        ...waiting.slice(0, TILES_AT_ONCE),
      ];
  /** 다시 청한 조각 가운데 지금 보는 자리 밖의 것: 보이지 않게 받는다 */
  const spareTiles = tiles
    ? [...lost.asking]
        .filter((id) => !currentTiles.some((t) => partOf(t) === id))
        .flatMap((id) => lost.parts.get(id) ?? [])
        .slice(0, TILES_AT_ONCE)
        .map((t) => ({ ...t, url: tiles.url(t) }))
    : [];
  const tilesLoading = waiting.length > 0 || spareTiles.length > 0;
  const onTile = (t: Z.Tile & { url: string }, ok: boolean) => {
    setTileState((s) => new Map(s).set(t.url, ok ? 'ready' : 'failed'));
    onPart(partOf(t), t, ok);
  };
  const onTileGone = useCallback((url: string) => {
    setTileState((s) => {
      if (s.get(url) !== 'ready') return s;
      const n = new Map(s);
      n.delete(url);
      return n;
    });
  }, []);
  useEffect(() => {
    // 받지 못한 조각도 보는 자리에서 빠지면 잊는다: 돌아오면 다시 받아 본다
    setTileState((s) => {
      const gone = [...s].filter(
        ([url, state]) => state === 'failed' && !currentTiles.some((t) => t.url === url),
      );
      if (!gone.length) return s;
      const n = new Map(s);
      for (const [url] of gone) n.delete(url);
      return n;
    });
  }, [currentTiles]);

  const zoomed = Boolean(
    view &&
    size &&
    (size.width * view.scale > vp.width + 1 || size.height * view.scale > vp.height + 1),
  );
  const atFit = Boolean(view && Math.abs(view.scale - fit) < fit * 1e-3);
  /** 도구 막대가 말하는 배율은 values()가 내주는 배율과 같다 */
  const counted = view ? V.countedScale(view.scale, dpr) : 0;
  /** 내림해서 말한다: 99.6%를 100%라고 하면 아직 100%로 본 것이 아닌데 그렇게 읽힌다 */
  const said = Math.floor(counted * 100 + 1e-3) / 100;
  const atActual = Boolean(view && Math.abs((originalSizeKnown ? counted : view.scale) - 1) < 1e-3);
  const filter = Z.filterOf(adjust);
  const canPan = (mode === 'view' || space) && zoomed;

  /* 바탕 사진이 그려졌는가. 새 사진이 그려질 때까지 앞 사진을 그대로 두어 빈 화면이 번쩍이지 않는다. */
  const [drawnKey, setDrawnKey] = useState<string | null>(null);
  const [failedKey, setFailedKey] = useState<string | null>(null);
  const drawn = src === undefined || drawnKey === baseKey;

  /* 요청을 늦추는 120ms 동안에도 지금 화면에 필요한 조각을 기준으로 본다. */
  const receiving = Boolean(
    needsDetail &&
    view &&
    (tiles
      ? Z.visibleTiles(
          view,
          tiles.grid,
          vp,
          Z.tileLevel(view.scale, dpr, tiles.grid.maxLevel),
        ).some((tile) => tileState.get(tiles.url(tile)) !== 'ready')
      : detailSrc && detailState !== 'ready'),
  );
  /* 원본을 보지 못한 상태 */
  const originalNotSeen: V.OriginalNotSeen = !originalSizeKnown
    ? 'size-unknown'
    : previewOnly
      ? 'preview-only'
      : missing
        ? 'not-loaded'
        : receiving
          ? 'loading'
          : null;

  /*
   * 본 자리와 시간. 사진이 그려져 있고 그 배율의 해상도까지 받은 동안만 센다. 받지 못한 조각이 보이는 자리에 하나라도
   * 있으면 세지 않는다. 탭이 가려졌거나, 창 밖으로 나갔거나, 다른 창(dialog)이 위에 열린 동안에도 세지 않는다.
   * 전체 사진 그림과 사진 위에 겹친 칸, 화면의 다른 곳에서 사진 위로 뜬 것(OVER_PHOTO)에 가린 자리도 빼고 센다.
   */
  const gridKey = size ? `${photoKey}|${size.width}x${size.height}` : null;
  const seen = useRef<{ key: string; grid: V.SeenGrid; largest: number } | null>(null);
  if (gridKey === null || !size) seen.current = null;
  else if (seen.current?.key !== gridKey)
    seen.current = { key: gridKey, grid: V.seenGrid(size), largest: 0 };
  const [seenTick, setSeenTick] = useState(0);
  /** 실제로 그려진 바탕의 긴 변. 화면이 알려 준 값보다 작으면 작은 쪽을 믿는다. */
  const drawnSide = natural
    ? Math.min(baseSide, Math.max(natural.size.width, natural.size.height))
    : baseSide;
  /** 그려진 바탕만으로는 이 배율에서 원본을 본 것이 아니다 */
  const needsOriginal = Boolean(
    view && size && drawnSide > 0 && Z.needsDetail(view.scale, dpr, size, drawnSide),
  );
  /** 이 배율에 필요한 해상도가 보이는 자리 전체에 있다. 받지 못한 것은 있는 것이 아니다. */
  const sharp =
    (src === undefined || natural !== null) &&
    (!needsOriginal ||
      (tiles
        ? tileView === view &&
          currentTiles.length > 0 &&
          currentDone &&
          Boolean(size && tiles.grid.width >= size.width && tiles.grid.height >= size.height)
        : detailState === 'ready' &&
          Boolean(view && size && !Z.needsDetail(view.scale, dpr, size, detail?.side ?? 0))));

  const nothingSharper =
    drawn &&
    natural !== null &&
    needsOriginal &&
    !sharp &&
    !tiles &&
    !(needsDetail && detailSrc && (detailState === 'idle' || detailState === 'loading'));

  /* 받지 못한 원본을 다시 받는다 */
  const wanting = tilesLoading || detailState === 'loading';
  const retry = useRef<() => boolean>(() => false);
  retry.current = () => {
    const asked = [...lost.parts.keys()].filter((id) => id !== DETAIL && !lost.asking.has(id));
    const askTiles = Boolean(tiles) && asked.length > 0;
    const askDetail = lost.parts.has(DETAIL) && Boolean(detailSrc) && detailState !== 'loading';
    if (askTiles) {
      setLost({ ...lost, asking: new Set([...lost.asking, ...asked]) });
      setTileState((s) => new Map([...s].filter(([, state]) => state !== 'failed')));
    }
    if (askDetail)
      setDetail({ key: detailKey, state: 'loading', side: 0, askedAt: performance.now() });
    return askTiles || askDetail;
  };
  const partOnly = needsDetail && sharp;
  const lostText = partOnly ? S.partMissing : M.detailFailed;
  const retryOriginal = useCallback(() => retry.current(), []);

  /** 사진 위에서 찾은 것. 보기가 바뀌어도 기억해, 같은 것을 다시 찾는 동안 그 아래를 세지 않는다. */
  const net = useRef(newNet());
  /** 최근에 센 것들. 뒤늦게 찾은 것이 있으면 그 자리가 그동안 얻은 시간을 되돌린다. */
  const recent = useRef<{ grid: V.SeenGrid; looks: (V.GivenLook | null)[] } | null>(null);
  useLayoutEffect(() => {
    const now = seen.current;
    const el = viewportRef.current;
    if (!now || !view || !el || !drawn) return;
    const counted = V.countedScale(view.scale, dpr);
    now.largest = Math.max(now.largest, counted);
    if (!sharp || !size) return;
    const nav = V.overviewBox(corner.current, V.overviewSize(size, vp), vp);
    if (recent.current?.grid !== now.grid) recent.current = { grid: now.grid, looks: [] };
    const past = recent.current;
    let last: (Look & { at: number }) | null = null;
    let total = 0;
    let timer = 0;
    /*
     * 셀 때마다 드러난 부분을 새로 묻는다: 위의 내용이 늘어 자리만 밀려도 스크롤이나 크기 변화는 없다.
     * 두 번의 답에 모두 드러나 있던 부분에만 그 사이의 시간을 더한다.
     */
    const observer = new IntersectionObserver((entries) => {
      const at = performance.now();
      // 브라우저 확대가 바뀌었으면 새 배율로 다시 그린 뒤에 센다
      const next =
        pixelRatio() === dpr
          ? lookAt(el, entries[entries.length - 1]!, zoomed ? [nav] : [], net.current)
          : null;
      if (!last || !next || last.key !== next.key) total = 0;
      if (next && next.fresh.length > 0) {
        past.looks = past.looks.map((g) => g && V.takeBack(now.grid, g, next.fresh));
        setSeenTick((n) => n + 1);
      }
      let given: V.GivenLook | null = null;
      if (last && next && total <= V.SEEN_MS) {
        const ms = Math.min(at - last.at, LOOK_MAX_MS);
        const covers = last.key === next.key ? next.covers : [...last.covers, ...next.covers];
        const shown = V.common(last.shown, next.shown);
        given = { view, viewport: vp, ms, shown, covers, counted };
        V.addLook(now.grid, view, vp, ms, shown, covers, counted);
        if (last.key === next.key) total += ms;
        if (total > V.SEEN_MS) setSeenTick((n) => n + 1);
      }
      past.looks = V.remember(past.looks, next !== null, given);
      last = next && { ...next, at };
      window.clearTimeout(timer);
      // 이 자리를 다 센 뒤에는 드러난 부분이 달라지는지만 드물게 본다
      timer = window.setTimeout(ask, total > V.SEEN_MS ? LOOK_TICK_MS * 4 : LOOK_TICK_MS);
    });
    const ask = () => {
      observer.unobserve(el);
      observer.observe(el);
    };
    // 가려진 동안에는 답이 오지 않으므로, 가려지거나 다시 보인 순간부터 새로 잰다
    const restart = () => {
      last = null;
    };
    observer.observe(el);
    document.addEventListener('visibilitychange', restart);
    return () => {
      observer.disconnect();
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', restart);
    };
  }, [view, vp, drawn, sharp, zoomed, gridKey, dpr]); // eslint-disable-line react-hooks/exhaustive-deps

  /* 화면에 내주는 값. 본 시간은 마지막으로 센 때까지의 것이다 (많아야 0.1초 적다) */
  const nothingSharperRef = useRef(nothingSharper);
  nothingSharperRef.current = nothingSharper;
  const originalAskedAt = useRef<number | null>(null);
  originalAskedAt.current = detailState === 'loading' ? (detail?.askedAt ?? null) : null;
  const facts = useRef({ adjust, originalNotSeen });
  facts.current = { adjust, originalNotSeen };
  const values = useCallback((askedScale?: number) => {
    return V.stageValues({
      view: viewRef.current,
      image: sizeRef.current,
      viewport: vpRef.current,
      originalSizeKnown: knownRef.current,
      largestScale: seen.current?.largest ?? 0,
      grid: seen.current?.grid ?? null,
      askedScale: askedScale ?? neededRef.current?.scale ?? null,
      window: { width: window.innerWidth, height: window.innerHeight },
      devicePixelRatio: pixelRatio(),
      ...facts.current,
    });
  }, []);
  useImperativeHandle(
    stageRef,
    () => ({
      values,
      moves: () => moves.current!.value,
      goTo,
      backToLast,
      nextPart,
      fit: toFit,
      retryOriginal,
      nothingSharper: () => nothingSharperRef.current,
      originalAskedAt: () => originalAskedAt.current,
    }),
    [values, goTo, backToLast, nextPart, toFit, retryOriginal],
  );
  const onValuesRef = useRef(onValues);
  onValuesRef.current = onValues;
  const told = useRef('');
  const marks = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!view) return;
    const t = window.setTimeout(() => {
      const v = values();
      // 시험과 화면 스타일이 읽는 표시
      const el = marks.current;
      if (el) {
        el.dataset.originalNotSeen = v.originalNotSeen ?? '';
        el.dataset.adjusted = String(v.adjusted);
        el.dataset.shareSeen = v.shareSeenAtThisScale.toFixed(4);
        el.dataset.partNeverSeen = String(v.partNeverSeenAtThisScale);
      }
      const text = JSON.stringify(v);
      if (text === told.current) return;
      told.current = text;
      onValuesRef.current?.(v);
    }, 100);
    return () => window.clearTimeout(t);
  }, [
    view,
    vp,
    seenTick,
    originalNotSeen,
    originalSizeKnown,
    gridKey,
    drawn,
    values,
    adjust.brightness,
    adjust.contrast,
    needed?.scale,
    dpr,
  ]);
  const ratio = size ? size.width / size.height : 4 / 3;

  const contentStyle: CSSProperties | undefined =
    view && size
      ? {
          width: size.width * view.scale,
          height: size.height * view.scale,
          // 맞춤에서 별도 합성 층의 픽셀 반올림으로 사진 끝이 잘리지 않도록 화면 좌표에 배치합니다.
          ...(atFit && !zoomed
            ? { left: view.x, top: view.y, willChange: 'auto' }
            : { transform: `translate3d(${view.x}px, ${view.y}px, 0)` }),
          ['--zs-filter' as string]: filter,
        }
      : undefined;

  /** 마지막으로 다 그려진 사진과 그때의 자리 */
  const drawnPhoto = useRef<{
    key: string;
    photo: string;
    src: string;
    style: CSSProperties;
  } | null>(null);
  if (drawn && src && contentStyle)
    drawnPhoto.current = { key: baseKey, photo: photoKey, src, style: contentStyle };
  const held =
    drawnPhoto.current && drawnPhoto.current.key !== baseKey && failedKey !== baseKey
      ? drawnPhoto.current
      : null;
  /** 앞 사진 위에 새 사진의 표시(박스, 지도)를 겹치지 않는다 */
  const heldOther = held !== null && held.photo !== photoKey;

  /* 밝기·대비 막대는 초점을 잡아 두지 않는다: 놓으면 사진 보기로, 막대가 쓰지 않는 키는 화면으로 돌려준다. */
  const toStage = () => viewportRef.current?.focus({ preventScroll: true });
  const onSliderKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (SLIDER_KEYS.has(e.key) || e.defaultPrevented || e.nativeEvent.isComposing) return;
    e.stopPropagation();
    toStage();
    const { key, code, location, repeat, ctrlKey, metaKey, altKey, shiftKey } = e.nativeEvent;
    const taken = !viewportRef.current?.dispatchEvent(
      new KeyboardEvent('keydown', {
        ...{ key, code, location, repeat, ctrlKey, metaKey, altKey, shiftKey },
        ...{ bubbles: true, cancelable: true, composed: true },
      }),
    );
    if (taken) e.preventDefault();
  };
  const slider = {
    type: 'range',
    ...Z.ADJUST_RANGE,
    onKeyDown: onSliderKey,
    onPointerUp: toStage,
    onPointerCancel: toStage,
  } as const;
  const resetAdjust = () => {
    setAdjust(Z.NEUTRAL);
    toStage();
  };

  const adjustUi = adjustOpen ? (
    <div className="zs-adjust" id={adjustId}>
      <label className="zs-range">
        <span>{M.brightness}</span>
        <input
          {...slider}
          value={adjust.brightness}
          onChange={(e) => setAdjust({ ...adjust, brightness: e.target.valueAsNumber })}
        />
        <output>{M.adjustValue(adjust.brightness)}</output>
      </label>
      <label className="zs-range">
        <span>{M.contrast}</span>
        <input
          {...slider}
          value={adjust.contrast}
          onChange={(e) => setAdjust({ ...adjust, contrast: e.target.valueAsNumber })}
        />
        <output>{M.adjustValue(adjust.contrast)}</output>
      </label>
      <Button size="sm" disabled={Z.isNeutral(adjust)} onClick={resetAdjust}>
        {M.adjustReset}
      </Button>
      <p className="zs-note">{M.adjustNote}</p>
    </div>
  ) : (
    !Z.isNeutral(adjust) && (
      <div className="zs-adjust compact" role="status">
        <span>{M.adjustedBadge(adjust.brightness, adjust.contrast)}</span>
        <Button size="sm" variant="ghost" onClick={resetAdjust}>
          {M.adjustReset}
        </Button>
      </div>
    )
  );
  const viewportEl = (
    <div
      ref={viewportRef}
      className={['zs-viewport', canPan && 'can-pan', panning && 'panning']
        .filter(Boolean)
        .join(' ')}
      tabIndex={0}
      role="group"
      aria-label={mode === 'editor' ? M.stageAriaEditor(name) : M.stageAria(name)}
      data-zoom={view ? view.scale.toFixed(4) : undefined}
      data-cells={view && view.scale >= 2 ? '' : undefined}
      onPointerDownCapture={onPointerDownCapture}
      onPointerMoveCapture={onPointerMoveCapture}
      onPointerUpCapture={onPointerEndCapture}
      onPointerCancelCapture={onPointerEndCapture}
      onPointerEnter={(e) => {
        hover.current = true;
        pointer.current = { x: e.clientX, y: e.clientY };
        updateReadout();
      }}
      onPointerLeave={() => {
        hover.current = false;
        pointer.current = null;
        readout.current?.(null);
      }}
      onDoubleClick={onDoubleClick}
      onKeyDown={onKeyDown}
    >
      <div
        ref={contentRef}
        className={['zs-content', view && view.scale >= 2 && 'pixels', heldOther && 'behind']
          .filter(Boolean)
          .join(' ')}
        style={contentStyle ?? { visibility: 'hidden' }}
      >
        {src && (
          <img
            key={baseKey}
            className="zs-photo"
            src={src}
            alt={alt}
            draggable={false}
            // 다 받은 순간 그려지게 한다: 나중에 풀면 앞 사진을 치운 뒤 한 번 비어 보인다
            decoding="sync"
            onLoad={(e) => {
              const el = e.currentTarget;
              // 원본 크기를 아는 동안에도 읽어 둔다: 나중에 모르게 되면 이 크기로 보인다
              if (el.naturalWidth > 0) {
                const dimensions = { width: el.naturalWidth, height: el.naturalHeight };
                setNatural({
                  size: dimensions,
                  source: losslessSource && !image ? imagePixels(src, dimensions, el) : null,
                });
              }
              setDrawnKey(baseKey);
              onImageLoad?.();
            }}
            onError={() => {
              setFailedKey(baseKey);
              onImageError?.();
            }}
          />
        )}
        {paintSrc && <Paint key={paintSrc} src={paintSrc} />}
        {detailSrc && (detailState === 'loading' || detailState === 'ready') && (
          <img
            key={detailKey}
            className={['zs-photo', 'zs-detail', detailState === 'ready' && 'ready']
              .filter(Boolean)
              .join(' ')}
            src={detailSrc}
            alt=""
            aria-hidden="true"
            draggable={false}
            onLoad={(e) => {
              const { naturalWidth, naturalHeight } = e.currentTarget;
              const side = Math.max(naturalWidth, naturalHeight);
              setDetail({ key: detailKey, state: 'ready', side });
              onPart(DETAIL, null, true);
            }}
            onError={() => {
              setDetail({ key: detailKey, state: 'failed', side: 0 });
              onPart(DETAIL, null, false);
            }}
          />
        )}
        {size &&
          tileLayer.map((t) => (
            <TileImage
              key={t.url}
              tile={t}
              paint={paintTile?.(t)}
              size={size}
              ready={tileReady(t)}
              onDone={onTile}
              onGone={onTileGone}
            />
          ))}
        {children && <div className="zs-overlay">{children}</div>}
      </div>
      {spareTiles.map((t) => (
        <img
          key={t.url}
          src={t.url}
          alt=""
          style={{ display: 'none' }}
          onLoad={() => onPart(partOf(t), t, true)}
          onError={() => onPart(partOf(t), t, false)}
        />
      ))}
      {held && (
        <img
          className="zs-held"
          src={held.src}
          alt=""
          aria-hidden="true"
          draggable={false}
          style={(!heldOther && contentStyle) || held.style}
        />
      )}
      {zoomed && src && size && view && (
        <Navigator
          src={src}
          size={size}
          view={view}
          counted={V.countedScale(view.scale, dpr)}
          vp={vp}
          filter={filter}
          corner={corner.current}
          grid={seen.current?.grid ?? null}
          tick={seenTick}
          onMove={(c) => {
            touched.current = true;
            setView(
              Z.clampView(
                {
                  ...view,
                  x: vp.width / 2 - c.x * view.scale,
                  y: vp.height / 2 - c.y * view.scale,
                },
                size,
                vp,
              ),
            );
          }}
        />
      )}
    </div>
  );

  return (
    <div
      ref={marks}
      className={['zs', fill && 'fill', stable && 'zs-stable', className].filter(Boolean).join(' ')}
      style={{ ['--zs-ratio' as string]: String(ratio) }}
    >
      <div
        className="zs-toolbar"
        role="toolbar"
        aria-label={M.toolbar}
        data-tight={vp.width < TIGHT_TOOLBAR || undefined}
      >
        <div className="zs-group">
          <Button
            size="sm"
            variant="ghost"
            className="zs-icon"
            aria-label={M.zoomOut}
            title={M.zoomOutTitle}
            disabled={!view || view.scale <= Z.minScale(size ?? vp, vp) + 1e-6}
            onClick={() => zoomStep(-1)}
          >
            −
          </Button>
          <output
            className="zs-zoom"
            aria-live="polite"
            aria-label={
              !view
                ? undefined
                : originalSizeKnown
                  ? M.zoomValueAria(said)
                  : S.timesFittedAria(view.scale / fit)
            }
          >
            {!view
              ? '—'
              : originalSizeKnown
                ? M.zoomValue(said)
                : atFit
                  ? S.fitted
                  : S.timesFitted(view.scale / fit)}
          </output>
          <Button
            size="sm"
            variant="ghost"
            className="zs-icon"
            aria-label={M.zoomIn}
            title={M.zoomInTitle}
            disabled={!view || view.scale >= Z.MAX_SCALE - 1e-6}
            onClick={() => zoomStep(1)}
          >
            +
          </Button>
          <Button
            size="sm"
            variant="ghost"
            aria-pressed={atFit}
            title={M.zoomFitTitle}
            onClick={toFit}
          >
            {M.zoomFit}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            aria-pressed={atActual}
            title={
              !originalSizeKnown
                ? S.previewActualTitle
                : dpr < 1
                  ? S.actualTitleSmall
                  : S.actualTitle
            }
            onClick={() => toActual()}
          >
            {originalSizeKnown ? M.zoomActual : S.previewActual}
          </Button>
        </div>
        <span className="zs-sep" aria-hidden="true" />
        <Button
          size="sm"
          variant="ghost"
          className={Z.isNeutral(adjust) ? undefined : 'zs-adjusted'}
          aria-expanded={adjustOpen}
          aria-controls={adjustId}
          title={M.adjustTitle}
          onClick={() => setAdjustOpen((v) => !v)}
        >
          {M.adjust}
        </Button>
        <span className="zs-spacer" />
        {!originalSizeKnown ? (
          <span
            key={photoKey}
            className="zs-status warn original-not-seen"
            title={S.originalNotSeenTitle}
          >
            {S.originalNotSeen}
          </span>
        ) : (
          previewOnly && (
            <span className="zs-status">
              {image ? M.previewWithCoordinates : S.originalNotSeen}
            </span>
          )
        )}
        {wanting ? (
          <span className="zs-status zs-original" role="status" title={M.detailLoading}>
            {M.detailLoading}
          </span>
        ) : (
          missing && (
            <span className="zs-status warn zs-original" role="status" title={lostText}>
              <span aria-hidden="true">{partOnly ? S.partMissingShort : S.lostShort}</span>
              <span className="sr">{lostText}</span>
            </span>
          )
        )}
        {missing && (
          <Button
            size="sm"
            disabled={wanting}
            title={S.retryTitle}
            onClick={() => {
              retryOriginal();
              // 단추가 꺼지는 동안에도 키가 사진 보기에 닿는다
              toStage();
            }}
          >
            {S.retry}
          </Button>
        )}
        <Readout bind={readout} size={original} pixels={pixelSource ?? null} />
        {toolbarEnd}
      </div>
      {!stable && adjustUi}
      {caption}
      {stable ? (
        <div className="zs-frame">
          {viewportEl}
          {adjustUi && <div className="zs-float">{adjustUi}</div>}
          {notice ? <div className="zs-notice">{notice}</div> : null}
        </div>
      ) : (
        viewportEl
      )}
    </div>
  );
}

function Paint({ src, style }: { src: string; style?: CSSProperties }) {
  const [ready, setReady] = useState(false);
  return (
    <img
      className="zs-photo zs-paint"
      src={src}
      alt=""
      draggable={false}
      style={{ ...style, visibility: ready ? 'visible' : 'hidden' }}
      onLoad={() => setReady(true)}
    />
  );
}

/** 원본 해상도 조각 하나. 화면에서 빠지면 알린다: 다시 올라오면 다시 받아야 보인다. */
function TileImage({
  tile: t,
  paint,
  size,
  ready,
  onDone,
  onGone,
}: {
  tile: Z.Tile & { url: string };
  paint?: string;
  size: Z.Size;
  ready: boolean;
  onDone: (tile: Z.Tile & { url: string }, ok: boolean) => void;
  onGone: (url: string) => void;
}) {
  const { url } = t;
  useEffect(() => () => onGone(url), [url, onGone]);
  const style = {
    left: `${(t.x / size.width) * 100}%`,
    top: `${(t.y / size.height) * 100}%`,
    width: `${(t.w / size.width) * 100}%`,
    height: `${(t.h / size.height) * 100}%`,
    zIndex: 10 - t.level,
  };
  return (
    <>
      <img
        className={['zs-photo', 'zs-tile', ready && 'ready'].filter(Boolean).join(' ')}
        src={url}
        alt=""
        aria-hidden="true"
        draggable={false}
        data-level={t.level}
        style={style}
        onLoad={() => onDone(t, true)}
        onError={() => onDone(t, false)}
      />
      {paint && ready && <Paint key={paint} src={paint} style={style} />}
    </>
  );
}

/** 포인터 아래 원본 픽셀 좌표와 값. 뷰어 전체를 다시 그리지 않도록 따로 상태를 가진다. */
function Readout({
  bind,
  size,
  pixels,
}: {
  bind: { current: ((p: Pt | null) => void) | null };
  size: Z.Size | null;
  pixels: PixelSource | null;
}) {
  const [p, setP] = useState<Pt | null>(null);
  const frame = useRef(0);
  const pending = useRef<Pt | null>(null);
  const [, bump] = useState(0);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    bind.current = (next) => {
      pending.current = next;
      if (frame.current) return;
      frame.current = requestAnimationFrame(() => {
        frame.current = 0;
        setP(pending.current);
      });
    };
    return () => {
      bind.current = null;
      cancelAnimationFrame(frame.current);
      frame.current = 0;
    };
  }, [bind]);

  const at = p && pixels ? blockOf(p.x, p.y) : null;
  const blockId = at && pixels ? `${pixels.key}|${at.bx}|${at.by}` : null;
  /* 포인터가 한 블록에 잠시 머물면 그 블록을 받는다 (훑고 지나가는 블록마다 묻지 않는다) */
  useEffect(() => {
    if (!at || !pixels || cachedBlock(pixels, at.bx, at.by)) return;
    let live = true;
    const t = window.setTimeout(() => {
      loadBlock(pixels, at.bx, at.by).then(
        () => live && bump((n) => n + 1),
        () => live && setFailed(blockId),
      );
    }, 60);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [blockId]); // eslint-disable-line react-hooks/exhaustive-deps

  let value: string | null = null;
  if (p && pixels && at) {
    const b = cachedBlock(pixels, at.bx, at.by);
    const v = b ? valueIn(b, p.x, p.y) : null;
    value = v
      ? 'gray' in v
        ? PX.gray(v.gray)
        : PX.rgb(...v.rgb)
      : failed === blockId
        ? PX.failed
        : PX.loading;
  }
  return (
    <>
      <span
        className="zs-coord"
        // 사진의 어디를 가리켜도 폭이 같다: 좌표의 자릿수가 바뀔 때 막대의 줄이 바뀌지 않는다
        style={
          size
            ? { ['--zs-coord' as string]: `${M.coord(size.width, size.height).length}ch` }
            : undefined
        }
        title={
          size ? `${M.coordTitle} · ${M.sizeLine(size.width, size.height)}` : M.previewCoordTitle
        }
      >
        {p ? M.coord(p.x, p.y) : M.coordNone}
      </span>
      {pixels && (
        <span className="zs-pixel" title={PX.title} data-state={value ? 'on' : 'off'}>
          {value ?? ''}
        </span>
      )}
    </>
  );
}

/** 확대했을 때 전체 사진에서 지금 보는 자리 (누르거나 끌어 옮긴다). 이 크기로 본 자리는 옅게 칠한다. */
function Navigator({
  src,
  size,
  view,
  counted,
  vp,
  filter,
  corner,
  grid,
  tick,
  onMove,
}: {
  src: string;
  size: Z.Size;
  view: Z.View;
  /** 본 것으로 치는 배율 */
  counted: number;
  vp: Z.Size;
  filter: string;
  corner: V.Corner;
  grid: V.SeenGrid | null;
  /** 본 자리가 늘었다 */
  tick: number;
  onMove: (center: Pt) => void;
}) {
  const box = V.overviewBox(corner, V.overviewSize(size, vp), vp);
  const r = Z.visibleRect(view, size, vp);
  const pct = (part: number, whole: number) => `${(part / whole) * 100}%`;
  const shade = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = shade.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx || !grid) return;
    canvas.width = grid.cols;
    canvas.height = grid.rows;
    ctx.fillStyle = getComputedStyle(canvas).color;
    V.seenCells(grid, counted).forEach((on, i) => {
      if (on) ctx.fillRect(i % grid.cols, Math.floor(i / grid.cols), 1, 1);
    });
  }, [grid, counted, tick]);
  const drag = useRef(false);
  const move = (e: ReactPointerEvent<HTMLDivElement>) => {
    const b = e.currentTarget.getBoundingClientRect();
    onMove({
      x: ((e.clientX - b.left) / b.width) * size.width,
      y: ((e.clientY - b.top) / b.height) * size.height,
    });
  };
  return (
    <div
      className="zs-nav"
      data-corner={corner}
      style={{ left: box.x, top: box.y, width: box.w, height: box.h }}
      title={S.overviewTitle}
      aria-hidden="true"
      onPointerDown={(e) => {
        e.stopPropagation();
        drag.current = true;
        e.currentTarget.setPointerCapture(e.pointerId);
        move(e);
      }}
      onPointerMove={(e) => {
        if (drag.current) move(e);
      }}
      onPointerUp={() => (drag.current = false)}
      onPointerCancel={() => (drag.current = false)}
    >
      <img src={src} alt="" draggable={false} style={{ filter }} />
      {grid && (
        <canvas
          ref={shade}
          style={{
            width: pct(grid.cols * grid.cell, size.width),
            height: pct(grid.rows * grid.cell, size.height),
          }}
        />
      )}
      <i
        style={{
          left: pct(r.x, size.width),
          top: pct(r.y, size.height),
          width: `max(4px, ${pct(r.w, size.width)})`,
          height: `max(4px, ${pct(r.h, size.height)})`,
        }}
      />
    </div>
  );
}
