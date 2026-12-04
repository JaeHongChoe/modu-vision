import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react';
import type { MaskInfo, MaskStroke } from '../../api/segmentation';
import type { Photo } from '../../api/types';
import { Button } from '../../components/Button';
import { decodeMask } from '../../components/maskImage';
import {
  MAX_POINTS,
  MAX_STROKES,
  applyStroke,
  classColor,
  paletteAfter,
  pixelsPerClass,
  rasterToRgba,
  replay,
  type Raster,
} from '../../domain/mask';
import { segmentation as M } from '../../messages';

export type MaskTool = 'brush' | 'erase' | 'polygon' | 'rectangle' | 'pan';

export interface MaskCanvasHandle {
  /** 저장하지 않은 획 (서버의 지금 마스크 위에 더한다) */
  strokes: () => MaskStroke[];
}

export interface MaskCanvasState {
  count: number;
  canUndo: boolean;
  canRedo: boolean;
  /** 지금 마스크에 칠한 영역이 있는가 */
  painted: boolean;
  /** 칠한 종류 */
  classes: string[];
}

interface Props {
  redoAccepted?: (() => void) | undefined;
  undoAccepted?: (() => void) | undefined;
  photo: Photo;
  info: MaskInfo;
  /** 프로젝트의 결함 종류 (색의 순서) */
  classes: readonly string[];
  activeClass: string;
  disabled: boolean;
  onState: (s: MaskCanvasState) => void;
  onSave: () => void;
  onPickClass: (index: number) => void;
  onNavigate: (delta: number) => void;
  /** Shift+N: 결함 없음으로 저장하고 다음 사진 */
  onNoDefect: () => void;
  /** 한도를 넘는 등 그릴 수 없을 때 알린다 */
  onProblem: (message: string) => void;
}

const TOOLS: { tool: MaskTool; key: string }[] = [
  { tool: 'brush', key: 'B' },
  { tool: 'erase', key: 'E' },
  { tool: 'polygon', key: 'P' },
  { tool: 'rectangle', key: 'R' },
  { tool: 'pan', key: 'H' },
];

const MIN_ZOOM = 1;
const MAX_ZOOM = 16;

type Load = { state: 'loading' } | { state: 'error' } | { state: 'ready' };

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
 * 확대·이동: 마우스 휠, 이동 도구, Space를 누른 채 끌기. 키보드: 방향키로 십자 표시를 옮기고 Space로 찍는다.
 */
export const MaskCanvas = forwardRef<MaskCanvasHandle, Props>(function MaskCanvas(
  {
    photo,
    info,
    classes,
    activeClass,
    disabled,
    onState,
    onSave,
    onPickClass,
    onNavigate,
    redoAccepted,
    undoAccepted,
    onNoDefect,
    onProblem,
  },
  ref,
) {
  const width = info.width;
  const height = info.height;
  const [load, setLoad] = useState<Load>({ state: 'loading' });
  const [tick, setTick] = useState(0); // 마스크를 다시 그릴 때마다 올린다
  const [tool, setTool] = useState<MaskTool>('brush');
  const [diameter, setDiameter] = useState(() =>
    Math.max(3, Math.round(Math.min(width, height) / 40)),
  );
  const [showMask, setShowMask] = useState(true);
  const [opacity, setOpacity] = useState(60);
  const [strokes, setStrokes] = useState<MaskStroke[]>([]);
  const [redo, setRedo] = useState<MaskStroke[]>([]);
  const [palette, setPalette] = useState<string[]>(info.classes);
  const [view, setView] = useState({ z: 1, x: 0, y: 0 });
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [draft, setDraft] = useState<[number, number][]>([]); // 진행 중인 다각형·사각형·브러시의 점
  const [hover, setHover] = useState<[number, number] | null>(null);
  const [keyCursor, setKeyCursor] = useState<[number, number] | null>(null);
  const [spaceDown, setSpaceDown] = useState(false);

  const viewport = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const base = useRef<Raster | null>(null);
  const work = useRef<Raster | null>(null);
  const paletteRef = useRef<string[]>(info.classes);
  // 서버 마스크의 종류 순서. 쿼리를 다시 읽어 배열이 새로 만들어져도 저장 전 획을 버리지 않도록 내용으로만 비교한다.
  const serverClasses = useRef(info.classes);
  serverClasses.current = info.classes;
  const classKey = info.classes.join('\u0001');
  const pan = useRef<{ px: number; py: number; x: number; y: number } | null>(null);
  const brush = useRef<{ points: [number, number][]; cls: string | null } | null>(null);
  const frame = useRef(0);

  const fitted = size.w > 0 && size.h > 0;
  const boxW = fitted ? Math.min(size.w, (size.h * width) / height) : 0;
  const boxH = fitted ? (boxW * height) / width : 0;
  const scale = boxW > 0 ? (boxW * view.z) / width : 1; // 원본 픽셀 하나가 화면에서 차지하는 px

  useImperativeHandle(ref, () => ({ strokes: () => strokes }), [strokes]);

  /* ---------- 서버 마스크 읽기 ---------- */
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let cancelled = false;
    // 사진이나 서버 마스크가 바뀌면 저장 전 획을 버리고 서버 마스크를 새로 읽는다.
    setLoad({ state: 'loading' });
    setStrokes([]);
    setRedo([]);
    setDraft([]);
    setKeyCursor(null);
    brush.current = null;
    decodeMask(
      `${info.maskUrl}${info.maskUrl.startsWith('data:') ? '' : `?r=${info.revision}`}`,
      width,
      height,
    )
      .then((raster) => {
        if (cancelled) return;
        base.current = raster;
        work.current = { ...raster, data: raster.data.slice() };
        paletteRef.current = serverClasses.current;
        setPalette(serverClasses.current);
        setLoad({ state: 'ready' });
        setTick((t) => t + 1);
      })
      .catch(() => {
        if (!cancelled) setLoad({ state: 'error' });
      });
    return () => {
      cancelled = true;
    };
  }, [info.maskUrl, info.revision, classKey, width, height, photo.id, reload]);

  /* ---------- 화면 크기에 맞춤 ---------- */
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    const read = () => setSize({ w: el.clientWidth, h: el.clientHeight });
    read();
    const observer = new ResizeObserver(read);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const fit = useCallback(() => {
    setView({ z: 1, x: (size.w - boxW) / 2, y: (size.h - boxH) / 2 });
  }, [size.w, size.h, boxW, boxH]);

  useEffect(() => {
    if (fitted) fit();
    // 사진이 바뀌거나 칸 크기가 바뀌면 맞춤으로 돌아간다.
  }, [fitted, fit, photo.id]);

  const clampView = useCallback(
    (v: { z: number; x: number; y: number }) => ({
      z: v.z,
      x: clamp(v.x, 48 - boxW * v.z, size.w - 48),
      y: clamp(v.y, 48 - boxH * v.z, size.h - 48),
    }),
    [boxW, boxH, size.w, size.h],
  );

  const zoomAt = useCallback(
    (factor: number, px: number, py: number) => {
      setView((v) => {
        const z = clamp(v.z * factor, MIN_ZOOM, MAX_ZOOM);
        return clampView({ z, x: px - ((px - v.x) * z) / v.z, y: py - ((py - v.y) * z) / v.z });
      });
    },
    [clampView],
  );

  // 휠 확대: 브라우저가 페이지를 스크롤하지 않도록 passive 없이 붙인다.
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [zoomAt]);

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
    });
    return () => cancelAnimationFrame(frame.current);
  }, [tick, load.state, classes, palette]);

  // 부모에 알린다 (획 수, 되돌리기 가능, 칠한 영역)
  useEffect(() => {
    const w = work.current;
    const present = w ? Object.keys(pixelsPerClass(w, palette)) : [];
    onState({
      count: strokes.length,
      canUndo: strokes.length > 0,
      canRedo: redo.length > 0,
      painted: present.length > 0,
      classes: present,
    });
    // tick: 마스크가 바뀌면 칠한 종류를 다시 센다.
  }, [strokes, redo, palette, tick, onState]);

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
      setStrokes((s) => [...s, stroke]);
      setRedo([]);
      setTick((t) => t + 1);
    },
    [strokes.length, onProblem],
  );

  const undo = useCallback(() => {
    if (strokes.length === 0) return undoAccepted?.();
    const last = strokes[strokes.length - 1] as MaskStroke;
    const next = strokes.slice(0, -1);
    setStrokes(next);
    setRedo((r) => [...r, last]);
    rebuildFrom(next);
  }, [strokes, rebuildFrom, undoAccepted]);

  const redoStroke = useCallback(() => {
    const last = redo[redo.length - 1];
    if (!last) return redoAccepted?.();
    const next = [...strokes, last];
    setRedo((r) => r.slice(0, -1));
    setStrokes(next);
    rebuildFrom(next);
  }, [redo, strokes, rebuildFrom, redoAccepted]);

  const cls = tool === 'erase' ? null : activeClass || null;
  const needsClass = tool !== 'erase' && tool !== 'pan';
  const blocked = disabled || load.state !== 'ready' || (needsClass && !activeClass);

  const closePolygon = useCallback(() => {
    if (draft.length >= 3) commit({ kind: 'polygon', cls, points: draft });
    setDraft([]);
  }, [draft, cls, commit]);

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

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (!e.isPrimary && e.pointerType !== 'mouse') return;
    stage.current?.focus({ preventScroll: true });
    const panning = tool === 'pan' || spaceDown || e.button === 1;
    if (panning) {
      pan.current = { px: e.clientX, py: e.clientY, x: view.x, y: view.y };
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }
    if (e.button !== 0 || blocked) return;
    const p = toImage(e.clientX, e.clientY);
    setKeyCursor(null);
    if (tool === 'brush' || tool === 'erase') {
      brush.current = { points: [p], cls };
      brushSegment(p, p, cls);
      e.currentTarget.setPointerCapture(e.pointerId);
    } else if (tool === 'rectangle') {
      setDraft([p, p]);
      e.currentTarget.setPointerCapture(e.pointerId);
    } else if (tool === 'polygon') {
      const first = draft[0];
      if (first && draft.length >= 3 && Math.hypot(p[0] - first[0], p[1] - first[1]) * scale <= 10)
        closePolygon();
      else setDraft((d) => [...d, p]);
    }
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const p = toImage(e.clientX, e.clientY);
    setHover(p);
    if (pan.current) {
      const a = pan.current;
      setView((v) => clampView({ z: v.z, x: a.x + e.clientX - a.px, y: a.y + e.clientY - a.py }));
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

  const onPointerUp = () => {
    pan.current = null;
    const b = brush.current;
    if (b) {
      brush.current = null;
      commit({ kind: 'brush', cls: b.cls, points: b.points, diameter }, true);
    } else if (tool === 'rectangle' && draft.length === 2) {
      const [a, c] = draft as [[number, number], [number, number]];
      if (Math.abs(a[0] - c[0]) >= 1 && Math.abs(a[1] - c[1]) >= 1)
        commit({ kind: 'rectangle', cls, points: [a, c] });
      setDraft([]);
    }
  };

  /* ---------- 키보드 ---------- */
  const step = Math.max(1, Math.round(Math.min(width, height) / 100 / view.z));
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    if (
      target instanceof HTMLInputElement ||
      target instanceof HTMLSelectElement ||
      target instanceof HTMLTextAreaElement
    )
      return;
    const onStage = target === stage.current;
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (mod && key === 'z') {
      e.preventDefault();
      return e.shiftKey ? redoStroke() : undo();
    }
    if (mod && key === 'y') {
      e.preventDefault();
      return redoStroke();
    }
    if (mod && key === 's') {
      e.preventDefault();
      return onSave();
    }
    if (mod || e.altKey) return;
    const tools: Record<string, MaskTool> = {
      b: 'brush',
      e: 'erase',
      p: 'polygon',
      r: 'rectangle',
      h: 'pan',
    };
    if (tools[key]) {
      e.preventDefault();
      setDraft([]);
      return setTool(tools[key] as MaskTool);
    }
    if (/^[1-9]$/.test(e.key)) return onPickClass(Number(e.key) - 1);
    // 모든 사진 편집 화면에 같은 키: [ ] 사진, Shift+N 결함 없음, O 겹침 표시. 브러시 크기는 쉼표·마침표.
    if (e.key === '[' || e.key === ']') {
      e.preventDefault();
      return onNavigate(e.key === ']' ? 1 : -1);
    }
    if (e.key === 'N' && e.shiftKey) {
      e.preventDefault();
      return onNoDefect();
    }
    if (key === 'o' && !e.shiftKey) {
      e.preventDefault();
      return setShowMask((v) => !v);
    }
    if (e.key === ',' || e.key === '.') {
      e.preventDefault();
      const grow = e.key === '.';
      return setDiameter((d) =>
        clamp(
          Math.round(d * (grow ? 1.25 : 0.8)) + (grow ? 1 : -1),
          1,
          Math.max(8, Math.round(Math.max(width, height) / 4)),
        ),
      );
    }
    if (e.key === '+' || e.key === '=') return zoomAt(1.25, size.w / 2, size.h / 2);
    if (e.key === '-') return zoomAt(0.8, size.w / 2, size.h / 2);
    if (e.key === '0') return fit();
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
    if (e.key === ' ' && !e.repeat) {
      e.preventDefault();
      if (tool === 'pan') return;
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

  const onKeyUp = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === ' ') setSpaceDown(false);
  };
  const markSpace = (e: KeyboardEvent<HTMLDivElement>) => {
    // 이동 단축키: 포인터가 칸 안에 있고 칸에 초점이 있을 때 Space를 누른 채 끌면 이동한다.
    if (e.key === ' ' && hover && e.target === stage.current && !keyCursor) setSpaceDown(true);
  };

  const hint = tool === 'polygon' ? M.polygonHint : tool === 'rectangle' ? M.rectangleHint : null;
  const cursorStyle =
    tool === 'pan' || spaceDown
      ? pan.current
        ? 'grabbing'
        : 'grab'
      : blocked
        ? 'not-allowed'
        : 'crosshair';
  const colour = cls ? classColor(classes, cls) : '#ffffff';
  const kc = keyCursor;

  return (
    <div
      className="maskedit"
      onKeyDown={(e) => {
        markSpace(e);
        onKeyDown(e);
      }}
      onKeyUp={onKeyUp}
    >
      <div className="mask-tools" role="toolbar" aria-label={M.toolsLabel}>
        <div className="seg" role="radiogroup" aria-label={M.toolsLabel}>
          {TOOLS.map(({ tool: t, key }) => (
            <label key={t} title={`${M.tools[t]} (${key})`}>
              <input
                type="radio"
                name="mask-tool"
                checked={tool === t}
                onChange={() => {
                  setDraft([]);
                  setTool(t);
                }}
              />
              <ToolIcon tool={t} />
              <span>{M.tools[t]}</span>
            </label>
          ))}
        </div>
        <label className="range-field">
          {M.brushSize}
          <input
            type="range"
            min={1}
            max={Math.max(8, Math.round(Math.max(width, height) / 4))}
            value={diameter}
            disabled={tool !== 'brush' && tool !== 'erase'}
            onChange={(e) => setDiameter(e.target.valueAsNumber)}
          />
          <span className="small muted mono">{M.px(diameter)}</span>
        </label>
        <div className="row">
          <Button
            size="sm"
            disabled={(!undoAccepted && strokes.length === 0) || disabled}
            onClick={undo}
            title="Ctrl+Z"
          >
            {M.undo}
          </Button>
          <Button
            size="sm"
            disabled={(!redoAccepted && redo.length === 0) || disabled}
            onClick={redoStroke}
            title="Ctrl+Shift+Z"
          >
            {M.redo}
          </Button>
        </div>
        <div className="row">
          <Button
            size="sm"
            aria-label={M.zoomOut}
            onClick={() => zoomAt(0.8, size.w / 2, size.h / 2)}
            title="−"
          >
            −
          </Button>
          <span className="small muted mono zoom-value" aria-live="polite">
            {M.zoomValue(Math.round(view.z * 100))}
          </span>
          <Button
            size="sm"
            aria-label={M.zoomIn}
            onClick={() => zoomAt(1.25, size.w / 2, size.h / 2)}
            title="+"
          >
            +
          </Button>
          <Button size="sm" onClick={fit} title="0">
            {M.zoomFit}
          </Button>
        </div>
        <div className="row">
          <label className="check">
            <input
              type="checkbox"
              checked={showMask}
              onChange={(e) => setShowMask(e.target.checked)}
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

      <div className="mask-view" ref={viewport}>
        <div
          ref={stage}
          className="mask-stage"
          tabIndex={0}
          role="application"
          aria-label={M.stageAria(photo.file)}
          aria-describedby="mask-help"
          aria-busy={load.state === 'loading'}
          style={{
            width: boxW,
            height: boxH,
            transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})`,
            cursor: cursorStyle,
          }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onPointerLeave={() => setHover(null)}
          onDoubleClick={() => tool === 'polygon' && closePolygon()}
          onBlur={() => setSpaceDown(false)}
        >
          {photo.original && <img src={photo.original.url} alt="" draggable={false} />}
          <canvas
            ref={canvas}
            width={width}
            height={height}
            className="mask-paint"
            style={{ opacity: showMask ? opacity / 100 : 0 }}
          />
          <svg
            className="mask-svg"
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {draft.length >= 1 && tool === 'polygon' && (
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
            {tool === 'rectangle' && draft.length >= 1 && (
              <rect
                x={Math.min(
                  (draft[0] as [number, number])[0],
                  (draft[1] ?? hover ?? (draft[0] as [number, number]))[0],
                )}
                y={Math.min(
                  (draft[0] as [number, number])[1],
                  (draft[1] ?? hover ?? (draft[0] as [number, number]))[1],
                )}
                width={Math.abs(
                  (draft[0] as [number, number])[0] -
                    (draft[1] ?? hover ?? (draft[0] as [number, number]))[0],
                )}
                height={Math.abs(
                  (draft[0] as [number, number])[1] -
                    (draft[1] ?? hover ?? (draft[0] as [number, number]))[1],
                )}
                fill="none"
                stroke={colour}
                strokeWidth={2}
                strokeDasharray="6 4"
                vectorEffect="non-scaling-stroke"
              />
            )}
            {hover && !kc && (tool === 'brush' || tool === 'erase') && !blocked && (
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
              <p>{M.maskFailed}</p>
              <Button size="sm" onClick={() => setReload((n) => n + 1)}>
                {M.maskRetry}
              </Button>
            </div>
          )}
        </div>
      </div>
      <p className="small muted mask-hint" id="mask-help" aria-live="polite">
        {kc ? M.position(Math.round(kc[0]), Math.round(kc[1])) : (hint ?? M.help[3])}
      </p>
    </div>
  );
});
