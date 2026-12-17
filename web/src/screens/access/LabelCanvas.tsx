import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react';
import { decodeMask } from '../../components/maskImage';
import type { PlainBox } from '../../domain/labelAgreement';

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

/** 화면 너비와 남은 높이에 맞춘 1배 크기 (원본 비율 유지) */
function useFit(width: number, height: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const avail = el.clientWidth;
      setFit(Math.max(1, Math.min(avail, (el.clientHeight * width) / height)));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [width, height]);
  return { ref, fit };
}

/** 먼저 확인한 사람의 마스크를 겹쳐 볼 반투명 그림으로 바꾼다 */
function useMaskOverlay(url: string | undefined, width: number, height: number) {
  const [src, setSrc] = useState<string>();
  useEffect(() => {
    let live = true;
    if (!url) return;
    decodeMask(url, width, height)
      .then((raster) => {
        const canvas = document.createElement('canvas');
        canvas.width = raster.width;
        canvas.height = raster.height;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        const img = ctx.createImageData(raster.width, raster.height);
        for (let i = 0; i < raster.data.length; i++)
          if (raster.data[i]) {
            // 사진 위 표시 색 (--mark-amber)
            img.data[i * 4] = 245;
            img.data[i * 4 + 1] = 165;
            img.data[i * 4 + 2] = 36;
            img.data[i * 4 + 3] = 110;
          }
        ctx.putImageData(img, 0, 0);
        if (live) setSrc(canvas.toDataURL());
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [url, width, height]);
  return url ? src : undefined;
}

/**
 * 독립 표시를 그리는 사진 판. 좌표는 원본 픽셀이다 (viewBox = 원본 크기).
 * mode가 view이면 그리지 않고 겹쳐 보기만 한다: 먼저 표시는 점선(주황), 내 표시는 실선(파랑).
 */
export function LabelCanvas({
  src,
  resetKey,
  onImageLoad,
  onImageError,
  alt,
  width,
  height,
  mode,
  marks,
  active,
  classes,
  onChange,
  selected,
  onSelect,
  zoom,
  first,
  showFirst = true,
  showSecond = true,
}: {
  src: string;
  resetKey: string;
  onImageLoad: () => void;
  onImageError: () => void;
  alt: string;
  width: number;
  height: number;
  mode: 'box' | 'region' | 'view';
  marks: Marks;
  active?: string;
  classes: string[];
  onChange?: (m: Marks) => void;
  selected?: number | null;
  onSelect?: (i: number | null) => void;
  zoom: number | 'original';
  first?: { boxes: PlainBox[]; regions: Region[]; maskUrl?: string | null };
  showFirst?: boolean;
  showSecond?: boolean;
}) {
  const { ref, fit } = useFit(width, height);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [draft, setDraft] = useState<PlainBox | null>(null);
  const [path, setPath] = useState<[number, number][]>([]);
  const [hover, setHover] = useState<[number, number] | null>(null);
  const mask = useMaskOverlay(first?.maskUrl ?? undefined, width, height);
  const scaledWidth = zoom === 'original' ? width : fit * zoom;
  const scale = scaledWidth && width ? scaledWidth / width : 1;
  const stroke = 2 / Math.max(scale, 1e-6);

  const point = (e: { clientX: number; clientY: number }): [number, number] => {
    const el = svg.current;
    const m = el?.getScreenCTM();
    if (!el || !m) return [0, 0];
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    return [Math.max(0, Math.min(width, p.x)), Math.max(0, Math.min(height, p.y))];
  };
  const set = (next: Partial<Marks>) => onChange?.({ ...marks, ...next });

  const closeRegion = () => {
    if (path.length >= 3 && active) {
      set({ regions: [...marks.regions, { cls: active, points: path }] });
      onSelect?.(marks.regions.length);
    }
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
      closeRegion();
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
      }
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
      strokeWidth={stroke}
      {...extra}
    />
  );
  const poly = (r: Region, key: string, cls: string, extra: object = {}) => (
    <polygon
      key={key}
      points={r.points.map((p) => p.join(',')).join(' ')}
      className={cls}
      strokeWidth={stroke}
      {...extra}
    />
  );
  const sel = selected != null && mode === 'box' ? marks.boxes[selected] : undefined;
  const handle = 8 / Math.max(scale, 1e-6);

  return (
    <div ref={ref} className="lq-stage-wrap">
      <div className="lq-stage" tabIndex={mode === 'view' ? -1 : 0} onKeyDown={onKey}>
        <div
          className="lq-canvas"
          style={{ width: scaledWidth || undefined, aspectRatio: `${width} / ${height}` }}
        >
          <img
            key={resetKey}
            src={src}
            alt={alt}
            draggable={false}
            onLoad={onImageLoad}
            onError={onImageError}
          />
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
            {mask && showFirst && <image href={mask} x={0} y={0} width={width} height={height} />}
            {showFirst && first?.boxes.map((b, i) => box(b, 'f' + i, 'lq-mark first'))}
            {showFirst && first?.regions.map((r, i) => poly(r, 'fr' + i, 'lq-mark first'))}
            {showSecond &&
              marks.boxes.map((b, i) =>
                box(
                  b,
                  's' + i,
                  i === selected && mode === 'box' ? 'lq-mark mine on' : 'lq-mark mine',
                  {
                    'data-role': 'box',
                    'data-index': i,
                  },
                ),
              )}
            {showSecond &&
              marks.regions.map((r, i) =>
                poly(
                  r,
                  'sr' + i,
                  i === selected && mode === 'region' ? 'lq-mark mine on' : 'lq-mark mine',
                  { 'data-role': 'region', 'data-index': i },
                ),
              )}
            {draft && box(draft, 'draft', 'lq-mark mine draft')}
            {path.length > 0 && (
              <polyline
                points={[...path, ...(hover ? [hover] : [])].map((p) => p.join(',')).join(' ')}
                className="lq-mark mine draft"
                strokeWidth={stroke}
              />
            )}
            {path.map(([x, y], i) => (
              <circle
                key={'p' + i}
                cx={x}
                cy={y}
                r={(i === 0 ? 5 : 3) / Math.max(scale, 1e-6)}
                className="lq-point"
              />
            ))}
            {sel &&
              [
                [sel.x, sel.y],
                [sel.x + sel.w, sel.y],
                [sel.x + sel.w, sel.y + sel.h],
                [sel.x, sel.y + sel.h],
              ].map(([x, y], corner) => (
                <rect
                  key={'h' + corner}
                  x={x! - handle / 2}
                  y={y! - handle / 2}
                  width={handle}
                  height={handle}
                  className="lq-handle"
                  data-role="handle"
                  data-corner={corner}
                />
              ))}
          </svg>
        </div>
      </div>
    </div>
  );
}
