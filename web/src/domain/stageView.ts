/**
 * 사진 보기(ZoomStage)가 화면에 내주는 값: 이 사진을 어느 배율로, 얼마나 보았는가.
 *
 * 화면(DOM)과 시계를 모르는 계산만 둔다. 시간은 부르는 쪽이 잰 만큼 `addLook`에 넘긴다.
 *
 * 사진은 긴 변을 최대 200칸으로 나눈 정사각 칸으로 센다(한 변은 원본 픽셀 정수, 가장 작으면 1픽셀).
 * 한 칸은 칸 전체가 보이는 자리 안에 있고 가려지지 않은 시간이 그 배율 이상에서 모두 0.4초가 되면 본 것으로 센다.
 */
import { clampView, fitScale, toImage, type Adjust, type Size, type View, isNeutral } from './zoom';

/** 합격에 필요한 최소 표시 시간과 같은 값 (confirmGate.ts의 MIN_DWELL_MS) */
export const SEEN_MS = 400;
/** 긴 변의 칸 수 */
const CELLS = 200;
/** 배율을 묶는 폭: 두 배를 64로 나눈다. 1.1% 안쪽의 차이는 같은 배율로 센다. */
const STEPS_PER_OCTAVE = 64;
/** 화면 픽셀 반올림으로 가장자리 칸을 잃지 않게 두는 여유 */
const EDGE = 0.5;

/** 화면 위의 상자 (보기 창 왼쪽 위 기준 브라우저 픽셀) 또는 원본 픽셀의 상자 */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * 본 것으로 치는 배율. 브라우저를 100%보다 작게 보면 브라우저 픽셀 하나가 화면 장치의 픽셀 하나보다 작으므로 그만큼
 * 낮춘다(50%에서 1은 0.5다). 100%보다 크게 보거나 고해상도 화면이어도 더 쳐주지는 않는다.
 */
export const countedScale = (scale: number, devicePixelRatio: number) =>
  scale * Math.min(1, devicePixelRatio);

/* ---------- 본 자리 ---------- */

export interface SeenGrid {
  image: Size;
  /** 칸 한 변 (원본 픽셀) */
  cell: number;
  cols: number;
  rows: number;
  /** 배율 단계마다 칸별로 보인 시간(ms) */
  time: Map<number, Float32Array>;
}

export const cellSize = (image: Size) =>
  Math.max(1, Math.ceil(Math.max(image.width, image.height) / CELLS));

export function seenGrid(image: Size): SeenGrid {
  const cell = cellSize(image);
  return {
    image: { width: image.width, height: image.height },
    cell,
    cols: Math.max(1, Math.ceil(image.width / cell)),
    rows: Math.max(1, Math.ceil(image.height / cell)),
    time: new Map(),
  };
}

const stepOf = (scale: number) => Math.floor(Math.log2(scale) * STEPS_PER_OCTAVE + 1e-6);

/** 두 상자에 함께 드는 부분 (없으면 넓이가 0이다) */
export function common(a: Box, b: Box): Box {
  const x = Math.max(a.x, b.x);
  const y = Math.max(a.y, b.y);
  return {
    x,
    y,
    w: Math.max(0, Math.min(a.x + a.w, b.x + b.w) - x),
    h: Math.max(0, Math.min(a.y + a.h, b.y + b.h) - y),
  };
}

/**
 * 이 보기로 ms 동안 보였다. shown은 창에 실제로 드러난 부분, covers는 사진을 가린 상자들.
 * counted는 본 것으로 치는 배율(countedScale)이다. 자리는 언제나 view의 배율로 셈한다.
 */
export function addLook(
  grid: SeenGrid,
  view: View,
  viewport: Size,
  ms: number,
  shown: Box = { x: 0, y: 0, w: viewport.width, h: viewport.height },
  covers: readonly Box[] = [],
  counted = view.scale,
): void {
  if (!(ms > 0) || !(view.scale > 0)) return;
  const all = wholeCells(grid, view, viewport, shown);
  if (!all) return;
  const hidden = covers.filter(covering).map((b) => cellsUnder(grid, view, b));
  const step = stepOf(counted);
  let time = grid.time.get(step);
  if (!time) grid.time.set(step, (time = new Float32Array(grid.cols * grid.rows)));
  for (let r = all.r0; r <= all.r1; r++)
    for (let c = all.c0; c <= all.c1; c++)
      if (!hidden.some((h) => inCells(h, c, r))) time[r * grid.cols + c]! += ms;
}

/** addLook에 넘긴 것. 뒤늦게 찾은 것이 있으면 이것으로 되돌린다. */
export interface GivenLook {
  view: View;
  viewport: Size;
  ms: number;
  shown: Box;
  covers: readonly Box[];
  counted: number;
}

/**
 * 뒤늦게 찾은 것(boxes)에 가려진 자리가 이 봄으로 얻은 시간을 되돌린다. 처음부터 그것까지 빼고 센 것과 같아진다.
 * 돌려주는 것은 그렇게 고친 봄이라, 같은 자리를 다시 찾아도 두 번 빼지 않는다.
 */
export function takeBack(grid: SeenGrid, look: GivenLook, boxes: readonly Box[]): GivenLook {
  const { view, viewport, ms, shown, covers, counted } = look;
  const time = grid.time.get(stepOf(counted));
  const all = wholeCells(grid, view, viewport, shown);
  const late = boxes.filter(covering);
  if (!time || !all || late.length === 0) return look;
  const hidden = covers.filter(covering).map((b) => cellsUnder(grid, view, b));
  for (const b of late) {
    const under = cellsUnder(grid, view, b);
    for (let r = Math.max(all.r0, under.r0); r <= Math.min(all.r1, under.r1); r++)
      for (let c = Math.max(all.c0, under.c0); c <= Math.min(all.c1, under.c1); c++) {
        if (hidden.some((h) => inCells(h, c, r))) continue;
        const i = r * grid.cols + c;
        time[i] = Math.max(0, time[i]! - ms);
      }
    hidden.push(under);
  }
  return { ...look, covers: [...covers, ...late] };
}

/** 칸의 범위 (양 끝을 포함한다) */
interface Cells {
  c0: number;
  c1: number;
  r0: number;
  r1: number;
}
const inCells = (h: Cells, c: number, r: number) =>
  c >= h.c0 && c <= h.c1 && r >= h.r0 && r <= h.r1;
const covering = (b: Box) => b.w > 1 && b.h > 1;

/** 상자가 조금이라도 가린 칸 */
function cellsUnder(grid: SeenGrid, view: View, b: Box): Cells {
  const px = grid.cell * view.scale;
  return {
    c0: Math.floor((b.x + EDGE - view.x) / px),
    c1: Math.ceil((b.x + b.w - EDGE - view.x) / px) - 1,
    r0: Math.floor((b.y + EDGE - view.y) / px),
    r1: Math.ceil((b.y + b.h - EDGE - view.y) / px) - 1,
  };
}

/** 칸 전체가 드러난 부분 안에 있는 칸 (끝 칸은 사진 끝에서 잘린 크기로 본다) */
function wholeCells(grid: SeenGrid, view: View, viewport: Size, shown: Box): Cells | null {
  const px = grid.cell * view.scale;
  const left = Math.max(0, shown.x);
  const top = Math.max(0, shown.y);
  const right = Math.min(viewport.width, shown.x + shown.w);
  const bottom = Math.min(viewport.height, shown.y + shown.h);
  const range = (from: number, lo: number, hi: number, count: number, length: number) => {
    const first = Math.max(0, Math.ceil((lo - EDGE - from) / px));
    const last =
      from + length * view.scale <= hi + EDGE
        ? count - 1
        : Math.min(count - 2, Math.floor((hi + EDGE - from) / px) - 1);
    return [first, last] as const;
  };
  const [c0, c1] = range(view.x, left, right, grid.cols, grid.image.width);
  const [r0, r1] = range(view.y, top, bottom, grid.rows, grid.image.height);
  return c1 < c0 || r1 < r0 ? null : { c0, c1, r0, r1 };
}

/** 이 배율 이상에서 본 칸 (1이면 보았다) */
export function seenCells(grid: SeenGrid, scale: number): Uint8Array {
  const total = new Float32Array(grid.cols * grid.rows);
  if (scale > 0) {
    const from = stepOf(scale);
    for (const [step, time] of grid.time)
      if (step >= from) for (let i = 0; i < total.length; i++) total[i]! += time[i]!;
  }
  return Uint8Array.from(total, (ms) => (ms >= SEEN_MS ? 1 : 0));
}

/** 이 배율 이상으로 본 부분이 사진 넓이에서 차지하는 비율 (0~1). 한 칸도 빠지지 않았을 때만 1이다. */
export function shareSeen(grid: SeenGrid, scale: number): number {
  const seen = seenCells(grid, scale);
  let area = 0;
  let missing = false;
  for (let r = 0; r < grid.rows; r++) {
    const h = Math.min(grid.cell, grid.image.height - r * grid.cell);
    for (let c = 0; c < grid.cols; c++) {
      if (seen[r * grid.cols + c])
        area += h * Math.min(grid.cell, grid.image.width - c * grid.cell);
      else missing = true;
    }
  }
  return missing ? area / (grid.image.width * grid.image.height) : 1;
}

/* ---------- 사진 위에 뜬 것을 찾는 점 ---------- */

/** 안쪽 점과 가장자리 점의 수. 한 점을 묻는 데 0.01밀리초쯤 들므로 한 번에 1밀리초를 넘지 않게 정했다. */
const PROBES_INSIDE = 48;
const PROBES_EDGE = 16;
/** 점을 이보다 촘촘히 놓지 않는다 */
const PROBE_MIN = 32;
/** 가장자리 점은 끝에서 이만큼 안쪽이다: 둘레의 반올림을 가린 것으로 읽지 않는다 */
const PROBE_INSET = 2;
/** 셀 때마다 점을 칸의 4분의 1씩 옮긴다. 네 번이면 가로와 세로가 모두 네 배로 촘촘해지고, 다음 네 번은 그 사이를 메운다. */
const SHIFT_X = [0, 2, 1, 3, 2, 0, 3, 1];
const SHIFT_Y = [0, 2, 3, 1, 0, 2, 3, 1];
/** 점이 모든 자리를 한 바퀴 도는 횟수. 찾은 것은 길면 이만큼 전부터 있었을 수 있다. */
export const PROBE_TURNS = SHIFT_X.length;

const spots = (length: number, n: number) =>
  Math.max(1, Math.min(Math.round(n), Math.ceil(length / PROBE_MIN)));
/** 안쪽 점의 가로 줄과 세로 줄의 수 */
function lattice(shown: Box): { cols: number; rows: number } {
  const cols = spots(shown.w, Math.sqrt((PROBES_INSIDE * shown.w) / shown.h));
  return { cols, rows: spots(shown.h, PROBES_INSIDE / cols) };
}

/** 한 번에 묻는 안쪽 점들 사이의 거리 */
export function probeGap(shown: Box): { w: number; h: number } {
  const { cols, rows } = lattice(shown);
  return { w: shown.w / cols, h: shown.h / rows };
}

/**
 * 셀 때마다 부른다. 점이 한 바퀴 도는 동안에 센 것만 남긴다.
 * 점을 묻지 못한 때(asked가 false: 다른 창이 위에 열렸거나 화면 밖이다)에는 점도 옮기지 않았으므로 그대로 둔다.
 * 그때 빈 것을 넣으면, 아직 찾지 못한 것이 앞서 얻은 시간을 되돌릴 수 없게 된다.
 */
export function remember(
  looks: (GivenLook | null)[],
  asked: boolean,
  given: GivenLook | null,
): (GivenLook | null)[] {
  return asked ? [...looks, given].slice(-PROBE_TURNS) : looks;
}

/** 드러난 부분에서 이번에 물어볼 점들. 화면의 틀처럼 옆에서 들어온 얇은 것은 가장자리 점이 바로 찾는다. */
export function probePoints(shown: Box, turn: number): { x: number; y: number }[] {
  if (shown.w <= PROBE_INSET * 2 || shown.h <= PROBE_INSET * 2) return [];
  const k = turn % PROBE_TURNS;
  const [fx, fy] = [SHIFT_X[k]! / 4 + 1 / 8, SHIFT_Y[k]! / 4 + 1 / 8];
  const spread = (from: number, length: number, n: number, f: number) =>
    Array.from({ length: n }, (_, i) => from + ((i + f) * length) / n);
  const { cols, rows } = lattice(shown);
  const across = (PROBES_EDGE / 2) * (shown.w / (shown.w + shown.h));
  const top = spread(shown.x, shown.w, spots(shown.w, across), fx);
  const side = spread(shown.y, shown.h, spots(shown.h, PROBES_EDGE / 2 - across), fy);
  const xs = spread(shown.x, shown.w, cols, fx);
  return [
    ...top.flatMap((x) => [
      { x, y: shown.y + PROBE_INSET },
      { x, y: shown.y + shown.h - PROBE_INSET },
    ]),
    ...side.flatMap((y) => [
      { x: shown.x + PROBE_INSET, y },
      { x: shown.x + shown.w - PROBE_INSET, y },
    ]),
    ...spread(shown.y, shown.h, rows, fy).flatMap((y) => xs.map((x) => ({ x, y }))),
  ];
}

/** 높이와 위쪽이 같고 서로 닿는 상자들을 하나로 잇는다. 덮는 곳은 그대로이고 상자의 수만 준다. */
export function rowsOf(boxes: readonly Box[]): Box[] {
  const out: Box[] = [];
  for (const b of [...boxes].sort((p, q) => p.y - q.y || p.h - q.h || p.x - q.x)) {
    const last = out[out.length - 1];
    if (last && last.y === b.y && last.h === b.h && b.x <= last.x + last.w)
      last.w = Math.max(last.w, b.x + b.w - last.x);
    else out.push({ ...b });
  }
  return out;
}

/* ---------- 전체 사진 그림의 자리 ---------- */

export type Corner = 'bottom-right' | 'bottom-left' | 'top-right' | 'top-left';
const CORNERS: readonly Corner[] = ['bottom-right', 'bottom-left', 'top-right', 'top-left'];
const NAV_GAP = 8;
/** 단추처럼 누르는 그림이므로 어느 비율의 사진에서도 이보다 작아지지 않는다 */
const NAV_MIN = 24;

/** 전체 사진 그림의 크기. 작은 창에서는 창의 3분의 1을 넘지 않는다. */
export function overviewSize(image: Size, viewport: Size): Size {
  const width = Math.min(168, viewport.width / 3 - NAV_GAP * 2);
  const height = Math.min(126, viewport.height / 3 - NAV_GAP * 2);
  const k = Math.max(0, Math.min(width / image.width, height / image.height));
  return {
    width: Math.max(NAV_MIN, image.width * k),
    height: Math.max(NAV_MIN, image.height * k),
  };
}

export function overviewBox(corner: Corner, nav: Size, viewport: Size): Box {
  return {
    x: corner.endsWith('right') ? viewport.width - NAV_GAP - nav.width : NAV_GAP,
    y: corner.startsWith('bottom') ? viewport.height - NAV_GAP - nav.height : NAV_GAP,
    w: nav.width,
    h: nav.height,
  };
}

/**
 * 전체 사진 그림을 둘 모서리. 그림 아래의 사진은 옮겨서 볼 수 있어야 한다: 사진의 끝이 그림 자리까지 들어오면
 * 더 옮겨도 그림 밖으로 나오지 않으므로 다른 모서리로 비킨다. 비킬 필요가 없으면 있던 자리에 둔다.
 * avoid는 다른 안내가 놓이는 모서리로, 나머지가 모두 막혔을 때만 쓴다.
 */
export function overviewCorner(
  view: View,
  image: Size,
  viewport: Size,
  nav: Size,
  current: Corner,
  avoid: readonly Corner[] = [],
): Corner {
  const right = view.x + image.width * view.scale;
  const bottom = view.y + image.height * view.scale;
  /** 1 이상: 그림에 가린 자리를 옮겨서 볼 수 있거나, 그림이 사진 밖에 있다 */
  const room = (corner: Corner) => {
    const b = overviewBox(corner, nav, viewport);
    if (b.x >= right || b.x + b.w <= view.x || b.y >= bottom || b.y + b.h <= view.y)
      return Infinity;
    const x = corner.endsWith('right') ? right - viewport.width : -view.x;
    const y = corner.startsWith('bottom') ? bottom - viewport.height : -view.y;
    return Math.max(x / (nav.width + NAV_GAP), y / (nav.height + NAV_GAP));
  };
  if (!avoid.includes(current) && room(current) >= 1) return current;
  const best = (list: readonly Corner[]) =>
    list.reduce<Corner | null>((a, b) => (a === null || room(b) > room(a) ? b : a), null);
  const free = best(CORNERS.filter((c) => !avoid.includes(c)));
  if (free && room(free) >= 1) return free;
  // 모두 막혔으면 가장 나은 모서리로 간다. 형편이 같으면 있던 자리에 둔다 (가운데를 확대할 때 까닭 없이 뛰지 않게).
  // 차이가 아무리 작아도 비켜야 한다: 맞춤에 가까운 배율에서는 사진을 몇 픽셀밖에 옮기지 못한다.
  const other = best(CORNERS);
  return other && room(other) > room(current) + 1e-6 ? other : current;
}

/* ---------- 배율과 자리를 옮기는 함수 ---------- */

/** 마지막으로 쓴 배율과 자리. 자리는 사진에 대한 비율이라 크기가 다른 사진에도 쓴다. */
export interface Place {
  scale: number;
  /** 보기 창 가운데에 있던 자리 (사진 너비·높이에 대한 비율) */
  cx: number;
  cy: number;
}

export function placeOf(view: View, image: Size, viewport: Size): Place {
  const c = toImage(view, { x: viewport.width / 2, y: viewport.height / 2 });
  return { scale: view.scale, cx: c.x / image.width, cy: c.y / image.height };
}

export function viewAtPlace(place: Place, image: Size, viewport: Size): View {
  return clampView(
    {
      scale: place.scale,
      x: viewport.width / 2 - place.cx * image.width * place.scale,
      y: viewport.height / 2 - place.cy * image.height * place.scale,
    },
    image,
    viewport,
  );
}

/** 정한 배율로, 정한 자리(원본 픽셀)를 가운데에. 자리가 없으면 사진 가운데. 배율은 자리에 맞춰 줄이지 않는다. */
export function viewAtScale(scale: number, area: Box | null, image: Size, viewport: Size): View {
  return viewAtPlace(
    {
      scale: Math.max(scale, fitScale(image, viewport)),
      cx: area ? (area.x + area.w / 2) / image.width : 0.5,
      cy: area ? (area.y + area.h / 2) / image.height : 0.5,
    },
    image,
    viewport,
  );
}

/** 맞춤보다 크게 보고 있는가 (사진의 일부가 창 밖에 있다) */
export const isEnlarged = (view: View, image: Size, viewport: Size) =>
  image.width * view.scale > viewport.width + 1 || image.height * view.scale > viewport.height + 1;

export interface TourStop {
  view: View;
  corner: Corner;
}

/**
 * 지금 배율로 사진 전체를 읽는 순서(왼쪽 위에서 오른쪽 아래)로 나눈 자리들.
 * 한 자리에서 전체 사진 그림에 가린 부분은 이웃한 자리에서 가려지지 않고 보인다: 가로로 그림 너비만큼 겹치고,
 * 줄의 마지막 자리에서는 그림을 왼쪽 위에 둔다.
 */
export function tourStops(image: Size, viewport: Size, scale: number): TourStop[] {
  const w = image.width * scale;
  const h = image.height * scale;
  if (!isEnlarged({ scale, x: 0, y: 0 }, image, viewport)) return [];
  const nav = overviewSize(image, viewport);
  const cell = cellSize(image) * scale + 1;
  const count = (length: number, box: number, overlap: number) =>
    length <= box + 1 ? 1 : 1 + Math.ceil((length - box) / Math.max(box / 3, box - overlap) - 1e-6);
  const cols = count(w, viewport.width, nav.width + NAV_GAP + cell);
  // 한 칸짜리 줄에서는 그림이 사진 밖에 놓이지 않는 한 위아래로 그림 높이만큼 겹친다
  const outside = (viewport.width - w) / 2 >= nav.width + NAV_GAP;
  const rows = count(
    h,
    viewport.height,
    cols > 1 || outside ? Math.max(cell, viewport.height * 0.05) : nav.height + NAV_GAP + cell,
  );
  const at = (i: number, n: number, length: number, box: number) =>
    n > 1 ? (-i * (length - box)) / (n - 1) : 0;
  const stops: TourStop[] = [];
  for (let r = 0; r < rows; r++)
    for (let c = 0; c < cols; c++)
      stops.push({
        view: clampView(
          { scale, x: at(c, cols, w, viewport.width), y: at(r, rows, h, viewport.height) },
          image,
          viewport,
        ),
        corner: (cols > 1 ? c === cols - 1 : r === rows - 1) ? 'top-left' : 'bottom-right',
      });
  return stops;
}

/* ---------- 화면에 내주는 값 ---------- */

/**
 * 원본을 보지 못한 이유. null이면 막힌 것이 없다(확대하지 않아 원본을 청하지 않은 것은 여기에 들지 않는다).
 * - loading: 현재 배율에서 보이는 부분의 원본을 아직 다 받지 못했다
 * - not-loaded: 확대했지만 원본 해상도(조각 또는 원본 사진)를 받지 못한 적이 있다. 다른 사진을 열거나, 받지 못한
 *   바로 그 부분이 모두 올 때까지 남는다
 * - size-unknown: 원본 크기를 받지 못했다. 배율은 미리 보기의 것이다
 * - preview-only: 이 화면에는 미리 보기만 제공된다
 */
export type OriginalNotSeen = null | 'loading' | 'not-loaded' | 'size-unknown' | 'preview-only';

export interface StageValues {
  /**
   * 맞춤 배율: 원본 픽셀 하나가 차지하는 브라우저 픽셀. 브라우저를 100%보다 작게 보면 그 비만큼 낮춘 값이다
   * (countedScale). 100%보다 크게 보는 때와 고해상도 화면에서는 장치 픽셀이 더 많지만 더 쳐주지 않는다.
   * 원본 크기를 모르면 null이다. 아래 배율과 물은 배율도 같은 뜻이다.
   */
  fittedScaleBrowserPixels: number | null;
  scaleBrowserPixels: number | null;
  /** 이 사진을 연 뒤 쓴 가장 큰 배율 */
  largestScaleBrowserPixels: number | null;
  /** 맞춤의 몇 배로 보는가. 원본 크기를 몰라도 안다. */
  timesFitted: number | null;
  /** 지금 맞춤보다 크게 보고 있다 */
  enlarged: boolean;
  /** 지금 확대한 채이고, 이 크기로 화면에 나온 적이 없는 부분이 있다 */
  partNeverSeenAtThisScale: boolean;
  /** 지금 배율 이상으로 본 부분의 비율 (0~1) */
  shareSeenAtThisScale: number;
  /** 물은 배율(필요한 배율) 이상으로 본 부분의 비율. 묻지 않았거나 원본 크기를 모르면 null */
  shareSeenAtAskedScale: { scale: number; share: number } | null;
  adjusted: boolean;
  adjust: Adjust;
  originalNotSeen: OriginalNotSeen;
  /** 브라우저 창의 크기 (브라우저 픽셀) */
  window: Size;
  /** 이 순간의 장치 픽셀 비 (브라우저 확대와 화면 표시 배율이 함께 든다) */
  devicePixelRatio: number;
}

export function stageValues(now: {
  view: View | null;
  image: Size | null;
  viewport: Size;
  /** 배율이 원본의 것인가 (원본 크기를 안다) */
  originalSizeKnown: boolean;
  /** 이미 countedScale로 낮춘 값 */
  largestScale: number;
  grid: SeenGrid | null;
  askedScale: number | null;
  adjust: Adjust;
  originalNotSeen: OriginalNotSeen;
  window: Size;
  devicePixelRatio: number;
}): StageValues {
  const { view, image, viewport, grid } = now;
  const ready = view !== null && image !== null && viewport.width > 0 && viewport.height > 0;
  const fitted = ready ? fitScale(image, viewport) : null;
  const known = ready && now.originalSizeKnown;
  const enlarged = ready && isEnlarged(view, image, viewport);
  const counted = (scale: number) => countedScale(scale, now.devicePixelRatio);
  const share = ready && grid ? shareSeen(grid, counted(view.scale)) : 0;
  return {
    fittedScaleBrowserPixels: known && fitted !== null ? counted(fitted) : null,
    scaleBrowserPixels: known ? counted(view.scale) : null,
    largestScaleBrowserPixels: known ? Math.max(now.largestScale, counted(view.scale)) : null,
    timesFitted: ready && fitted ? view.scale / fitted : null,
    enlarged,
    partNeverSeenAtThisScale: enlarged && share < 1,
    shareSeenAtThisScale: share,
    shareSeenAtAskedScale:
      known && now.askedScale !== null && now.askedScale > 0
        ? { scale: now.askedScale, share: grid ? shareSeen(grid, now.askedScale) : 0 }
        : null,
    adjusted: !isNeutral(now.adjust),
    adjust: { ...now.adjust },
    originalNotSeen: now.originalNotSeen,
    window: { ...now.window },
    devicePixelRatio: now.devicePixelRatio,
  };
}
