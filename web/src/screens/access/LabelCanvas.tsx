import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react';
import { decodeMask } from '../../components/maskImage';
import { OutsideOutline } from '../../components/OutsideOutline';
import type { PlainBox } from '../../domain/labelAgreement';
import {
  polygonPath,
  traceMask,
  unionRect,
  type MarkRect,
  type MaskOutline,
} from '../../domain/markOutline';

export interface Region {
  cls: string;
  points: [number, number][];
}

export type Marks = { boxes: PlainBox[]; regions: Region[] };

type Drag =
  | { kind: 'draw'; x0: number; y0: number }
  | { kind: 'move'; index: number; dx: number; dy: number }
  | { kind: 'resize'; index: number; ax: number; ay: number };

const MIN_SCREEN = 4;
const CLOSE_SCREEN = 10;

/** 사진 보기(ZoomStage)가 원본 크기 × 배율로 놓은 칸의 너비에서 배율을 읽는다 */
function useScale(width: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => el.clientWidth > 0 && setScale(el.clientWidth / width);
    read();
    const observer = new ResizeObserver(read);
    observer.observe(el);
    return () => observer.disconnect();
  }, [width]);
  return { ref, scale };
}

/**
 * 먼저 확인한 사람의 마스크를 윤곽 경로로 바꾼다. 읽지 못했으면 비교 그림이 빈 것과 구별해야 하므로 상태를 함께 준다.
 */
export function useMaskOutline(url: string | null | undefined, width: number, height: number) {
  const [attempt, setAttempt] = useState(0);
  const [read, setRead] = useState<{ url: string; outline: MaskOutline | null } | null>(null);
  useEffect(() => {
    let live = true;
    setRead(null);
    if (!url) return;
    decodeMask(url, width, height)
      .then((raster) => live && setRead({ url, outline: traceMask(raster) }))
      .catch(() => live && setRead({ url, outline: null }));
    return () => {
      live = false;
    };
  }, [url, width, height, attempt]);
  const current = url && read?.url === url ? read : null;
  return {
    outline: current?.outline ?? undefined,
    ready: !url || Boolean(current?.outline),
    failed: Boolean(current && !current.outline),
    retry: () => setAttempt((n) => n + 1),
  };
}

/** 비교 그림에서 먼저 표시와 내 표시의 윤곽이 겹치지 않게 두는 틈 (화면 픽셀) */
const FIRST_GAP = 3;
const MINE_GAP = 7;
/** 화면에서 이보다 작은 표시에는 긴 점선을 쓰지 않는다 (화면 픽셀) */
const SMALL = 24;

/**
 * 독립 표시를 그리는 판. 공통 사진 보기(ZoomStage)의 사진 위에 놓이며 좌표는 원본 픽셀이다 (viewBox = 원본 크기).
 * mode가 view이면 그리지 않고 비교만 한다: 먼저 표시는 점선(주황), 내 표시는 실선(파랑)이고, 윤곽은 표시한 자리를
 * 가리지 않게 바깥에 틈을 두고 그린다.
 */
export function LabelCanvas({
  width,
  height,
  mode,
  marks,
  active,
  classes,
  onChange,
  selected,
  onSelect,
  first,
  showFirst = true,
  showSecond = true,
  fill = false,
  gesture = 0,
  onCorners,
  onTooSmall,
}: {
  width: number;
  height: number;
  mode: 'box' | 'region' | 'view';
  marks: Marks;
  active?: string;
  classes: string[];
  onChange?: (m: Marks) => void;
  selected?: number | null;
  onSelect?: (i: number | null) => void;
  /** 먼저 확인한 사람의 표시. 있으면 비교 그림이다 */
  first?: { boxes: PlainBox[]; mask?: MaskOutline | undefined };
  showFirst?: boolean;
  showSecond?: boolean;
  /** 비교 그림에서 영역 안쪽을 옅게 채운다 (사람이 켤 때만) */
  fill?: boolean;
  /** 사진 보기가 이동·확대를 시작할 때마다 커진다. 그리던 박스를 버린다. */
  gesture?: number;
  /** 닫지 않은 영역의 점 수. 이름표에는 닫은 영역만 있으므로 제출하기 전에 알아야 한다 */
  onCorners?: (count: number) => void;
  /** 끌어 그린 박스가 너무 작아 만들지 않았는지. 새로 끌기 시작하면 false로 돌아간다 */
  onTooSmall?: (small: boolean) => void;
}) {
  const { ref, scale } = useScale(width);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [draft, setDraft] = useState<PlainBox | null>(null);
  const [path, setPath] = useState<[number, number][]>([]);
  const [hover, setHover] = useState<[number, number] | null>(null);
  const mask = first?.mask;
  const px = 1 / Math.max(scale, 1e-6);
  useEffect(() => {
    setDrag(null);
    setDraft(null);
  }, [gesture]);

  useEffect(() => onCorners?.(path.length), [path.length, onCorners]);

  const point = (e: { clientX: number; clientY: number }): [number, number] => {
    const el = svg.current;
    const m = el?.getScreenCTM();
    if (!el || !m) return [0, 0];
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    return [Math.max(0, Math.min(width, p.x)), Math.max(0, Math.min(height, p.y))];
  };
  const set = (next: Partial<Marks>) => onChange?.({ ...marks, ...next });

  const closeRegion = () => {
    // 점이 모자라 닫지 못하는 영역을 말없이 버리지 않는다. 버리는 것은 Esc다.
    if (path.length < 3 || !active) return;
    set({ regions: [...marks.regions, { cls: active, points: path }] });
    onSelect?.(marks.regions.length);
    setPath([]);
  };

  // 그리던 영역은 종류나 모드가 바뀌어도 이어 그린다. Esc·Enter는 판에 초점이 있을 때 받는다.
  const onKey = (e: KeyboardEvent) => {
    if (mode === 'view' || e.ctrlKey || e.metaKey || e.altKey || e.nativeEvent.isComposing) return;
    const digit = Number(e.key);
    if (Number.isInteger(digit) && digit >= 1 && digit <= classes.length) {
      const cls = classes[digit - 1]!;
      if (selected != null) {
        if (mode === 'box')
          set({ boxes: marks.boxes.map((b, i) => (i === selected ? { ...b, cls } : b)) });
        else set({ regions: marks.regions.map((r, i) => (i === selected ? { ...r, cls } : r)) });
      }
      return;
    }
    if (e.key === 'Escape') {
      setPath([]);
      setDraft(null);
      onSelect?.(null);
    } else if (e.key === 'Enter' && mode === 'region') {
      e.preventDefault();
      if (!e.repeat) closeRegion();
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      if (mode === 'region' && path.length) setPath(path.slice(0, -1));
      else if (selected != null) {
        if (mode === 'box') set({ boxes: marks.boxes.filter((_, i) => i !== selected) });
        else set({ regions: marks.regions.filter((_, i) => i !== selected) });
        onSelect?.(null);
      }
    }
  };

  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (mode === 'view' || e.button !== 0) return;
    onTooSmall?.(false);
    const [x, y] = point(e);
    const target = e.target as Element;
    const index = Number(target.getAttribute('data-index'));
    const role = target.getAttribute('data-role');
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    if (mode === 'box') {
      if (role === 'handle' && selected != null) {
        const b = marks.boxes[selected]!;
        const corner = Number(target.getAttribute('data-corner'));
        // 반대쪽 모서리를 고정점으로
        const ax = corner === 0 || corner === 3 ? b.x + b.w : b.x;
        const ay = corner === 0 || corner === 1 ? b.y + b.h : b.y;
        setDrag({ kind: 'resize', index: selected, ax, ay });
      } else if (role === 'box' && Number.isInteger(index)) {
        const b = marks.boxes[index]!;
        onSelect?.(index);
        setDrag({ kind: 'move', index, dx: x - b.x, dy: y - b.y });
      } else {
        onSelect?.(null);
        if (active) {
          setDrag({ kind: 'draw', x0: x, y0: y });
          setDraft({ cls: active, x, y, w: 0, h: 0 });
        }
      }
      return;
    }
    // 영역: 그리는 중이면 점을 더하고, 첫 점 가까이를 누르면 닫는다.
    if (path.length) {
      const [fx, fy] = path[0]!;
      if (path.length >= 3 && Math.hypot(fx - x, fy - y) * scale < CLOSE_SCREEN) closeRegion();
      else setPath([...path, [x, y]]);
    } else if (role === 'region' && Number.isInteger(index)) onSelect?.(index);
    else if (active) {
      onSelect?.(null);
      setPath([[x, y]]);
    }
  };

  const move = (e: PointerEvent<SVGSVGElement>) => {
    const [x, y] = point(e);
    if (mode === 'region') setHover([x, y]);
    if (!drag || mode === 'view') return;
    if (drag.kind === 'draw') {
      setDraft({
        cls: active ?? '',
        x: Math.min(drag.x0, x),
        y: Math.min(drag.y0, y),
        w: Math.abs(x - drag.x0),
        h: Math.abs(y - drag.y0),
      });
    } else if (drag.kind === 'move') {
      const b = marks.boxes[drag.index]!;
      const nx = Math.max(0, Math.min(width - b.w, x - drag.dx));
      const ny = Math.max(0, Math.min(height - b.h, y - drag.dy));
      set({ boxes: marks.boxes.map((m, i) => (i === drag.index ? { ...m, x: nx, y: ny } : m)) });
    } else {
      const r = {
        x: Math.min(drag.ax, x),
        y: Math.min(drag.ay, y),
        w: Math.max(1, Math.abs(x - drag.ax)),
        h: Math.max(1, Math.abs(y - drag.ay)),
      };
      set({ boxes: marks.boxes.map((m, i) => (i === drag.index ? { ...m, ...r } : m)) });
    }
  };

  const up = () => {
    if (mode === 'box' && drag?.kind === 'draw' && draft) {
      if (draft.w * scale >= MIN_SCREEN && draft.h * scale >= MIN_SCREEN) {
        set({ boxes: [...marks.boxes, draft] });
        onSelect?.(marks.boxes.length);
      } else if (draft.w > 0 || draft.h > 0) onTooSmall?.(true);
    }
    setDrag(null);
    setDraft(null);
  };

  const box = (b: PlainBox, key: string, cls: string, extra: object = {}) => (
    <rect
      key={key}
      x={b.x}
      y={b.y}
      width={b.w}
      height={b.h}
      className={cls}
      strokeWidth={2}
      {...extra}
    />
  );
  const poly = (r: Region, key: string, cls: string, extra: object = {}) => (
    <polygon
      key={key}
      points={r.points.map((p) => p.join(',')).join(' ')}
      className={cls}
      strokeWidth={2}
      {...extra}
    />
  );
  /** 비교 그림의 박스: 윤곽을 박스 바깥에 틈을 두고 그린다 */
  const around = (b: PlainBox, key: string, cls: string, gap: number, extra: object = {}) => {
    const out = (gap + 1) * px;
    // 화면에서 작은 박스에 긴 점선을 두르면 조각만 남아 윤곽으로 읽히지 않는다
    const small = gap === FIRST_GAP && Math.max(b.w, b.h) * scale < SMALL;
    return box(
      { ...b, x: b.x - out, y: b.y - out, w: b.w + out * 2, h: b.h + out * 2 },
      key,
      cls,
      small ? { ...extra, style: { strokeDasharray: '3 2' } } : extra,
    );
  };
  const ring = (path: string, key: string, who: 'first' | 'mine', bounds: MarkRect) => (
    <g key={key} className={'lq-mark ' + who} data-testid={'lq-ring-' + who}>
      {fill && <path d={path} fillRule="evenodd" className="lq-fill" />}
      <OutsideOutline
        path={path}
        bounds={bounds}
        scale={scale}
        color={who === 'first' ? 'var(--mark-amber)' : 'var(--mark-blue)'}
        gap={who === 'first' ? FIRST_GAP : MINE_GAP}
        dashed={who === 'first' && Math.max(bounds.width, bounds.height) * scale >= SMALL}
      />
    </g>
  );
  const polygonRing = (r: Region, key: string) => {
    const xs = r.points.map((p) => p[0]);
    const ys = r.points.map((p) => p[1]);
    const x = Math.min(...xs);
    const y = Math.min(...ys);
    return ring(polygonPath(r.points), key, 'mine', {
      x,
      y,
      width: Math.max(...xs) - x,
      height: Math.max(...ys) - y,
    });
  };
  const maskBounds = mask && unionRect(mask.areas);
  const comparing = first !== undefined;
  const sel = selected != null && mode === 'box' ? marks.boxes[selected] : undefined;
  const handle = 8 * px;

  return (
    <div ref={ref} className="lq-stage" tabIndex={mode === 'view' ? -1 : 0} onKeyDown={onKey}>
      <svg
        ref={svg}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className={mode === 'view' ? 'lq-svg view' : 'lq-svg draw'}
        data-testid="label-canvas"
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerLeave={() => setHover(null)}
      >
        {showFirst && mask && maskBounds && ring(mask.path, 'mask', 'first', maskBounds)}
        {showFirst && first?.boxes.map((b, i) => around(b, 'f' + i, 'lq-mark first', FIRST_GAP))}
        {comparing && showSecond && (
          <>
            {marks.boxes.map((b, i) => around(b, 's' + i, 'lq-mark mine', MINE_GAP))}
            {marks.regions.map((r, i) => polygonRing(r, 'sr' + i))}
          </>
        )}
        {!comparing &&
          marks.boxes.map((b, i) =>
            box(b, 's' + i, i === selected ? 'lq-mark mine on' : 'lq-mark mine', {
              'data-role': 'box',
              'data-index': i,
            }),
          )}
        {!comparing &&
          marks.regions.map((r, i) =>
            poly(r, 'sr' + i, i === selected ? 'lq-mark mine on' : 'lq-mark mine', {
              'data-role': 'region',
              'data-index': i,
            }),
          )}
        {draft && box(draft, 'draft', 'lq-mark mine draft')}
        {path.length > 0 && (
          <polyline
            points={[...path, ...(hover ? [hover] : [])].map((p) => p.join(',')).join(' ')}
            className="lq-mark mine draft"
            strokeWidth={2}
          />
        )}
        {path.map(([x, y], i) => (
          <circle key={'p' + i} cx={x} cy={y} r={(i === 0 ? 5 : 3) * px} className="lq-point" />
        ))}
        {/* 손잡이는 모서리 바깥에 둔다: 작은 박스의 안쪽을 덮지 않는다 */}
        {sel &&
          [
            [sel.x - handle, sel.y - handle],
            [sel.x + sel.w, sel.y - handle],
            [sel.x + sel.w, sel.y + sel.h],
            [sel.x - handle, sel.y + sel.h],
          ].map(([x, y], corner) => (
            <rect
              key={'h' + corner}
              x={x}
              y={y}
              width={handle}
              height={handle}
              className="lq-handle"
              data-role="handle"
              data-corner={corner}
            />
          ))}
      </svg>
    </div>
  );
}
