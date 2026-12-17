/**
 * 검사 영역 편집의 순수 계산. 좌표는 EXIF 방향을 적용한 사진 크기에 대한 0~1 비율 [x, y]이다 (서버와 같다).
 * 서버 규칙: backend/api/v2/region_geometry.py. 사각형은 두 모서리, 다각형은 3~64개 꼭짓점이다.
 */

export type Pt = [number, number];
export type ShapeKind = 'rect' | 'polygon';
export type Handling = 'review' | 'mask';

export interface Shape {
  kind: ShapeKind;
  points: Pt[];
}

export interface Exclusion extends Shape {
  handling: Handling;
  name: string;
  reason: string;
}

export interface RegionDraft {
  include: Shape[];
  outside: Handling;
  outsideReason: string;
  exclude: Exclusion[];
}

export const MAX_SHAPES = 16;
export const MAX_POINTS = 64;
/** 이보다 작은 사각형(사진 변의 0.5%)은 실수로 누른 것으로 본다 */
export const MIN_SIZE = 0.005;

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const round = (v: number) => Math.round(clamp(v) * 1e6) / 1e6;
export const pt = (x: number, y: number): Pt => [round(x), round(y)];

export function emptyDraft(): RegionDraft {
  return { include: [], outside: 'review', outsideReason: '', exclude: [] };
}

/** 끈 두 점으로 만든 사각형. 너무 작으면 null */
export function rectFromDrag(a: Pt, b: Pt): Shape | null {
  const x1 = Math.min(a[0], b[0]);
  const y1 = Math.min(a[1], b[1]);
  const x2 = Math.max(a[0], b[0]);
  const y2 = Math.max(a[1], b[1]);
  if (x2 - x1 < MIN_SIZE || y2 - y1 < MIN_SIZE) return null;
  return { kind: 'rect', points: [pt(x1, y1), pt(x2, y2)] };
}

/** 그리기·고치기에 쓰는 꼭짓점: 사각형은 네 모서리 (왼쪽 위부터 시계 방향) */
export function vertices(shape: Shape): Pt[] {
  if (shape.kind === 'polygon') return shape.points;
  const [[x1, y1], [x2, y2]] = shape.points as [Pt, Pt];
  return [
    [x1, y1],
    [x2, y1],
    [x2, y2],
    [x1, y2],
  ];
}

/** 꼭짓점 하나를 옮긴다. 사각형은 마주 보는 모서리를 고정한다. */
export function moveVertex<T extends Shape>(shape: T, index: number, to: Pt): T {
  if (shape.kind === 'polygon')
    return { ...shape, points: shape.points.map((p, i) => (i === index ? pt(...to) : p)) };
  const corners = vertices(shape);
  const fixed = corners[(index + 2) % 4] as Pt;
  const next = rectFromDrag(fixed, to);
  return next ? { ...shape, points: next.points } : shape;
}

/** 도형 전체를 옮긴다. 사진 밖으로 나가지 않게 이동량을 줄인다. */
export function moveShape<T extends Shape>(shape: T, dx: number, dy: number): T {
  const xs = shape.points.map((p) => p[0]);
  const ys = shape.points.map((p) => p[1]);
  const ddx = Math.min(Math.max(dx, -Math.min(...xs)), 1 - Math.max(...xs));
  const ddy = Math.min(Math.max(dy, -Math.min(...ys)), 1 - Math.max(...ys));
  return { ...shape, points: shape.points.map(([x, y]) => pt(x + ddx, y + ddy)) };
}

/** SVG polygon의 points (viewBox 0 0 1 1) */
export function svgPoints(shape: Shape): string {
  return vertices(shape)
    .map(([x, y]) => `${x},${y}`)
    .join(' ');
}

/** 검사 영역 밖을 칠하는 경로: 사진 전체에서 검사 영역을 뺀다 (fill-rule evenodd) */
export function outsidePath(include: Shape[]): string {
  const holes = include
    .map((s) => {
      const [first, ...rest] = vertices(s);
      return first ? `M${first[0]} ${first[1]}${rest.map(([x, y]) => `L${x} ${y}`).join('')}Z` : '';
    })
    .join('');
  return `M0 0H1V1H0Z${holes}`;
}

/** 가리는 곳의 수: 검사 영역 밖(가림)과 가리는 제외 영역 */
export function maskedCount(d: RegionDraft): number {
  return (
    (d.include.length && d.outside === 'mask' ? 1 : 0) +
    d.exclude.filter((e) => e.handling === 'mask').length
  );
}

export function isWhole(d: RegionDraft): boolean {
  return !d.include.length && !d.exclude.length;
}

/** 저장 전에 고칠 것. 빈 배열이면 저장할 수 있다. */
export function problems(d: RegionDraft): ('outsideReason' | `reason:${number}` | 'tooMany')[] {
  const out: ('outsideReason' | `reason:${number}` | 'tooMany')[] = [];
  if (d.include.length > MAX_SHAPES || d.exclude.length > MAX_SHAPES) out.push('tooMany');
  if (d.include.length && d.outside === 'mask' && !d.outsideReason.trim())
    out.push('outsideReason');
  d.exclude.forEach((e, i) => {
    if (e.handling === 'mask' && !e.reason.trim()) out.push(`reason:${i}`);
  });
  return out;
}

const shapeKey = (s: Shape) => `${s.kind}:${s.points.map((p) => p.join(',')).join(';')}`;

/** 저장할 내용이 같은지 (이름·사유 포함) */
export function sameDraft(a: RegionDraft, b: RegionDraft): boolean {
  const ex = (d: RegionDraft) =>
    d.exclude.map(
      (e) =>
        `${shapeKey(e)}|${e.handling}|${e.name.trim()}|${e.handling === 'mask' ? e.reason.trim() : ''}`,
    );
  const outsideReason = (d: RegionDraft) =>
    d.include.length && d.outside === 'mask' ? d.outsideReason.trim() : '';
  return (
    JSON.stringify(a.include.map(shapeKey)) === JSON.stringify(b.include.map(shapeKey)) &&
    (a.include.length ? a.outside : 'review') === (b.include.length ? b.outside : 'review') &&
    outsideReason(a) === outsideReason(b) &&
    JSON.stringify(ex(a)) === JSON.stringify(ex(b))
  );
}

/** 서버가 준 영역 → 편집 초안 */
export function draftOf(region: {
  include: { kind: ShapeKind; points: number[][] }[];
  outside: Handling;
  outsideReason?: string | null;
  exclude: {
    kind: ShapeKind;
    points: number[][];
    handling?: Handling;
    name?: string | null;
    reason?: string | null;
  }[];
}): RegionDraft {
  const pts = (points: number[][]) => points.map(([x, y]) => pt(x ?? 0, y ?? 0));
  return {
    include: region.include.map((s) => ({ kind: s.kind, points: pts(s.points) })),
    outside: region.outside,
    outsideReason: region.outsideReason ?? '',
    exclude: region.exclude.map((s) => ({
      kind: s.kind,
      points: pts(s.points),
      handling: s.handling ?? 'review',
      name: s.name ?? '',
      reason: s.reason ?? '',
    })),
  };
}

/** 편집 초안 → 저장 요청 본문 */
export function bodyOf(d: RegionDraft, expectedRevision: number, note: string) {
  return {
    expectedRevision,
    include: d.include.map((s) => ({ kind: s.kind, points: s.points })),
    outside: d.include.length ? d.outside : ('review' as Handling),
    outsideReason: d.include.length && d.outside === 'mask' ? d.outsideReason.trim() : null,
    exclude: d.exclude.map((e) => ({
      kind: e.kind,
      points: e.points,
      handling: e.handling,
      name: e.name.trim() || null,
      reason: e.handling === 'mask' ? e.reason.trim() : null,
    })),
    note: note.trim() || null,
  };
}

/**
 * 한 점이 어디에 드는지: 0 검사, 1 재검, 2 가림 (서버 raster와 같은 우선순위: 제외 영역의 재검이 가림보다 앞선다).
 * 화면의 범례·시험에 쓴다.
 */
export function codeAt(d: RegionDraft, p: Pt): 0 | 1 | 2 {
  const inside = (s: Shape) => {
    const v = vertices(s);
    let hit = false;
    for (let i = 0, j = v.length - 1; i < v.length; j = i++) {
      const [xi, yi] = v[i] as Pt;
      const [xj, yj] = v[j] as Pt;
      if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) hit = !hit;
    }
    return hit;
  };
  if (d.exclude.some((e) => e.handling === 'review' && inside(e))) return 1;
  if (d.exclude.some((e) => e.handling === 'mask' && inside(e))) return 2;
  if (!d.include.length || d.include.some(inside)) return 0;
  return d.outside === 'mask' ? 2 : 1;
}
