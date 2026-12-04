import type { Box } from '../api/types';

export const clamp = (v: number, lo: number, hi: number): number => Math.max(lo, Math.min(hi, v));

export interface Point {
  x: number;
  y: number;
}

export type Rect = Pick<Box, 'x' | 'y' | 'w' | 'h'>;

/** 끌어서 그린 두 점으로 박스를 만든다. 너무 작으면(2% 이하) 박스가 아니라 클릭으로 본다. */
export function rectFromDrag(a: Point, b: Point, minimum = 2): Rect | null {
  const r = {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    w: Math.abs(a.x - b.x),
    h: Math.abs(a.y - b.y),
  };
  return r.w > minimum && r.h > minimum ? r : null;
}

const STEP = 2;
const DIRECTIONS: Record<string, [number, number]> = {
  ArrowLeft: [-STEP, 0],
  ArrowRight: [STEP, 0],
  ArrowUp: [0, -STEP],
  ArrowDown: [0, STEP],
};

/** 키보드: 화살표는 옮기기, Shift+화살표는 크기 바꾸기. 화살표가 아니면 null. */
export function nudgeBox(box: Box, key: string, shift: boolean): Box | null {
  const d = DIRECTIONS[key];
  if (!d) return null;
  if (shift)
    return {
      ...box,
      w: clamp(box.w + d[0], Math.min(box.w, 3), 100 - box.x),
      h: clamp(box.h + d[1], Math.min(box.h, 3), 100 - box.y),
    };
  return { ...box, x: clamp(box.x + d[0], 0, 100 - box.w), y: clamp(box.y + d[1], 0, 100 - box.h) };
}

export const KEYBOARD_BOX: Rect = { x: 40, y: 40, w: 20, h: 20 };

export type Corner = 'nw' | 'ne' | 'sw' | 'se';

const MINIMUM_SIDE = 0.1;

/** 모서리를 (dx, dy)퍼센트만큼 끌어 크기를 바꾼다. 반대편 모서리는 고정이고 사진 밖으로 나가지 않는다. */
export function resizeFromCorner(box: Rect, corner: Corner, dx: number, dy: number): Rect {
  let left = box.x;
  let top = box.y;
  let right = box.x + box.w;
  let bottom = box.y + box.h;
  if (corner === 'nw' || corner === 'sw') left = clamp(left + dx, 0, right - MINIMUM_SIDE);
  else right = clamp(right + dx, left + MINIMUM_SIDE, 100);
  if (corner === 'nw' || corner === 'ne') top = clamp(top + dy, 0, bottom - MINIMUM_SIDE);
  else bottom = clamp(bottom + dy, top + MINIMUM_SIDE, 100);
  return { x: left, y: top, w: right - left, h: bottom - top };
}
