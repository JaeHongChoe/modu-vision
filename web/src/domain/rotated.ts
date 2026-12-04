import { clamp } from './boxes';

/**
 * 회전 박스의 순수 계산. 서버 계약(docs/rebuild/oriented-detection.md, backend/engine/oriented_geometry.py):
 * - 좌표는 원본 픽셀. x는 오른쪽, y는 아래쪽. 각도는 오른쪽 수평에서 시계 방향이고 범위는 [-90, 90).
 * - width는 긴 변이다 (width ≥ height). 180° 차이는 상자 자체에는 없다.
 * - direction: true면 각도 쪽 끝이 머리, false면 반대쪽 끝이 머리, null/없음은 모름.
 *   머리를 정할 수 있는 상자는 width > height × 1.05 뿐이다.
 * - 서버는 외접 사각형(x, y, w, h)이 회전 박스의 꼭짓점 범위와 1e-3 안에서 같고 사진 안에 있어야 받는다.
 */
export interface Rotated {
  cx: number;
  cy: number;
  width: number;
  height: number;
  angle: number;
  direction?: boolean | null;
}

export interface PixelSize {
  width: number;
  height: number;
}

export interface Pt {
  x: number;
  y: number;
}

/** 이보다 길쭉하지 않으면 머리와 꼬리를 구별할 수 없다 (서버 규칙) */
export const DIRECTION_RATIO = 1.05;
/** 가장 작은 변 (픽셀) */
export const MINIMUM_SIDE = 2;
export const SMALL_STEP = 1;
export const LARGE_STEP = 15;

const rad = (deg: number) => (deg * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;

/** 각도를 [-90, 90)로. 180° 돌린 만큼 머리 방향이 뒤집힌다. */
export function wrapAngle(angle: number): { angle: number; flipped: boolean } {
  const wrapped = ((((angle + 90) % 180) + 180) % 180) - 90;
  const turns = Math.round((angle - wrapped) / 180);
  return { angle: wrapped, flipped: turns % 2 !== 0 };
}

/** 머리를 정할 수 있는 모양인가 */
export function canHaveDirection(r: Pick<Rotated, 'width' | 'height'>): boolean {
  return r.width > r.height * DIRECTION_RATIO;
}

/** 서버 규칙에 맞게 고친다: 긴 변이 width, 각도 [-90, 90), 정사각형에 가까우면 방향을 지운다. */
export function normalize(r: Rotated): Rotated {
  let { width, height, angle } = r;
  let direction = r.direction ?? null;
  if (height > width) {
    [width, height] = [height, width];
    angle += 90;
    // 긴 변이 바뀌었으므로 이전 머리 방향은 의미가 없다 (머리는 긴 축 위의 두 끝 중 하나)
    direction = null;
  }
  const w = wrapAngle(angle);
  if (w.flipped && direction !== null) direction = !direction;
  const out: Rotated = { cx: r.cx, cy: r.cy, width, height, angle: round(w.angle) };
  if (direction !== null && width > height * DIRECTION_RATIO) out.direction = direction;
  return out;
}

const round = (v: number) => Math.round(v * 1000) / 1000;

/** 서버와 같은 꼭짓점 (direction=false면 같은 사각형이고 꼭짓점 순서만 반대) */
export function corners(r: Rotated): Pt[] {
  const t = rad(r.angle);
  let ux = Math.cos(t);
  let uy = Math.sin(t);
  let vx = -uy;
  let vy = ux;
  if (r.direction === false) {
    ux = -ux;
    uy = -uy;
    vx = -vx;
    vy = -vy;
  }
  const ax = (r.width * ux) / 2;
  const ay = (r.width * uy) / 2;
  const bx = (r.height * vx) / 2;
  const by = (r.height * vy) / 2;
  return [
    { x: ax - bx + r.cx, y: ay - by + r.cy },
    { x: ax + bx + r.cx, y: ay + by + r.cy },
    { x: -ax + bx + r.cx, y: -ay + by + r.cy },
    { x: -ax - bx + r.cx, y: -ay - by + r.cy },
  ];
}

/** 외접 사각형(픽셀) [x, y, w, h] */
export function envelope(r: Rotated): { x: number; y: number; w: number; h: number } {
  const pts = corners(r);
  const xs = pts.map((p) => p.x);
  const ys = pts.map((p) => p.y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

/** 축에 평행한 사각형(픽셀)에서 회전 박스를 만든다 (각도 0, 세로로 긴 상자는 -90°). */
export function fromRect(rect: { x: number; y: number; w: number; h: number }): Rotated {
  const cx = rect.x + rect.w / 2;
  const cy = rect.y + rect.h / 2;
  return rect.w >= rect.h
    ? { cx, cy, width: rect.w, height: rect.h, angle: 0 }
    : { cx, cy, width: rect.h, height: rect.w, angle: -90 };
}

/** 사진 안에 모든 꼭짓점이 들어오도록 중심을 옮긴다. 상자가 사진보다 크면 줄인다. */
export function keepInside(r: Rotated, size: PixelSize): Rotated {
  let box = r;
  for (let i = 0; i < 12; i++) {
    const e = envelope(box);
    if (e.w <= size.width + 1e-6 && e.h <= size.height + 1e-6) break;
    const k = Math.min(size.width / e.w, size.height / e.h) * 0.999;
    box = { ...box, width: box.width * k, height: box.height * k };
  }
  const e = envelope(box);
  const dx = e.x < 0 ? -e.x : e.x + e.w > size.width ? size.width - (e.x + e.w) : 0;
  const dy = e.y < 0 ? -e.y : e.y + e.h > size.height ? size.height - (e.y + e.h) : 0;
  return { ...box, cx: box.cx + dx, cy: box.cy + dy };
}

/** 각도를 delta도 돌린다 (중심 고정). 사진 밖으로 나가면 안쪽으로 옮긴다. */
export function rotateBy(r: Rotated, delta: number, size: PixelSize): Rotated {
  return setAngle(r, r.angle + delta, size);
}

export function setAngle(r: Rotated, angle: number, size: PixelSize): Rotated {
  const w = wrapAngle(angle);
  const direction = r.direction ?? null;
  const next: Rotated = {
    ...r,
    angle: w.angle,
    ...(direction === null ? {} : { direction: w.flipped ? !direction : direction }),
  };
  return normalize(keepInside(next, size));
}

/** 머리 방향을 한 번에 뒤집는다. 아직 정하지 않았으면 각도 쪽 끝을 머리로 정한다. 정할 수 없는 모양이면 그대로. */
export function flipDirection(r: Rotated): Rotated {
  if (!canHaveDirection(r)) return r;
  return { ...r, direction: r.direction === true ? false : true };
}

/** 머리 방향을 모름으로 되돌린다. */
export function clearDirection(r: Rotated): Rotated {
  const { direction: _unused, ...rest } = r;
  void _unused;
  return rest;
}

/** 머리 쪽 단위 벡터 (픽셀 좌표). 방향을 모르면 null */
export function headVector(r: Rotated): Pt | null {
  if (r.direction === null || r.direction === undefined) return null;
  const t = rad(r.angle);
  const s = r.direction ? 1 : -1;
  return { x: s * Math.cos(t), y: s * Math.sin(t) };
}

/** 회전 손잡이를 끌 때: 중심에서 포인터까지의 방향으로 각도를 정한다 (손잡이는 상자의 위쪽 변 가운데). */
export function angleFromPointer(center: Pt, pointer: Pt): number {
  const a = deg(Math.atan2(pointer.y - center.y, pointer.x - center.x)) + 90;
  return ((((a + 180) % 360) + 360) % 360) - 180;
}

/** 가까운 step의 배수로 맞춘다 */
export function snap(angle: number, step: number): number {
  return Math.round(angle / step) * step;
}

/** 화살표: 옮기기, Shift+화살표: 크기(좌우=긴 변, 상하=짧은 변). 박스 둘레 비율 step퍼센트(사진 크기 기준) */
export function nudgeRotated(
  r: Rotated,
  key: string,
  shift: boolean,
  size: PixelSize,
  stepPercent = 2,
): Rotated | null {
  const dx = key === 'ArrowLeft' ? -1 : key === 'ArrowRight' ? 1 : 0;
  const dy = key === 'ArrowUp' ? -1 : key === 'ArrowDown' ? 1 : 0;
  if (!dx && !dy) return null;
  const sx = (size.width * stepPercent) / 100;
  const sy = (size.height * stepPercent) / 100;
  if (shift) {
    const next = {
      ...r,
      width: Math.max(MINIMUM_SIDE, r.width + dx * sx),
      height: Math.max(MINIMUM_SIDE, r.height + dy * sy),
    };
    return normalize(keepInside(next, size));
  }
  return keepInside({ ...r, cx: r.cx + dx * sx, cy: r.cy + dy * sy }, size);
}

/** 상자 안쪽 좌표계(긴 변 방향 u, 짧은 변 방향 v)의 점 */
export function toLocal(r: Rotated, p: Pt): Pt {
  const t = rad(r.angle);
  const dx = p.x - r.cx;
  const dy = p.y - r.cy;
  return { x: dx * Math.cos(t) + dy * Math.sin(t), y: -dx * Math.sin(t) + dy * Math.cos(t) };
}

export function fromLocal(r: Rotated, p: Pt): Pt {
  const t = rad(r.angle);
  return {
    x: r.cx + p.x * Math.cos(t) - p.y * Math.sin(t),
    y: r.cy + p.x * Math.sin(t) + p.y * Math.cos(t),
  };
}

export type RotatedCorner = 'nw' | 'ne' | 'sw' | 'se';

/**
 * 모서리를 끌어 크기를 바꾼다. 반대편 모서리는 고정이다.
 * 모서리 이름은 상자의 안쪽 좌표계 기준(nw = 긴 변의 끝쪽·짧은 변의 위쪽의 반대)이다: 각도 0일 때 화면의 같은 모서리다.
 */
export function resizeRotated(
  r: Rotated,
  corner: RotatedCorner,
  pointer: Pt,
  size: PixelSize,
): Rotated {
  const sx = corner === 'nw' || corner === 'sw' ? -1 : 1;
  const sy = corner === 'nw' || corner === 'ne' ? -1 : 1;
  const fixed = { x: (-sx * r.width) / 2, y: (-sy * r.height) / 2 };
  const local = toLocal(r, pointer);
  const moved = {
    x:
      sx > 0
        ? Math.max(local.x, fixed.x + MINIMUM_SIDE)
        : Math.min(local.x, fixed.x - MINIMUM_SIDE),
    y:
      sy > 0
        ? Math.max(local.y, fixed.y + MINIMUM_SIDE)
        : Math.min(local.y, fixed.y - MINIMUM_SIDE),
  };
  const centre = fromLocal(r, { x: (fixed.x + moved.x) / 2, y: (fixed.y + moved.y) / 2 });
  return keepInside(
    {
      ...r,
      cx: centre.x,
      cy: centre.y,
      width: Math.abs(moved.x - fixed.x),
      height: Math.abs(moved.y - fixed.y),
    },
    size,
  );
}

/** 퍼센트 외접 사각형 (사진 크기 기준) */
export function envelopePercent(
  r: Rotated,
  size: PixelSize,
): { x: number; y: number; w: number; h: number } {
  const e = envelope(r);
  return {
    x: (e.x / size.width) * 100,
    y: (e.y / size.height) * 100,
    w: (e.w / size.width) * 100,
    h: (e.h / size.height) * 100,
  };
}

/** 사진 크기에 대한 퍼센트 꼭짓점 (SVG 겹쳐 그리기용) */
export function cornersPercent(r: Rotated, size: PixelSize): Pt[] {
  return corners(r).map((p) => ({
    x: clamp((p.x / size.width) * 100, -50, 150),
    y: clamp((p.y / size.height) * 100, -50, 150),
  }));
}

/** 각도 오차를 읽기 쉽게: 소수 첫째 자리까지 */
export function degrees(v: number | null | undefined): string {
  return v === null || v === undefined ? '–' : `${(Math.round(v * 10) / 10).toFixed(1)}°`;
}

/**
 * 서버에 보낼 외접 사각형(픽셀). 서버는 회전 박스의 꼭짓점 범위와 1e-3 안에서 같고 사진 안(x+w ≤ 너비)이어야 받는다.
 * 부동소수점 오차로 사진 경계를 넘지 않도록 경계에서 자른다 (오차는 1e-6 수준이라 허용 범위 안이다).
 */
export function serverEnvelope(
  r: Rotated,
  size: PixelSize,
): { x: number; y: number; w: number; h: number } {
  const e = envelope(r);
  const x = Math.max(0, e.x);
  const y = Math.max(0, e.y);
  return {
    x,
    y,
    w: Math.min(e.w, size.width - x),
    h: Math.min(e.h, size.height - y),
  };
}

/** 모서리 손잡이의 위치(픽셀) */
export function cornerPoint(r: Rotated, corner: RotatedCorner): Pt {
  const sx = corner === 'nw' || corner === 'sw' ? -1 : 1;
  const sy = corner === 'nw' || corner === 'ne' ? -1 : 1;
  return fromLocal(r, { x: (sx * r.width) / 2, y: (sy * r.height) / 2 });
}
