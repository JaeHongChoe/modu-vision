import { clamp, type Rect } from './boxes';

type Size = { width: number; height: number };

export function toPercent({ x, y, w, h }: Rect, { width, height }: Size): Rect {
  return {
    x: (x / width) * 100,
    y: (y / height) * 100,
    w: (w / width) * 100,
    h: (h / height) * 100,
  };
}

export function toPixels(rect: Rect, { width, height }: Size): Rect {
  const x = (rect.x / 100) * width;
  const y = (rect.y / 100) * height;
  return {
    x,
    y,
    w: Math.min((rect.w / 100) * width, width - x),
    h: Math.min((rect.h / 100) * height, height - y),
  };
}

export function displayPoint(
  clientX: number,
  clientY: number,
  bounds: Size & { left: number; top: number },
) {
  return {
    x: clamp(((clientX - bounds.left) / bounds.width) * 100, 0, 100),
    y: clamp(((clientY - bounds.top) / bounds.height) * 100, 0, 100),
  };
}
