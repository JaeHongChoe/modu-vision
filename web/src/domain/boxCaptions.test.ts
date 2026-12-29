import { expect, it } from 'vitest';
import { placeCaptions } from './boxCaptions';

it('500개의 이름 중 선택과 포인터를 살리고 같은 줄의 겹침을 없앤다', () => {
  const rects = Array.from({ length: 500 }, (_, i) => ({
    left: (i % 25) * 24,
    right: (i % 25) * 24 + 62,
    top: Math.floor(i / 25) * 25,
    bottom: Math.floor(i / 25) * 25 + 18,
  }));
  const bounds = { left: 0, right: 700, top: 0, bottom: 520 };
  // The shortest of several runs: one run also measures what else the machine is doing.
  const runs = Array.from({ length: 9 }, () => {
    const start = performance.now();
    placeCaptions(rects, 1, 2, bounds);
    return performance.now() - start;
  });
  expect(Math.min(...runs)).toBeLessThan(5);
  const { visible, shift } = placeCaptions(rects, 1, 2, bounds);
  expect(shift).toBe(20);
  expect(visible.slice(0, 4)).toEqual([false, true, true, false]);
  const shown = rects
    .map((r, i) => (i === 2 ? { ...r, top: r.top + shift, bottom: r.bottom + shift } : r))
    .filter((_, i) => visible[i]);
  expect(shown.length).toBeGreaterThan(100);
  for (const [i, r] of shown.entries())
    expect(
      shown
        .slice(i + 1)
        .some((s) => s.left < r.right && s.right > r.left && s.top < r.bottom && s.bottom > r.top),
    ).toBe(false);
});

it('브라우저가 돌려준 사각형의 상속된 좌표도 선택한 이름과 비교한다', () => {
  const rect = { left: 10, right: 80, top: 2, bottom: 20 };
  const selected = Object.create(rect);
  const { visible } = placeCaptions([selected, rect], 0, -1, rect);
  expect(visible).toEqual([true, false]);
});
