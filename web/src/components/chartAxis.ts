import { useEffect, useState, type KeyboardEvent, type MouseEvent, type RefObject } from 'react';

/**
 * 축이 있는 그림(TrendAxisChart, ParetoChart)의 공통 계산. 그림은 직접 그리는 SVG이고,
 * 글자가 늘어나지 않도록 viewBox를 실제 픽셀 너비와 같게 둔다.
 */

/** [min, max]를 덮는 보기 좋은 눈금 (1·2·2.5·5 × 10^k 간격) */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0];
  if (max <= min) max = min + 1;
  const raw = (max - min) / Math.max(1, count - 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * mag >= raw - 1e-12) ?? 10) * mag;
  const lo = Math.floor(min / step + 1e-9) * step;
  const hi = Math.ceil(max / step - 1e-9) * step;
  const out: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v / step) * step);
  return out;
}

/** 장수는 정수 눈금만 쓴다. 표시 문자열의 자릿수와 단위를 포함해 왼쪽 여백을 잡는다. */
export function countAxis(max: number, format: (n: number) => string) {
  const ticks = niceTicks(0, Math.max(1, max), 5).filter(Number.isInteger);
  const longest = Math.max(...ticks.map((tick) => format(tick).length));
  return { ticks, left: Math.max(56, 12 + longest * 8) };
}

/** n개 점 중 축에 이름을 적을 점 (처음과 끝을 포함해 고르게, 많아야 most개) */
export function tickIndices(n: number, most: number): number[] {
  if (n <= 0) return [];
  if (n <= most) return Array.from({ length: n }, (_, i) => i);
  const step = Math.ceil((n - 1) / (most - 1));
  const out: number[] = [];
  for (let i = 0; i < n - 1; i += step) out.push(i);
  // 마지막 이름과 겹치지 않게 너무 가까운 눈금은 뺀다
  if (out.length > 1 && n - 1 - (out.at(-1) ?? 0) < step * 0.75) out.pop();
  out.push(n - 1);
  return out;
}

/** 감싼 요소의 너비 (픽셀). 처음 그릴 때와 크기 정보를 줄 수 없는 환경에서는 fallback. */
export function useChartWidth(ref: RefObject<HTMLElement | null>, fallback: number): number {
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const read = () => {
      const w = Math.floor(el.getBoundingClientRect().width);
      if (w > 0) setWidth(w);
    };
    read();
    const observer = new ResizeObserver(read);
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

/**
 * 키보드와 마우스로 고르는 점. ← → 이동, Home·End 처음·끝, Enter·Space 열기, Esc 해제.
 */
export function useChartCursor(n: number, onSelect?: (i: number) => void) {
  const [active, setActive] = useState<number | null>(null);
  const current = active != null && active < n ? active : null;
  const onKeyDown = (e: KeyboardEvent) => {
    if (n === 0) return;
    let next: number | null = null;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown')
      next = current == null ? 0 : Math.min(n - 1, current + 1);
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp')
      next = current == null ? n - 1 : Math.max(0, current - 1);
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = n - 1;
    else if ((e.key === 'Enter' || e.key === ' ') && current != null && onSelect) {
      e.preventDefault();
      onSelect(current);
      return;
    } else if (e.key === 'Escape') {
      setActive(null);
      return;
    }
    if (next != null) {
      e.preventDefault();
      setActive(next);
    }
  };
  // 키보드로 다른 점을 살피거나 Esc를 눌러도 마우스의 위치는 바뀌지 않는다.
  // 클릭한 순간의 화면 좌표로 다시 찾는다. Enter와 Space는 키보드 선택을 유지한다.
  const atPointer = (e: MouseEvent<SVGRectElement>) => {
    const { left, width } = e.currentTarget.getBoundingClientRect();
    if (!n || width <= 0) return null;
    const index = Math.floor(((e.clientX - left) / width) * n);
    return Math.max(0, Math.min(n - 1, index));
  };
  const pointer = {
    onMouseMove: (e: MouseEvent<SVGRectElement>) => setActive(atPointer(e)),
    onMouseLeave: () => setActive(null),
    onClick: (e: MouseEvent<SVGRectElement>) => {
      const i = atPointer(e);
      if (i != null) onSelect?.(i);
    },
  };
  return { active: current, setActive, onKeyDown, pointer };
}

const TIP_WIDTH = 220;

/** 말풍선의 중심을 기준으로 그림 안에 들어오는 왼쪽 위치를 구한다. */
export function tipLeft(x: number, width: number, tip = TIP_WIDTH): number {
  return Math.max(0, Math.min(width - tip, x - tip / 2));
}

/** 양쪽 축을 제외하고 넓은 쪽에 둔다. 폭이 좁으면 막대나 점을 덮지 않게 줄바꿈한다. */
export function tipBeside(
  x: number,
  width: number,
  radius: number,
  margin: { left: number; right: number },
) {
  const left = x - margin.left;
  const right = width - margin.right - x;
  const gap = radius + 12;
  const size = Math.min(TIP_WIDTH, Math.max(0, Math.floor(Math.max(left, right) - gap)));
  const center = x + (left > right ? -1 : 1) * (gap + size / 2);
  return { left: tipLeft(center, width, size), width: size };
}
