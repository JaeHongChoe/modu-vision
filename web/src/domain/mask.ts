/**
 * 마스크 편집의 순수 계산. 서버(backend/api/v2/segmentation.py)가 마스크를 그리는 방식을 브라우저에서 같게 흉내 내
 * 저장하기 전에 결과를 미리 보여 준다. 저장한 뒤에는 서버의 마스크 PNG를 다시 받아 그린다.
 *
 * 픽셀 값: 0은 배경, n은 palette[n-1]. 좌표는 원본 픽셀이고 왼쪽 위가 (0,0)이다.
 */
import type { MaskStroke } from '../api/segmentation';

export interface Raster {
  width: number;
  height: number;
  data: Uint8Array;
}

export const emptyRaster = (width: number, height: number): Raster => ({
  width,
  height,
  data: new Uint8Array(width * height),
});

export const cloneRaster = (r: Raster): Raster => ({ ...r, data: r.data.slice() });

/** 서버와 같은 순서: 이미 있는 종류 뒤에 이번 획의 새 종류를 붙인다. */
export function paletteAfter(
  existing: readonly string[],
  strokes: readonly MaskStroke[],
): string[] {
  const out = [...existing];
  for (const s of strokes) if (s.cls !== null && !out.includes(s.cls)) out.push(s.cls);
  return out;
}

/** 서버가 받는 한도: 종류 254개, 획 10000개, 한 획의 점 100000개 */
export const MAX_CLASSES = 254;
export const MAX_STROKES = 10000;
export const MAX_POINTS = 100000;

const clampInt = (v: number, max: number) => Math.max(0, Math.min(max, Math.trunc(v)));

function setPixel(r: Raster, x: number, y: number, value: number) {
  if (x >= 0 && y >= 0 && x < r.width && y < r.height) r.data[y * r.width + x] = value;
}

function fillRect(r: Raster, x0: number, y0: number, x1: number, y1: number, value: number) {
  for (let y = Math.max(0, Math.min(y0, y1)); y <= Math.min(r.height - 1, Math.max(y0, y1)); y++)
    r.data.fill(
      value,
      y * r.width + Math.max(0, Math.min(x0, x1)),
      y * r.width + Math.min(r.width - 1, Math.max(x0, x1)) + 1,
    );
}

/** 지름 d의 원을 (cx, cy) 중심에 찍는다. d가 1이면 한 픽셀이다. */
function stamp(r: Raster, cx: number, cy: number, d: number, value: number) {
  if (d <= 1) return setPixel(r, cx, cy, value);
  const radius = d / 2;
  const reach = Math.ceil(radius);
  for (let dy = -reach; dy <= reach; dy++) {
    for (let dx = -reach; dx <= reach; dx++) {
      if ((dx + (d % 2 ? 0 : 0.5)) ** 2 + (dy + (d % 2 ? 0 : 0.5)) ** 2 <= radius * radius + 0.25)
        setPixel(r, cx + dx, cy + dy, value);
    }
  }
}

function brushLine(r: Raster, a: [number, number], b: [number, number], d: number, value: number) {
  // 저장할 때도 같은 위치에 원을 찍는다 (mask_strokes.py).
  const dist = Math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2);
  const step = Math.max(1, d / 4);
  const n = Math.max(1, Math.ceil(dist / step));
  for (let i = 0; i <= n; i++)
    stamp(
      r,
      Math.round(a[0] + ((b[0] - a[0]) * i) / n),
      Math.round(a[1] + ((b[1] - a[1]) * i) / n),
      d,
      value,
    );
}

/** 짝수 홀수 규칙의 다각형 채우기 + 변 */
function fillPolygon(r: Raster, pts: readonly [number, number][], value: number) {
  let top = Infinity;
  let bottom = -Infinity;
  for (const [, y] of pts) {
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
  }
  for (let y = Math.max(0, top); y <= Math.min(r.height - 1, bottom); y++) {
    const xs: number[] = [];
    const yc = y + 0.5;
    for (let i = 0; i < pts.length; i++) {
      const [x1, y1] = pts[i] as [number, number];
      const [x2, y2] = pts[(i + 1) % pts.length] as [number, number];
      if (y1 === y2) continue;
      if ((y1 <= yc && yc < y2) || (y2 <= yc && yc < y1))
        xs.push(x1 + ((yc - y1) * (x2 - x1)) / (y2 - y1));
    }
    xs.sort((p, q) => p - q);
    for (let i = 0; i + 1 < xs.length; i += 2)
      fillRect(r, Math.round(xs[i] as number), y, Math.round(xs[i + 1] as number), y, value);
  }
  for (let i = 0; i < pts.length; i++)
    brushLine(
      r,
      pts[i] as [number, number],
      pts[(i + 1) % pts.length] as [number, number],
      1,
      value,
    );
}

/** 획 하나를 래스터에 덮어 그린다. palette는 이미 이 획의 종류를 포함해야 한다. */
export function applyStroke(r: Raster, palette: readonly string[], s: MaskStroke): void {
  const value = s.cls === null ? 0 : palette.indexOf(s.cls) + 1;
  if (s.cls !== null && value === 0) throw new Error(`palette에 없는 종류: ${s.cls}`);
  const pts = s.points.map(
    ([x, y]) => [clampInt(x, r.width - 1), clampInt(y, r.height - 1)] as [number, number],
  );
  if (s.kind === 'polygon' && pts.length >= 3) fillPolygon(r, pts, value);
  else if (s.kind === 'rectangle' && pts.length === 2) {
    const [a, b] = pts as [[number, number], [number, number]];
    fillRect(r, a[0], a[1], b[0], b[1], value);
  } else if (s.kind === 'brush' && pts.length >= 1) {
    const d = s.diameter ?? 1;
    if (pts.length === 1)
      stamp(r, (pts[0] as [number, number])[0], (pts[0] as [number, number])[1], d, value);
    for (let i = 1; i < pts.length; i++)
      brushLine(r, pts[i - 1] as [number, number], pts[i] as [number, number], d, value);
  }
}

/** 서버에 보낼 수 있는 획인가 (점 수·좌표 범위) */
export function strokeProblem(s: MaskStroke, width: number, height: number): string | null {
  if (s.points.length === 0 || s.points.length > MAX_POINTS) return 'points';
  if (s.kind === 'polygon' && s.points.length < 3) return 'polygon';
  if (s.kind === 'rectangle' && s.points.length !== 2) return 'rectangle';
  if (s.points.some(([x, y]) => !(x >= 0 && x <= width && y >= 0 && y <= height))) return 'range';
  return null;
}

/** base 위에 획을 차례로 덮어 그린 결과 (base는 바꾸지 않는다) */
export function replay(
  base: Raster,
  basePalette: readonly string[],
  strokes: readonly MaskStroke[],
): { raster: Raster; palette: string[] } {
  const palette = paletteAfter(basePalette, strokes);
  const raster = cloneRaster(base);
  for (const s of strokes) applyStroke(raster, palette, s);
  return { raster, palette };
}

/** 칠한 픽셀 수 (종류 이름 → 픽셀) */
export function pixelsPerClass(r: Raster, palette: readonly string[]): Record<string, number> {
  const counts = new Array<number>(256).fill(0);
  for (const v of r.data) counts[v] = (counts[v] ?? 0) + 1;
  const out: Record<string, number> = Object.create(null);
  palette.forEach((name, i) => {
    const n = counts[i + 1] ?? 0;
    if (n > 0) out[name] = n;
  });
  return out;
}

/**
 * 칠한 영역의 수: 같은 종류의 픽셀이 (대각선 포함) 이어진 덩어리를 하나로 센다. 0은 배경이다.
 * 줄마다 이어진 구간을 모으고 윗줄의 닿는 구간과 합친다.
 */
export function countAreas({ width, height, data }: Raster): number {
  const parent: number[] = [];
  const find = (i: number): number => {
    let root = i;
    while (parent[root] !== root) root = parent[root]!;
    while (parent[i] !== root) [parent[i], i] = [root, parent[i]!];
    return root;
  };
  let count = 0;
  let above: { from: number; to: number; value: number; id: number }[] = [];
  for (let y = 0; y < height; y++) {
    const row: typeof above = [];
    let at = 0; // 윗줄에서 아직 지나지 않은 첫 구간
    for (let x = 0; x < width; x++) {
      const value = data[y * width + x]!;
      if (!value) continue;
      const from = x;
      while (x + 1 < width && data[y * width + x + 1] === value) x++;
      const id = parent.push(parent.length) - 1;
      count++;
      while (at < above.length && above[at]!.to < from - 1) at++;
      for (let k = at; k < above.length && above[k]!.from <= x + 1; k++) {
        const other = above[k]!;
        if (other.value !== value) continue;
        const a = find(other.id);
        const b = find(id);
        if (a === b) continue;
        parent[b] = a;
        count--;
      }
      row.push({ from, to: x, value, id });
    }
    above = row;
  }
  return count;
}

/** 종류 색 (밝은·어두운 화면 모두에서 사진 위에서 구분되는 고정 색) */
export const CLASS_COLORS = [
  '#e5484d',
  '#3b82f6',
  '#f5a524',
  '#30a46c',
  '#8e4ec6',
  '#12a594',
  '#e93d82',
  '#a8875a',
] as const;

export const classColor = (classes: readonly string[], name: string): string =>
  CLASS_COLORS[Math.max(0, classes.indexOf(name)) % CLASS_COLORS.length] as string;

const hex = (c: string): [number, number, number] => [
  parseInt(c.slice(1, 3), 16),
  parseInt(c.slice(3, 5), 16),
  parseInt(c.slice(5, 7), 16),
];

/** 정답은 단색으로 채우고 경계는 진하게 보인다. 이웃한 다른 종류와 한 픽셀 결함도 구분한다. */
export const TRUTH_COLOR = '#00dcff';

export function comparisonTruth(r: Raster): Uint8ClampedArray {
  const [red, green, blue] = hex(TRUTH_COLOR);
  const { width, data } = r;
  const rgba = new Uint8ClampedArray(data.length * 4);
  for (let i = 0; i < data.length; i++) {
    const n = data[i];
    if (!n) continue;
    const x = i % width;
    const border =
      x === 0 ||
      x === width - 1 ||
      data[i - 1] !== n ||
      data[i + 1] !== n ||
      data[i - width] !== n ||
      data[i + width] !== n;
    rgba[i * 4] = red;
    rgba[i * 4 + 1] = green;
    rgba[i * 4 + 2] = blue;
    rgba[i * 4 + 3] = border ? 255 : 184;
  }
  return rgba;
}

/** 래스터를 RGBA 바이트로 (배경은 투명). visible에 없는 종류는 그리지 않는다. */
export function rasterToRgba(
  r: Raster,
  palette: readonly string[],
  classes: readonly string[],
  alpha: number,
  visible?: ReadonlySet<string>,
): Uint8ClampedArray {
  const lut = new Array<[number, number, number, number]>(256).fill([0, 0, 0, 0]);
  palette.forEach((name, i) => {
    if (visible && !visible.has(name)) return;
    const [red, green, blue] = hex(classColor(classes, name));
    lut[i + 1] = [red, green, blue, Math.round(alpha * 255)];
  });
  const out = new Uint8ClampedArray(r.width * r.height * 4);
  for (let i = 0; i < r.data.length; i++) {
    const c = lut[r.data[i] as number] as [number, number, number, number];
    out.set(c, i * 4);
  }
  return out;
}

/** 색인 번호가 달라도 같은 자리에 같은 종류가 칠해져 있으면 같은 영역이다. */
export function sameAreas(a: Raster, before: string[], b: Raster, after: string[]) {
  if (a.width !== b.width || a.height !== b.height) return false;
  const map = [
    0,
    ...before.map((name) => {
      const i = after.indexOf(name);
      return i < 0 ? -1 : i + 1;
    }),
  ];
  for (let i = 0; i < a.data.length; i++) if (map[a.data[i]!] !== b.data[i]) return false;
  return true;
}

export type MaskDrawing = { raster: Raster; classes: string[] };

export function sameMask(
  sent: MaskDrawing,
  edit: { reviewed: boolean; strokes: MaskStroke[] },
  saved: MaskDrawing & { reviewed: boolean },
) {
  // An eraser clearing the final area also clears the confirmation on the server.
  const reviewed = edit.reviewed && (!edit.strokes.length || sent.raster.data.some(Boolean));
  return (
    reviewed === saved.reviewed && sameAreas(sent.raster, sent.classes, saved.raster, saved.classes)
  );
}
