import { describe, expect, it } from 'vitest';
import { niceTicks, tickIndices, tipBeside, tipLeft } from './chartAxis';

describe('축 눈금', () => {
  it('보기 좋은 간격으로 범위를 덮습니다', () => {
    expect(niceTicks(0, 100, 5)).toEqual([0, 25, 50, 75, 100]);
    expect(niceTicks(0, 7, 5)).toEqual([0, 2, 4, 6, 8]);
    const rate = niceTicks(0.93, 1, 5);
    expect(rate[0]).toBeLessThanOrEqual(0.93);
    expect(rate.at(-1)).toBeGreaterThanOrEqual(1);
    expect(rate.every((v, i) => i === 0 || v > rate[i - 1]!)).toBe(true);
    const flat = niceTicks(5, 5);
    expect([flat[0], flat.at(-1)]).toEqual([5, 6]);
  });

  it('가로축 이름은 처음과 끝을 포함해 고르게 고릅니다', () => {
    expect(tickIndices(5, 8)).toEqual([0, 1, 2, 3, 4]);
    const many = tickIndices(90, 8);
    expect(many[0]).toBe(0);
    expect(many.at(-1)).toBe(89);
    expect(many.length).toBeLessThanOrEqual(8);
    expect(tickIndices(0, 8)).toEqual([]);
  });

  it.each([
    [426, 223, 4.5],
    [538, 282, 14],
    [876, 438, 32],
    [1082, 61, 4.5],
    [1082, 1024, 14],
  ])(
    '말풍선이 축과 선택한 점·막대를 비킵니다 (그림 너비 %i, 위치 %i, 반너비 %s)',
    (width, x, radius) => {
      const margin = { left: 56, right: 52 };
      const tip = tipBeside(x, width, radius, margin);
      expect(tip.left).toBeGreaterThanOrEqual(margin.left);
      expect(tip.left + tip.width).toBeLessThanOrEqual(width - margin.right);
      expect(tip.width).toBeGreaterThanOrEqual(140);
      expect(Math.max(tip.left - x, x - tip.left - tip.width)).toBeGreaterThan(radius);
    },
  );

  it('말풍선은 그림 밖으로 나가지 않습니다', () => {
    expect(tipLeft(10, 600)).toBe(0);
    expect(tipLeft(590, 600)).toBe(380);
    expect(tipLeft(300, 600)).toBe(190);
  });
});
