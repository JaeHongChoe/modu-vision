import { editorKeysBlocked } from '../../domain/reviewKeys';
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type ComponentProps,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from 'react';
import type { MaskInfo, MaskStroke } from '../../api/segmentation';
import type { Photo } from '../../api/types';
import { Button } from '../../components/Button';
import { ZoomStage } from '../../components/ZoomStage';
import { OutsideOutline } from '../../components/OutsideOutline';
import { traceMask, unionRect, type MaskOutline } from '../../domain/markOutline';
import { removal as RM } from '../../messages.secondlabel';
import { useRemovedMarks } from '../access/removedMarks';
import { useStagePhoto } from '../../components/useStagePhoto';
import { decodeMask, MaskChanged, maskSource } from '../../components/maskImage';
import { photoRenditions } from '../../domain/photoRenditions';
import {
  MAX_POINTS,
  MAX_STROKES,
  applyStroke,
  classColor,
  countAreas,
  paletteAfter,
  pixelsPerClass,
  rasterToRgba,
  replay,
  sameAreas,
  cloneRaster,
  type MaskDrawing,
  type Raster,
} from '../../domain/mask';
import { segmentation as M } from '../../messages';
import { labelEdit as L } from '../../messages.labeledit';
import { largestBrush, type MaskTool, type MaskTools } from './useMaskTools';

/** 화면에서 이보다 짧게 끈 것은 누른 것으로 본다 (박스 편집기와 같다) */
const DRAG_PX = 3;

export interface MaskCanvasHandle {
  /** 저장하지 않은 획 (서버의 지금 마스크 위에 더한다) */
  strokes: () => MaskStroke[];
  snapshot: () => MaskDrawing | undefined;
  /** 지금 화면에 칠해진 영역의 수 (저장하지 않은 획 포함) */
  areas: () => number;
  /** 진행 중인 획과 닫지 않은 도형은 아직 저장할 수 없다. */
  drawing: () => boolean;
  /** 한 단계 되돌리기·다시 실행 (저장하지 않은 획이 없으면 저장된 단계로 넘긴다) */
  undo: () => void;
  redo: () => void;
  /** 늦은 답으로 이 획들 앞까지가 revision에 저장된 것을 알았다. 그 리비전을 읽으면 남은 획과 다시 실행할 획을 그대로 둔다. */
  rebase: (revision: number, strokes: MaskStroke[]) => void;
  /** 복구한 획을 지금 마스크 위에 다시 놓는다. 마스크를 아직 읽지 못했으면 false. */
  restore: (strokes: MaskStroke[]) => boolean;
}

export interface MaskCanvasState {
  photoId: string;
  revision: number;
  ready: boolean;
  /** 사진이나 마스크를 읽지 못했다 (불러오는 중이 아니다) */
  failed: boolean;
  restored: boolean;
  count: number;
  drawing: boolean;
  /** 도구를 바꿔 지운, 되돌리기로 이어 그릴 수 있는 도형이 있다 */
  dropped: boolean;
  canUndo: boolean;
  canRedo: boolean;
  /** 다시 실행할 수 있는 저장하지 않은 획 수 */
  redoCount: number;
  /** 지금 마스크에 칠한 영역이 있는가 */
  painted: boolean;
  /** 칠한 종류 */
  classes: string[];
}

interface Props {
  stageProps: Pick<ComponentProps<typeof ZoomStage>, 'stageRef' | 'onValues' | 'needed'>;
  redoAccepted?: (() => void) | undefined;
  undoAccepted?: (() => void) | undefined;
  photo: Photo;
  info: MaskInfo;
  /** 사진을 넘겨도 남는 도구·브러시 크기·배율 */
  tools: MaskTools;
  /** 프로젝트의 결함 종류 (색의 순서) */
  classes: readonly string[];
  activeClass: string;
  disabled: boolean;
  showMask: boolean;
  onShowMask: (visible: boolean) => void;
  onNewAreas: (id: string, revision: number) => void;
  onState: (s: MaskCanvasState) => void;
  onSave: () => void;
  onMaskChanged: () => void;
  onPickClass: (index: number) => void;
  onNavigate: (delta: number) => void;
  /** Shift+N: 결함 없음으로 저장하고 다음 사진 */
  onNoDefect: () => void;
  /** C: 칠한 영역을 저장하고 확인 완료한 뒤 다음 사진 */
  onConfirm: () => void;
  /** 사진 위에 먼저 보일 안내 (줄여 본 사진의 불량 없음 확인) */
  warning?: ReactNode;
  /** 사진이 화면에 나왔는가 */
  onShown: (photoId: string | null) => void;
  /** 한도를 넘는 등 그릴 수 없을 때 알린다 */
  onProblem: (message: string) => void;
  /** 사진·영역을 받거나 저장하는 동안 그려, 그린 것을 받지 않았다 */
  onRefused: () => void;
  /** 사진 위에 함께 그리는 것 (초안 등). 원본 좌표를 백분율로 놓는다. */
  overlay?: ReactNode;
  /**
   * 고르기: 그리지 않고 점(칠한 영역 고르기) 또는 박스(박스를 영역으로)를 부모에 넘긴다.
   * null이면 평소처럼 그린다.
   */
  pick?:
    | { kind: 'point'; onPick: (p: [number, number]) => void }
    | {
        kind: 'box';
        onPick: (box: [number, number, number, number]) => void;
      }
    | null;
}

const TOOLS: { tool: MaskTool; key: string }[] = [
  { tool: 'brush', key: 'B' },
  { tool: 'erase', key: 'E' },
  { tool: 'polygon', key: 'P' },
  { tool: 'rectangle', key: 'R' },
  { tool: 'pan', key: 'H' },
];

type Load =
  | { state: 'loading' }
  | { state: 'error'; changed: boolean }
  | { state: 'ready'; revision: number };

/** 도구 아이콘 (글자와 함께 보인다) */
function ToolIcon({ tool }: { tool: MaskTool }) {
  const paths: Record<MaskTool, React.ReactNode> = {
    brush: <path d="M4 20c0-3 2-4 4-4l9-9a2 2 0 0 1 3 3l-9 9c0 2-1 4-4 4H4z" />,
    erase: <path d="M7 20h11M5 14l7-8 6 6-5 6H9z" />,
    polygon: <path d="M5 9l7-5 7 6-3 9H7z" />,
    rectangle: <rect x="4" y="6" width="16" height="12" rx="1" />,
    pan: (
      <path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3" />
    ),
  };
  return (
    <svg
      className="tool-ico"
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[tool]}
    </svg>
  );
}

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

/**
 * 마스크 편집 화면: 원본 사진 위에 서버 마스크를 색으로 겹치고, 브러시·지우개·다각형·사각형으로 획을 더한다.
 * 획은 저장 전까지 이 화면에만 있다 (되돌리기·다시 실행). 저장은 부모가 `strokes()`를 읽어 서버에 보낸다.
 * 사진 보기는 다른 편집기와 같은 ZoomStage다: 휠·집기·+ − 0 키로 확대, Space+끌기·가운데 단추·이동 도구로 이동,
 * 밝기·대비(보기 전용)와 원본 픽셀 좌표. 칠하는 좌표는 원본 크기 상자 안의 위치로 계산하므로 배율과 무관하다.
 * 키보드: 방향키로 십자 표시를 옮기고 Space로 찍는다.
 */
const TOOL_KEYS: Record<string, MaskTool> = {
  b: 'brush',
  e: 'erase',
  p: 'polygon',
  r: 'rectangle',
  h: 'pan',
};

export const MaskCanvas = forwardRef<MaskCanvasHandle, Props>(function MaskCanvas(
  {
    stageProps,
    photo,
    info,
    tools,
    classes,
    activeClass,
    disabled: held,
    showMask,
    onShowMask,
    onState,
    onNewAreas,
    onSave,
    onMaskChanged,
    onPickClass,
    onNavigate,
    redoAccepted,
    undoAccepted,
    onNoDefect,
    onConfirm,
    warning,
    onShown,
    onProblem,
    onRefused,
    overlay,
    pick = null,
  },
  ref,
) {
  const width = info.width;
  const height = info.height;
  const [load, setLoad] = useState<Load>({ state: 'loading' });
  const [tick, setTick] = useState(0); // 마스크를 다시 그릴 때마다 올린다
  const { tool, setTool, setBrush } = tools;
  const diameter = tools.brush({ width, height });
  const [opacity, setOpacity] = useState(60);
  const [strokes, setStrokeState] = useState<MaskStroke[]>([]);
  // 저장은 부모가 strokes()로 읽는다. 획을 놓자마자 사진을 넘겨도(다시 그리기 전) 빠지지 않게 바로 반영한다.
  const strokesNow = useRef<MaskStroke[]>([]);
  const setStrokes = useCallback((next: MaskStroke[]) => {
    strokesNow.current = next;
    setStrokeState(next);
  }, []);
  const [redo, setRedo] = useState<MaskStroke[]>([]);
  const [palette, setPalette] = useState<string[]>(info.classes);
  /** 원본 픽셀 하나가 화면에서 차지하는 px (사진 보기의 배율) */
  const [scale, setScale] = useState(1);
  const [draft, setDraft] = useState<[number, number][]>([]); // 진행 중인 다각형·사각형·브러시의 점
  /** 도구를 바꾸거나 마스크를 숨겨 지운, 마치지 않은 도형. 되돌리기가 이어 그리게 한다. */
  const [dropped, setDropped] = useState<{ tool: MaskTool; points: [number, number][] } | null>(
    null,
  );
  const [hover, setHover] = useState<[number, number] | null>(null);
  const [keyCursor, setKeyCursor] = useState<[number, number] | null>(null);

  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const base = useRef<Raster | null>(null);
  const work = useRef<Raster | null>(null);
  const paletteRef = useRef<string[]>(info.classes);
  // 서버 마스크의 종류 순서. 쿼리를 다시 읽어 배열이 새로 만들어져도 저장 전 획을 버리지 않도록 내용으로만 비교한다.
  const serverClasses = useRef(info.classes);
  serverClasses.current = info.classes;
  const classKey = info.classes.join('\u0001');
  const brush = useRef<{ points: [number, number][]; cls: string | null } | null>(null);
  const frame = useRef(0);
  /** 지금 누르고 있는 동작이 시작되기 전의 도형 점 */
  const beforePress = useRef<[number, number][] | null>(null);

  // 이 사진의 불량 표시를 지우는 요청을 맡았으면 지울 영역으로 확대하고, 칠 대신 바깥 윤곽만 그린다.
  const [outline, setOutline] = useState<MaskOutline | null>(null);
  const removed = useRemovedMarks(photo.id, outline && outline.areas);
  const disabled = held || removed.locked;
  const claimed = useRef(removed.traced);
  claimed.current = removed.traced;
  const outlined = removed.on && strokes.length === 0 && draft.length === 0;
  const outlineBounds = outline && unionRect(outline.areas);

  const renditions = photoRenditions(photo);
  const image = useStagePhoto(photo.id, renditions.base);
  const ready = image.ready && load.state === 'ready' && load.revision === info.revision;
  const restored = useRef<MaskStroke[] | null>(null);
  const shownId = image.ready ? photo.id : null;
  useEffect(() => onShown(shownId), [onShown, shownId]);

  /* ---------- 서버 마스크 읽기 ---------- */
  const [reload, setReload] = useState(0);
  const source = maskSource(info);
  const loadedPhoto = useRef<string | undefined>(undefined);
  const repaint = useRef<{ id: string; revision: number } | null>(null);
  const carried = useRef<{ id: string; revision: number; strokes: MaskStroke[] } | null>(null);
  const notifyAreas = useRef(onNewAreas);
  notifyAreas.current = onNewAreas;
  useEffect(() => {
    let cancelled = false;
    // 사진이나 서버 마스크가 바뀌면 저장 전 획을 버리고 서버 마스크를 새로 읽는다. 바뀐 것이 내 저장을 뒤늦게 안
    // 리비전뿐이면 그 뒤의 획과 다시 실행할 획은 남는다.
    const kept =
      carried.current?.id === photo.id && carried.current.revision === info.revision
        ? carried.current
        : null;
    if (!kept) carried.current = null;
    setLoad({ state: 'loading' });
    setStrokes(kept?.strokes ?? []);
    if (!kept) setRedo([]);
    setDraft([]);
    setDropped(null);
    beforePress.current = null;
    setKeyCursor(null);
    brush.current = null;
    decodeMask(source, width, height)
      .then((raster) => {
        if (cancelled) return;
        carried.current = null;
        const drawn = replay(raster, serverClasses.current, kept?.strokes ?? []);
        if (
          loadedPhoto.current === photo.id &&
          work.current &&
          !sameAreas(work.current, paletteRef.current, drawn.raster, drawn.palette)
        ) {
          // 준비됨을 알리기 전에 입력부터 막고, 실제 픽셀을 그린 뒤 다시 잰다.
          repaint.current = { id: photo.id, revision: info.revision };
          notifyAreas.current(photo.id, info.revision);
        }
        loadedPhoto.current = photo.id;
        base.current = raster;
        setOutline(claimed.current ? traceMask(raster) : null);
        work.current = drawn.raster;
        paletteRef.current = drawn.palette;
        setPalette(drawn.palette);
        setLoad({ state: 'ready', revision: info.revision });
        setTick((t) => t + 1);
      })
      .catch((err) => {
        if (!cancelled) setLoad({ state: 'error', changed: err instanceof MaskChanged });
      });
    return () => {
      cancelled = true;
    };
  }, [source, info.revision, classKey, width, height, photo.id, reload, setStrokes]);

  /* ---------- 배율: 원본 크기 × 배율로 놓인 칸의 너비에서 읽는다 ---------- */
  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const read = () => el.clientWidth > 0 && setScale(el.clientWidth / width);
    read();
    const observer = new ResizeObserver(read);
    observer.observe(el);
    return () => observer.disconnect();
  }, [width, removed.stageKey]);

  /* ---------- 칠하기 ---------- */
  useEffect(() => {
    const c = canvas.current;
    const w = work.current;
    if (!c || !w || load.state !== 'ready') return;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const ctx = c.getContext('2d');
      if (!ctx) return;
      const rgba = rasterToRgba(w, paletteRef.current, classes, 1);
      ctx.putImageData(
        new ImageData(rgba as Uint8ClampedArray<ArrayBuffer>, w.width, w.height),
        0,
        0,
      );
      const pending = repaint.current;
      if (pending) {
        repaint.current = null;
        notifyAreas.current(pending.id, pending.revision);
      }
    });
    return () => cancelAnimationFrame(frame.current);
  }, [tick, load.state, classes, palette, removed.stageKey]);

  // 새 도형을 그리기 시작하면 앞서 지운 도형은 잊는다.
  const open = draft.length > 0;
  useEffect(() => {
    if (open) setDropped(null);
  }, [open]);

  // 부모에 알린다 (획 수, 되돌리기 가능, 칠한 영역)
  useEffect(() => {
    const w = work.current;
    const present = w ? Object.keys(pixelsPerClass(w, palette)) : [];
    onState({
      ready,
      failed: load.state === 'error' || image.failed,
      photoId: photo.id,
      revision: info.revision,
      restored: strokes.length > 0 && restored.current === strokes,
      count: strokes.length,
      drawing: open,
      dropped: dropped !== null,
      canUndo: strokes.length > 0 || dropped !== null,
      canRedo: redo.length > 0,
      redoCount: redo.length,
      painted: present.length > 0,
      classes: present,
    });
    // tick: 마스크가 바뀌면 칠한 종류를 다시 센다.
  }, [
    strokes,
    redo,
    palette,
    tick,
    onState,
    photo.id,
    info.revision,
    ready,
    open,
    dropped,
    load.state,
    image.failed,
  ]);

  /* ---------- 획 더하기·되돌리기 ---------- */
  const rebuildFrom = useCallback((next: MaskStroke[]) => {
    const b = base.current;
    if (!b) return;
    const r = replay(b, serverClasses.current, next);
    work.current = r.raster;
    paletteRef.current = r.palette;
    setPalette(r.palette);
    setTick((t) => t + 1);
  }, []);

  const commit = useCallback(
    (stroke: MaskStroke, alreadyApplied = false) => {
      if (strokes.length >= MAX_STROKES) return onProblem(M.tooManyStrokes);
      if (stroke.points.length > MAX_POINTS) return onProblem(M.tooManyStrokes);
      const w = work.current;
      if (!w) return;
      const nextPalette = paletteAfter(paletteRef.current, [stroke]);
      if (!alreadyApplied) applyStroke(w, nextPalette, stroke);
      if (nextPalette.length !== paletteRef.current.length) {
        paletteRef.current = nextPalette;
        setPalette(nextPalette);
      }
      setStrokes([...strokesNow.current, stroke]);
      setRedo([]);
      setDropped(null);
      setTick((t) => t + 1);
    },
    [strokes.length, onProblem, setStrokes],
  );

  const undo = useCallback(() => {
    if (dropped) {
      setTool(dropped.tool);
      setDraft(dropped.points);
      // 이어서 누르는 Enter·Esc는 되돌리기 단추가 아니라 돌아온 도형에 쓰인다.
      stage.current?.focus({ preventScroll: true });
      return;
    }
    if (strokes.length === 0) return undoAccepted?.();
    const last = strokes[strokes.length - 1] as MaskStroke;
    const next = strokes.slice(0, -1);
    setStrokes(next);
    setRedo((r) => [...r, last]);
    rebuildFrom(next);
  }, [strokes, rebuildFrom, undoAccepted, setStrokes, dropped, setTool]);

  const redoStroke = useCallback(() => {
    const last = redo[redo.length - 1];
    if (!last) return redoAccepted?.();
    const next = [...strokes, last];
    setRedo((r) => r.slice(0, -1));
    setStrokes(next);
    rebuildFrom(next);
  }, [redo, strokes, rebuildFrom, redoAccepted, setStrokes]);

  useImperativeHandle(
    ref,
    () => ({
      strokes: () => strokesNow.current,
      snapshot: () =>
        work.current
          ? { raster: cloneRaster(work.current), classes: paletteRef.current }
          : undefined,
      areas: () => (work.current ? countAreas(work.current) : 0),
      drawing: () => brush.current !== null || draft.length > 0,
      undo,
      redo: redoStroke,
      rebase: (revision, rest) => {
        carried.current = { id: photo.id, revision, strokes: rest };
      },
      restore: (next: MaskStroke[]) => {
        if (!ready || !base.current || strokesNow.current.length || next.length > MAX_STROKES)
          return false;
        restored.current = next;
        setStrokes(next);
        setRedo([]);
        rebuildFrom(next);
        return true;
      },
    }),
    [undo, redoStroke, ready, rebuildFrom, setStrokes, draft.length, photo.id],
  );

  const cls = tool === 'erase' ? null : activeClass || null;
  const needsClass = tool !== 'erase' && tool !== 'pan';
  const blocked = disabled || !ready || (needsClass && !activeClass);

  const closePolygon = useCallback(() => {
    if (blocked) return;
    if (draft.length >= 3) commit({ kind: 'polygon', cls, points: draft });
    setDraft([]);
  }, [draft, cls, commit, blocked]);

  /* ---------- 포인터 ---------- */
  const toImage = (clientX: number, clientY: number): [number, number] => {
    const r = stage.current?.getBoundingClientRect();
    if (!r || r.width === 0) return [0, 0];
    return [
      clamp(((clientX - r.left) / r.width) * width, 0, width),
      clamp(((clientY - r.top) / r.height) * height, 0, height),
    ];
  };

  const brushSegment = (from: [number, number], to: [number, number], value: string | null) => {
    const w = work.current;
    if (!w) return;
    const pal = value
      ? paletteAfter(paletteRef.current, [{ kind: 'brush', cls: value, points: [] }])
      : paletteRef.current;
    if (pal.length !== paletteRef.current.length) {
      paletteRef.current = pal;
      setPalette(pal);
    }
    applyStroke(w, pal, { kind: 'brush', cls: value, points: [from, to], diameter });
    setTick((t) => t + 1);
  };

  /** 끌기·집기로 사진을 옮기기 시작하면 지금 누른 동작만 없던 일로 한다. 앞서 찍은 꼭짓점은 남는다. */
  const cancelGesture = useCallback(() => {
    if (brush.current) {
      brush.current = null;
      rebuildFrom(strokesNow.current);
    }
    if (beforePress.current) setDraft(beforePress.current);
    beforePress.current = null;
  }, [rebuildFrom]);

  /** 마치지 않은 도형을 지우고 그렇다고 알린다. 되돌리기를 누르면 다시 이어 그린다. */
  const dropDraft = () => {
    if (draft.length > 0 && !pick) {
      setDropped({ tool, points: draft });
      onProblem(L.outlineDropped);
    }
    setDraft([]);
  };
  const chooseTool = (next: MaskTool) => {
    if (next === tool) return;
    cancelGesture();
    dropDraft();
    setTool(next);
  };

  const changeVisibility = (visible: boolean) => {
    if (!visible) {
      cancelGesture();
      dropDraft();
      setKeyCursor(null);
    }
    onShowMask(visible);
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (!e.isPrimary && e.pointerType !== 'mouse') return;
    stage.current?.focus({ preventScroll: true });
    if (!showMask || tool === 'pan' || e.button !== 0) return;
    if (disabled || !ready) return onRefused();
    const p = toImage(e.clientX, e.clientY);
    if (pick) {
      setKeyCursor(null);
      if (pick.kind === 'point') return pick.onPick([Math.floor(p[0]), Math.floor(p[1])]);
      beforePress.current = [];
      setDraft([p, p]);
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }
    if (blocked) return;
    setKeyCursor(null);
    if (tool === 'brush' || tool === 'erase') {
      brush.current = { points: [p], cls };
      brushSegment(p, p, cls);
      e.currentTarget.setPointerCapture(e.pointerId);
    } else if (tool === 'rectangle') {
      // 첫 꼭짓점을 눌러 두었으면 이 누름은 맞은편 꼭짓점이다.
      beforePress.current = draft;
      setDraft([draft[0] ?? p, p]);
      e.currentTarget.setPointerCapture(e.pointerId);
    } else if (tool === 'polygon') {
      const first = draft[0];
      if (first && draft.length >= 3 && Math.hypot(p[0] - first[0], p[1] - first[1]) * scale <= 10)
        closePolygon();
      else {
        beforePress.current = draft;
        setDraft([...draft, p]);
      }
    }
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!showMask) return;
    const p = toImage(e.clientX, e.clientY);
    setHover(p);
    if (pick?.kind === 'box' && draft.length === 2 && e.buttons === 1) {
      setDraft([draft[0] as [number, number], p]);
      return;
    }
    const b = brush.current;
    if (b) {
      const last = b.points[b.points.length - 1] as [number, number];
      if (Math.hypot(p[0] - last[0], p[1] - last[1]) >= 1 && b.points.length < MAX_POINTS) {
        b.points.push(p);
        brushSegment(last, p, b.cls);
      }
    } else if (tool === 'rectangle' && draft.length === 2 && e.buttons === 1) {
      setDraft([draft[0] as [number, number], p]);
    }
  };

  const saidSmall = useRef(false);
  const tooSmall = () => {
    if (!saidSmall.current) onProblem(L.tooSmallArea);
    saidSmall.current = true;
  };

  const onPointerUp = () => {
    if (disabled || !ready || !showMask) {
      // 그리는 사이에 막혔다: 지금까지 그린 것을 받지 않는다. 꼭짓점을 찍어 둔 도형은 놓는 때에 버리지 않는다.
      if (brush.current || beforePress.current) onRefused();
      return cancelGesture();
    }
    if (pick?.kind === 'box') {
      if (draft.length === 2) {
        const [a, c] = draft as [[number, number], [number, number]];
        const x = Math.min(a[0], c[0]);
        const y = Math.min(a[1], c[1]);
        const w = Math.abs(a[0] - c[0]);
        const h = Math.abs(a[1] - c[1]);
        if (w * scale >= DRAG_PX && h * scale >= DRAG_PX) pick.onPick([x, y, w, h]);
        else if (w || h) tooSmall();
      }
      beforePress.current = null;
      setDraft([]);
      return;
    }
    const before = beforePress.current ?? [];
    beforePress.current = null;
    const b = brush.current;
    if (b) {
      brush.current = null;
      commit({ kind: 'brush', cls: b.cls, points: b.points, diameter }, true);
    } else if (tool === 'rectangle' && draft.length === 2) {
      const [a, c] = draft as [[number, number], [number, number]];
      const w = Math.abs(a[0] - c[0]);
      const h = Math.abs(a[1] - c[1]);
      const dragged = w * scale >= DRAG_PX || h * scale >= DRAG_PX;
      if (dragged && w >= 1 && h >= 1) {
        commit({ kind: 'rectangle', cls, points: [a, c] });
        setDraft([]);
      } else if (!dragged && before.length === 0) {
        // 끌지 않고 눌렀다: 첫 꼭짓점이다. 맞은편 꼭짓점을 누르면 그린다.
        setDraft([a]);
      } else {
        tooSmall();
        setDraft(before);
      }
    }
  };

  /* ---------- 키보드 ---------- */
  // 키보드 십자 표시는 화면에서 약 6 px씩 (Shift는 8배) 옮긴다.
  const step = Math.max(1, Math.round(6 / scale));
  const widest = largestBrush({ width, height });
  const resizeBrush = (grow: boolean) =>
    setBrush(clamp(Math.round(diameter * (grow ? 1.25 : 0.8)) + (grow ? 1 : -1), 1, widest));
  // 편집 영역 밖(사진 띠, 본문)에 초점이 있어도 단축키 목록의 도구·표시·브러시 크기·저장 키가 같은 일을 한다.
  // [ ], 1–9, C, Shift+N과 되돌리기는 화면(SegmentationEditor)이 맡고, 십자 표시 키는 편집 영역 안에서만 쓴다.
  const outsideKey = useRef<(e: globalThis.KeyboardEvent) => void>(() => undefined);
  outsideKey.current = (e) => {
    const t = e.target;
    if (e.defaultPrevented || e.repeat || e.altKey || editorKeysBlocked(t)) return;
    if (t instanceof Element && t.closest('.maskedit')) return;
    const key = e.key.toLowerCase();
    if (e.key === 'Escape' && draft.length > 0) {
      e.preventDefault();
      return setDraft([]);
    }
    if (e.ctrlKey || e.metaKey) {
      if (key !== 's') return;
      e.preventDefault();
      return onSave();
    }
    if (TOOL_KEYS[key]) {
      e.preventDefault();
      return chooseTool(TOOL_KEYS[key] as MaskTool);
    }
    if (key === 'o' && !e.shiftKey) {
      e.preventDefault();
      return changeVisibility(!showMask);
    }
    if (e.key === ',' || e.key === '.') {
      e.preventDefault();
      return resizeBrush(e.key === '.');
    }
  };
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => outsideKey.current(e);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    // 도구·크기·표시를 누른 뒤에도 글자 키는 그대로 동작한다. 글자를 쓰는 칸에서만 멈춘다.
    if (editorKeysBlocked(target)) return;
    const onStage = target === stage.current;
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (mod && key === 'z') {
      e.preventDefault();
      if (disabled || !ready) return;
      return e.shiftKey ? redoStroke() : undo();
    }
    if (mod && key === 'y') {
      e.preventDefault();
      if (disabled || !ready) return;
      return redoStroke();
    }
    if (mod && key === 's') {
      e.preventDefault();
      return onSave();
    }
    if (mod || e.altKey) return;
    if (TOOL_KEYS[key]) {
      e.preventDefault();
      return chooseTool(TOOL_KEYS[key] as MaskTool);
    }
    if (/^[1-9]$/.test(e.key)) return onPickClass(Number(e.key) - 1);
    // 모든 사진 편집 화면에 같은 키: [ ] 사진, Shift+N 결함 없음, O 겹침 표시. 브러시 크기는 쉼표·마침표.
    if (e.key === '[' || e.key === ']') {
      e.preventDefault();
      return onNavigate(e.key === ']' ? 1 : -1);
    }
    if (e.key === 'N' && e.shiftKey) {
      e.preventDefault();
      if (!e.repeat) return onNoDefect();
      return;
    }
    if (key === 'c') {
      e.preventDefault();
      if (!e.repeat) return onConfirm();
      return;
    }
    if (key === 'o' && !e.shiftKey) {
      e.preventDefault();
      return changeVisibility(!showMask);
    }
    if (e.key === ',' || e.key === '.') {
      e.preventDefault();
      return resizeBrush(e.key === '.');
    }
    // + − 0 (Shift+0)은 사진 보기가 받는다.
    if (e.key.startsWith('Page') && target instanceof HTMLInputElement) return;
    if (e.key === 'PageUp') {
      e.preventDefault();
      return onNavigate(-1);
    }
    if (e.key === 'PageDown') {
      e.preventDefault();
      return onNavigate(1);
    }
    if (e.key === 'Escape' && (draft.length > 0 || keyCursor)) {
      e.preventDefault();
      setDraft([]);
      return setKeyCursor(null);
    }
    if (e.key === 'Backspace' && tool === 'polygon' && draft.length > 0) {
      e.preventDefault();
      return setDraft((d) => d.slice(0, -1));
    }
    if (!onStage) return;
    // 포인터가 사진 위에 있으면 Space는 사진 보기의 이동(Space+끌기)이다. 키보드 십자 표시를 쓰는 중이면 찍기다.
    if (e.key === ' ' && hover && !keyCursor) return;
    if (e.key === ' ' && !e.repeat) {
      e.preventDefault();
      if (tool === 'pan' || !showMask) return;
      if (!keyCursor) return setKeyCursor([width / 2, height / 2]);
      if (blocked) return;
      const p = keyCursor;
      if (tool === 'brush' || tool === 'erase')
        return commit({ kind: 'brush', cls, points: [p], diameter });
      if (tool === 'polygon') return setDraft((d) => [...d, p]);
      if (tool === 'rectangle') {
        if (draft.length === 1) {
          const a = draft[0] as [number, number];
          setDraft([]);
          if (Math.abs(a[0] - p[0]) >= 1 && Math.abs(a[1] - p[1]) >= 1)
            commit({ kind: 'rectangle', cls, points: [a, p] });
          return;
        }
        return setDraft([p]);
      }
      return;
    }
    if (e.key === 'Enter' && tool === 'polygon') {
      e.preventDefault();
      return closePolygon();
    }
    const arrows: Record<string, [number, number]> = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    };
    const a = arrows[e.key];
    if (a) {
      e.preventDefault();
      const k = e.shiftKey ? step * 8 : step;
      const [x, y] = keyCursor ?? [width / 2, height / 2];
      setKeyCursor([clamp(x + a[0] * k, 0, width), clamp(y + a[1] * k, 0, height)]);
    }
  };

  const hint =
    tool === 'polygon'
      ? M.polygonHint
      : tool === 'rectangle'
        ? draft.length === 1
          ? L.secondCorner
          : M.rectangleHint
        : null;
  const cursorStyle =
    tool === 'pan' ? undefined : pick ? 'crosshair' : blocked ? 'not-allowed' : 'crosshair';
  const boxPicking = pick?.kind === 'box';
  const colour = cls ? classColor(classes, cls) : '#ffffff';
  const kc = keyCursor;
  const corner = draft[0];
  /** 사각형의 맞은편 꼭짓점: 끄는 자리, 십자 표시, 포인터 순서로 따른다 */
  const opposite = draft[1] ?? kc ?? hover ?? corner;

  return (
    <div className="maskedit" onKeyDown={onKeyDown}>
      <div className="mask-tools" role="toolbar" aria-label={M.toolsLabel}>
        <div className="seg" role="radiogroup" aria-label={M.toolsLabel}>
          {TOOLS.map(({ tool: t, key }) => (
            <label key={t} title={`${M.tools[t]} (${key})`}>
              <input
                type="radio"
                name="mask-tool"
                checked={tool === t}
                onChange={() => chooseTool(t)}
              />
              <ToolIcon tool={t} />
              <span className="tool-name">{M.tools[t]}</span>
            </label>
          ))}
        </div>
        <label className="range-field">
          {M.brushSize}
          <input
            type="range"
            min={1}
            max={widest}
            value={diameter}
            disabled={tool !== 'brush' && tool !== 'erase'}
            onChange={(e) => setBrush(e.target.valueAsNumber)}
          />
          <span className="small muted mono">{M.px(diameter)}</span>
        </label>
        <div className="row">
          <label className="check">
            <input
              type="checkbox"
              checked={showMask}
              onChange={(e) => changeVisibility(e.target.checked)}
            />
            {M.showMask}
          </label>
          <label className="range-field">
            {M.maskOpacity}
            <input
              type="range"
              min={10}
              max={100}
              step={5}
              value={opacity}
              disabled={!showMask}
              onChange={(e) => setOpacity(e.target.valueAsNumber)}
            />
          </label>
        </div>
      </div>

      <ZoomStage
        {...stageProps}
        key={removed.stageKey}
        initialFrame={removed.frame}
        toolbarEnd={removed.steps}
        image={{ width, height }}
        src={renditions.base}
        baseLongSide={renditions.baseLongSide}
        detailSrc={renditions.detail}
        alt={photo.file}
        name={photo.file}
        mode={tool === 'pan' ? 'view' : 'editor'}
        {...image.stage}
        rememberKey={removed.framed ? undefined : tools.viewKey({ width, height })}
        adjustScope="mask-editor"
        className="mask-view"
        stable
        notice={
          image.notice ??
          warning ??
          (!showMask ? (
            <p className="mask-hint" role="status">
              {outlined ? RM.hidden : M.maskHidden}
            </p>
          ) : (
            // 도구 안내(다각형·사각형·키보드 십자 표시)만 사진 위에 보인다. 기본 키 안내는 화면 읽기 프로그램에만 읽힌다.
            <p
              className={kc || hint ? 'mask-hint' : 'mask-hint sr'}
              id="mask-help"
              aria-live="polite"
            >
              {kc ? M.position(Math.round(kc[0]), Math.round(kc[1])) : (hint ?? M.help[3])}
            </p>
          ))
        }
        onGestureStart={cancelGesture}
      >
        <div
          ref={stage}
          className="mask-stage"
          tabIndex={0}
          role="application"
          aria-label={M.stageAria(photo.file)}
          aria-describedby="mask-help"
          aria-busy={!ready && load.state !== 'error' && !image.failed}
          data-picking={pick?.kind}
          style={{ cursor: cursorStyle }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={() => (brush.current ? onPointerUp() : cancelGesture())}
          onPointerLeave={() => setHover(null)}
          onDoubleClick={() => tool === 'polygon' && !pick && closePolygon()}
        >
          <canvas
            ref={canvas}
            width={width}
            height={height}
            className="mask-paint"
            style={{ opacity: showMask && !outlined ? opacity / 100 : 0 }}
          />
          <svg
            className="mask-svg"
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {outlined && showMask && outline && outlineBounds && (
              <OutsideOutline
                testId="removed-marks"
                path={outline.path}
                bounds={outlineBounds}
                scale={scale}
                color="var(--mark-amber)"
              />
            )}
            {draft.length >= 1 && tool === 'polygon' && !pick && (
              <>
                <polyline
                  points={[...draft, ...(hover ? [hover] : [])].map((p) => p.join(',')).join(' ')}
                  fill="none"
                  stroke={colour}
                  strokeWidth={2}
                  vectorEffect="non-scaling-stroke"
                />
                {draft.map((p, i) => (
                  <circle
                    key={i}
                    cx={p[0]}
                    cy={p[1]}
                    r={(i === 0 ? 6 : 4) / scale}
                    fill="#fff"
                    stroke={colour}
                    strokeWidth={2}
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
              </>
            )}
            {(tool === 'rectangle' || boxPicking) && corner && opposite && (
              <>
                <rect
                  x={Math.min(corner[0], opposite[0])}
                  y={Math.min(corner[1], opposite[1])}
                  width={Math.abs(corner[0] - opposite[0])}
                  height={Math.abs(corner[1] - opposite[1])}
                  fill="none"
                  stroke={colour}
                  strokeWidth={2}
                  strokeDasharray="6 4"
                  vectorEffect="non-scaling-stroke"
                />
                {draft.length === 1 && (
                  <circle
                    cx={corner[0]}
                    cy={corner[1]}
                    r={4 / scale}
                    fill="#fff"
                    stroke={colour}
                    strokeWidth={2}
                    vectorEffect="non-scaling-stroke"
                  />
                )}
              </>
            )}
            {hover && !kc && !pick && (tool === 'brush' || tool === 'erase') && !blocked && (
              <circle
                cx={hover[0]}
                cy={hover[1]}
                r={Math.max(0.5, diameter / 2)}
                fill="none"
                stroke={colour}
                strokeWidth={1.5}
                vectorEffect="non-scaling-stroke"
              />
            )}
            {kc && (
              <g stroke="#fff" strokeWidth={1.5} vectorEffect="non-scaling-stroke">
                <line
                  x1={kc[0] - 12 / scale}
                  x2={kc[0] + 12 / scale}
                  y1={kc[1]}
                  y2={kc[1]}
                  vectorEffect="non-scaling-stroke"
                />
                <line
                  y1={kc[1] - 12 / scale}
                  y2={kc[1] + 12 / scale}
                  x1={kc[0]}
                  x2={kc[0]}
                  vectorEffect="non-scaling-stroke"
                />
                {(tool === 'brush' || tool === 'erase') && (
                  <circle
                    cx={kc[0]}
                    cy={kc[1]}
                    r={Math.max(0.5, diameter / 2)}
                    fill="none"
                    vectorEffect="non-scaling-stroke"
                  />
                )}
              </g>
            )}
          </svg>
          {load.state === 'loading' && (
            <div className="mask-state" role="status">
              {M.maskLoading}
            </div>
          )}
          {load.state === 'error' && (
            <div className="mask-state" role="alert">
              <p>{load.changed ? M.maskChanged : M.maskFailed}</p>
              <Button
                size="sm"
                onClick={load.changed ? onMaskChanged : () => setReload((n) => n + 1)}
              >
                {M.maskRetry}
              </Button>
            </div>
          )}
          {showMask && overlay}
        </div>
      </ZoomStage>
    </div>
  );
});
