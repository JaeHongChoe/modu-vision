/**
 * 사진 위 표시의 윤곽. 표시한 자리를 가리지 않도록 윤곽은 표시 바깥에 틈을 두고 그린다.
 * 좌표는 모두 원본 픽셀이다.
 */
export interface MarkRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface MaskOutline {
  /** 칠한 픽셀의 가장자리를 따라가는 SVG 경로 (evenodd로 채우면 칠한 자리와 같다) */
  path: string;
  /** 서로 떨어진 영역마다 하나의 외접 사각형 (모서리만 닿은 픽셀은 한 영역이다) */
  areas: MarkRect[];
}

// 오른쪽·아래·왼쪽·위. 칠한 픽셀이 진행 방향의 오른쪽에 오도록 돈다.
const DX = [1, 0, -1, 0];
const DY = [0, 1, 0, -1];

/** 칠한 픽셀(0이 아닌 값, value를 주면 그 값)의 가장자리를 닫힌 고리로 잇는다. */
export function traceMask(
  raster: { width: number; height: number; data: ArrayLike<number> },
  value?: number,
): MaskOutline {
  const { width: w, height: h, data } = raster;
  const on = (x: number, y: number) => {
    if (x < 0 || y < 0 || x >= w || y >= h) return false;
    const v = data[y * w + x];
    return value === undefined ? v !== 0 : v === value;
  };
  /** 꼭짓점 (x, y)에서 d 방향으로 나가는 모서리의 오른쪽만 칠해져 있다 */
  const edge = (x: number, y: number, d: number) =>
    d === 0
      ? on(x, y) && !on(x, y - 1)
      : d === 1
        ? on(x - 1, y) && !on(x, y)
        : d === 2
          ? on(x - 1, y - 1) && !on(x - 1, y)
          : on(x, y - 1) && !on(x - 1, y - 1);
  const parts: string[] = [];
  const areas: MarkRect[] = [];
  // 고리마다 오른쪽으로 가는 모서리(칠한 픽셀의 윗변)가 하나 이상 있으므로 윗변에서만 시작한다.
  const seen = new Uint8Array(w * h);
  for (let sy = 0; sy < h; sy++)
    for (let sx = 0; sx < w; sx++) {
      if (seen[sy * w + sx] || !edge(sx, sy, 0)) continue;
      let x = sx;
      let y = sy;
      let d = 0;
      let twice = 0;
      let [left, top, right, bottom] = [x, y, x, y];
      let d0 = `M${x} ${y}`;
      do {
        if (d === 0) seen[y * w + x] = 1;
        const nx = x + DX[d]!;
        const ny = y + DY[d]!;
        twice += x * ny - nx * y;
        x = nx;
        y = ny;
        left = Math.min(left, x);
        top = Math.min(top, y);
        right = Math.max(right, x);
        bottom = Math.max(bottom, y);
        // 모서리만 닿은 두 픽셀은 왼쪽으로 돌아 한 고리로 잇는다.
        const next = [(d + 3) % 4, d, (d + 1) % 4].find((turn) => edge(x, y, turn)) ?? d;
        if (next !== d) d0 += `L${x} ${y}`;
        d = next;
      } while (x !== sx || y !== sy || d !== 0);
      parts.push(d0 + 'Z');
      // 안쪽 구멍의 고리는 반대로 돈다.
      if (twice > 0) areas.push({ x: left, y: top, width: right - left, height: bottom - top });
    }
  return { path: parts.join(''), areas };
}

export const polygonPath = (points: readonly (readonly [number, number])[]) =>
  points.length ? 'M' + points.map((p) => p.join(' ')).join('L') + 'Z' : '';

export function unionRect(rects: readonly MarkRect[]): MarkRect | null {
  if (!rects.length) return null;
  const x = Math.min(...rects.map((r) => r.x));
  const y = Math.min(...rects.map((r) => r.y));
  return {
    x,
    y,
    width: Math.max(...rects.map((r) => r.x + r.width)) - x,
    height: Math.max(...rects.map((r) => r.y + r.height)) - y,
  };
}

/** 이 안에 다 들어오면 100% 이상으로 한 번에 볼 수 있다 (가장 작은 지원 화면의 사진 칸보다 작게) */
const TOGETHER = { width: 640, height: 320 };

/** 작은 표시는 둘레도 함께 보여야 반사나 무늬와 구별할 수 있다 (원본 픽셀) */
const AROUND = { width: 64, height: 40 };

function withSurroundings({ x, y, width, height }: MarkRect): MarkRect {
  const w = Math.max(width, AROUND.width);
  const h = Math.max(height, AROUND.height);
  return { x: x - (w - width) / 2, y: y - (h - height) / 2, width: w, height: h };
}

/** 표시를 보여 줄 자리. 멀리 떨어진 표시를 한 화면에 담으면 작은 불량이 보이지 않으므로 하나씩 보여 준다. */
export function markFrames(rects: readonly MarkRect[]): MarkRect[] {
  const all = unionRect(rects);
  if (!all) return [];
  const apart = rects.length > 1 && (all.width > TOGETHER.width || all.height > TOGETHER.height);
  return (apart ? rects : [all]).map(withSurroundings);
}
