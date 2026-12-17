/**
 * 사진 뷰어의 확대·이동 계산 (화면과 무관한 순수 함수).
 *
 * 보기 상태 `View`는 `scale`(원본 픽셀 하나가 차지하는 화면 CSS 픽셀)과 사진 왼쪽 위 모서리의 화면 위치
 * `x`, `y`(보기 창 기준 CSS 픽셀)다. 사진은 늘 원본 픽셀 크기 × scale로 배치되므로, 화면 좌표에서
 * 원본 픽셀 좌표로의 변환은 어느 배율에서나 `(p − x) / scale` 하나다. 박스·마스크 좌표는 이 변환만 쓰므로
 * 배율이 바뀌어도 어긋나지 않는다.
 */

export interface View {
  scale: number;
  x: number;
  y: number;
}

export interface Size {
  width: number;
  height: number;
}

/** 확대 한계 (3200%) */
export const MAX_SCALE = 32;

/** 단추·키로 확대할 때 멈추는 배율 */
export const STEPS = [
  0.02, 0.03, 0.05, 0.0625, 0.08, 0.1, 0.125, 0.167, 0.2, 0.25, 0.333, 0.5, 0.667, 1, 1.5, 2, 3, 4,
  6, 8, 12, 16, 24, 32,
] as const;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** 보기 창 안에 사진 전체가 들어가는 배율 */
export function fitScale(image: Size, viewport: Size): number {
  if (image.width <= 0 || image.height <= 0 || viewport.width <= 0 || viewport.height <= 0)
    return 1;
  return Math.min(viewport.width / image.width, viewport.height / image.height);
}

/** 가장 작은 배율: 맞춤과 100% 중 작은 쪽 (맞춤보다 작게 줄이지 않는다) */
export function minScale(image: Size, viewport: Size): number {
  return Math.min(1, fitScale(image, viewport));
}

export function maxScale(image: Size, viewport: Size): number {
  return Math.max(MAX_SCALE, fitScale(image, viewport));
}

/** 사진이 보기 창보다 작으면 가운데에, 크면 빈틈이 생기지 않게 위치를 잡는다. */
export function clampView(view: View, image: Size, viewport: Size): View {
  const scale = clamp(view.scale, minScale(image, viewport), maxScale(image, viewport));
  const w = image.width * scale;
  const h = image.height * scale;
  const x = w <= viewport.width ? (viewport.width - w) / 2 : clamp(view.x, viewport.width - w, 0);
  const y =
    h <= viewport.height ? (viewport.height - h) / 2 : clamp(view.y, viewport.height - h, 0);
  return { scale, x, y };
}

/** 일부 영역을 여백과 함께 보여 준다. 모서리와 한 픽셀도 원본 범위를 벗어나지 않는다. */
export function frameView(
  image: Size,
  viewport: Size,
  frame: Size & { x: number; y: number },
): View {
  const scale = Math.min(
    maxScale(image, viewport),
    Math.max(fitScale(image, viewport), fitScale(frame, viewport) * 0.65),
  );
  return clampView(
    {
      scale,
      x: viewport.width / 2 - (frame.x + frame.width / 2) * scale,
      y: viewport.height / 2 - (frame.y + frame.height / 2) * scale,
    },
    image,
    viewport,
  );
}

/** 맞춤 보기 */
export function fitView(image: Size, viewport: Size): View {
  return clampView({ scale: fitScale(image, viewport), x: 0, y: 0 }, image, viewport);
}

/**
 * 화면의 한 점(보기 창 기준 px, py)을 고정한 채 배율을 바꾼다.
 * 그 점 아래의 원본 픽셀은 배율이 바뀐 뒤에도 같은 화면 위치에 있다 (가장자리에서 밀려나는 경우 제외).
 */
export function zoomTo(
  view: View,
  scale: number,
  at: { x: number; y: number },
  image: Size,
  viewport: Size,
): View {
  const next = clamp(scale, minScale(image, viewport), maxScale(image, viewport));
  const k = next / view.scale;
  return clampView(
    { scale: next, x: at.x - (at.x - view.x) * k, y: at.y - (at.y - view.y) * k },
    image,
    viewport,
  );
}

/** 한 단계 위·아래 배율 (맞춤 배율도 멈추는 자리로 넣는다) */
export function stepScale(current: number, direction: 1 | -1, fit: number): number {
  const stops = [...STEPS, fit].sort((a, b) => a - b);
  const eps = current * 1e-3;
  if (direction > 0) return stops.find((s) => s > current + eps) ?? current;
  return [...stops].reverse().find((s) => s < current - eps) ?? current;
}

/** 휠 한 번의 배율 비 (줄·쪽 단위 휠도 화소로 맞추고, 트랙패드 핀치(ctrl+휠)는 더 민감하게) */
export function wheelFactor(
  deltaY: number,
  deltaMode: number,
  pinch: boolean,
  pageHeight = 800,
): number {
  const px = deltaMode === 1 ? deltaY * 16 : deltaMode === 2 ? deltaY * pageHeight : deltaY;
  const rate = pinch ? 0.01 : 0.0015;
  return Math.exp(clamp(-px * rate, -0.7, 0.7));
}

/** 화면 위치(보기 창 기준) → 원본 픽셀 좌표 */
export function toImage(view: View, p: { x: number; y: number }): { x: number; y: number } {
  return { x: (p.x - view.x) / view.scale, y: (p.y - view.y) / view.scale };
}

/** 원본 픽셀 좌표 → 화면 위치(보기 창 기준) */
export function toScreen(view: View, p: { x: number; y: number }): { x: number; y: number } {
  return { x: view.x + p.x * view.scale, y: view.y + p.y * view.scale };
}

/** 원본 픽셀 좌표를 화면에 보일 정수 픽셀로 (사진 밖이면 null) */
export function pixelAt(
  view: View,
  p: { x: number; y: number },
  image: Size,
): { x: number; y: number } | null {
  const q = toImage(view, p);
  if (q.x < 0 || q.y < 0 || q.x >= image.width || q.y >= image.height) return null;
  return { x: Math.floor(q.x), y: Math.floor(q.y) };
}

/** 지금 보이는 원본 영역 (원본 픽셀, 사진 경계로 자른다) */
export function visibleRect(
  view: View,
  image: Size,
  viewport: Size,
): { x: number; y: number; w: number; h: number } {
  const a = toImage(view, { x: 0, y: 0 });
  const b = toImage(view, { x: viewport.width, y: viewport.height });
  const x0 = clamp(a.x, 0, image.width);
  const y0 = clamp(a.y, 0, image.height);
  const x1 = clamp(b.x, 0, image.width);
  const y1 = clamp(b.y, 0, image.height);
  return { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) };
}

/** 한 화면만큼 옮긴다 (키보드 이동). dx·dy는 화면 px */
export function panBy(view: View, dx: number, dy: number, image: Size, viewport: Size): View {
  return clampView({ ...view, x: view.x + dx, y: view.y + dy }, image, viewport);
}

/** 두 손가락 핀치: 시작 보기와 두 점의 처음·지금 위치로 새 보기를 만든다. */
export function pinchView(
  start: View,
  from: [{ x: number; y: number }, { x: number; y: number }],
  to: [{ x: number; y: number }, { x: number; y: number }],
  image: Size,
  viewport: Size,
): View {
  const d0 = Math.hypot(from[1].x - from[0].x, from[1].y - from[0].y) || 1;
  const d1 = Math.hypot(to[1].x - to[0].x, to[1].y - to[0].y) || 1;
  const c0 = { x: (from[0].x + from[1].x) / 2, y: (from[0].y + from[1].y) / 2 };
  const c1 = { x: (to[0].x + to[1].x) / 2, y: (to[0].y + to[1].y) / 2 };
  const scale = clamp(
    start.scale * (d1 / d0),
    minScale(image, viewport),
    maxScale(image, viewport),
  );
  // 처음 두 점의 가운데에 있던 원본 점이 지금 두 점의 가운데에 오게 한다.
  const anchor = toImage(start, c0);
  return clampView(
    { scale, x: c1.x - anchor.x * scale, y: c1.y - anchor.y * scale },
    image,
    viewport,
  );
}

/* ---------- 원본 해상도 조각 ---------- */

export interface TileGrid {
  /** 원본 픽셀 크기 */
  width: number;
  height: number;
  /** 조각 한 변 (그 단계의 픽셀) */
  tileSize: number;
  /** 가장 거친 단계 (단계 L은 원본을 2^L로 줄인 것) */
  maxLevel: number;
}

/**
 * 지금 배율에서 쓸 조각 단계. 조각의 픽셀이 화면 픽셀보다 거칠지 않은 가장 거친 단계다.
 * dpr은 장치 픽셀 비 (고해상도 화면에서 더 고운 단계를 쓴다).
 */
export function tileLevel(scale: number, dpr: number, maxLevel: number): number {
  const density = Math.max(1e-6, scale * Math.max(1, dpr));
  return clamp(Math.floor(Math.log2(1 / density)), 0, maxLevel);
}

/** 바탕 사진(긴 변 baseLongSide)만으로 부족한 배율인가 */
export function needsDetail(
  scale: number,
  dpr: number,
  image: Size,
  baseLongSide: number,
): boolean {
  const baseDensity = baseLongSide / Math.max(image.width, image.height);
  // 100%에서는 한 픽셀이라도 줄인 사진이면 원본을 받아야 한다.
  const density = scale * Math.max(1, dpr);
  return baseDensity < 1 && (density >= 1 || density > baseDensity * 1.05);
}

export interface Tile {
  level: number;
  col: number;
  row: number;
  /** 원본 픽셀로 본 이 조각의 자리 */
  x: number;
  y: number;
  w: number;
  h: number;
}

/** 보이는 영역을 덮는 조각들 (가운데에서 먼 것이 뒤로) */
export function visibleTiles(
  view: View,
  grid: TileGrid,
  viewport: Size,
  level: number,
  limit = 64,
): Tile[] {
  const span = grid.tileSize * 2 ** level;
  const r = visibleRect(view, grid, viewport);
  if (r.w <= 0 || r.h <= 0) return [];
  const c0 = Math.floor(r.x / span);
  const c1 = Math.ceil((r.x + r.w) / span) - 1;
  const r0 = Math.floor(r.y / span);
  const r1 = Math.ceil((r.y + r.h) / span) - 1;
  const cx = r.x + r.w / 2;
  const cy = r.y + r.h / 2;
  const out: Tile[] = [];
  for (let row = r0; row <= r1; row++)
    for (let col = c0; col <= c1; col++) {
      const x = col * span;
      const y = row * span;
      out.push({
        level,
        col,
        row,
        x,
        y,
        w: Math.min(span, grid.width - x),
        h: Math.min(span, grid.height - y),
      });
    }
  const dist = (t: Tile) => Math.hypot(t.x + t.w / 2 - cx, t.y + t.h / 2 - cy);
  return out.sort((a, b) => dist(a) - dist(b)).slice(0, limit);
}

/* ---------- 밝기·대비 (보기 전용) ---------- */

export interface Adjust {
  /** 백분율, 100이 그대로 */
  brightness: number;
  contrast: number;
}

export const NEUTRAL: Adjust = { brightness: 100, contrast: 100 };
export const ADJUST_RANGE = { min: 25, max: 300, step: 5 } as const;

export const isNeutral = (a: Adjust) => a.brightness === 100 && a.contrast === 100;

/** CSS filter 값. 그대로면 none (사진을 다시 그리지 않는다) */
export function filterOf(a: Adjust): string {
  if (isNeutral(a)) return 'none';
  return `brightness(${a.brightness / 100}) contrast(${a.contrast / 100})`;
}
