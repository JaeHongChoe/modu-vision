import { describe, expect, it } from 'vitest';
import { nearestThreshold, selectableThresholds, thresholdByKey } from './thresholdPreview';

describe('기준 막대: 그림과 같은 점수 축에서 고를 수 있는 값에 멈춘다', () => {
  const counts = {
    total: 0,
    good: 0,
    defects: 0,
    missed: 0,
    rejected: 0,
    review: 0,
    reviewGood: 0,
    reviewDefect: 0,
  };
  const sweep = [0.3, 0.31, 0.32, 0.9, 0.9, 1].map((threshold) => ({
    threshold,
    opened: counts,
    held: counts,
    passCandidateDefects: 0,
  }));
  const full = { from: 0, to: 1 };
  const values = selectableThresholds(sweep, full);

  it('보이는 구간의 값만 한 번씩 고른다', () => {
    expect(values).toEqual([0.3, 0.31, 0.32, 0.9, 1]);
    expect(selectableThresholds(sweep, { from: 0.9, to: 1 })).toEqual([0.9, 1]);
  });

  it('값의 순서가 아니라 점수로 가장 가까운 값을 고른다', () => {
    expect(nearestThreshold(values, 0.5)).toBe(0.32);
    expect(nearestThreshold(values, 0.7)).toBe(0.9);
    expect(nearestThreshold(values, 0)).toBe(0.3);
    expect(nearestThreshold([], 0.5)).toBeUndefined();
  });

  it('화살표는 다음 값으로, Page Up·Down은 적어도 한 값을 옮기고 양 끝에서 멈춘다', () => {
    const key = (t: number, k: string) => thresholdByKey(values, t, k, full);
    expect(key(0.32, 'ArrowRight')).toBe(0.9);
    expect(key(0.9, 'ArrowDown')).toBe(0.32);
    expect(key(0.3, 'PageUp')).toBe(0.32);
    expect(key(0.32, 'PageUp')).toBe(0.9);
    expect(key(0.32, 'PageDown')).toBe(0.3);
    expect(key(0.9, 'Home')).toBe(0.3);
    expect(key(0.3, 'End')).toBe(1);
    expect(key(1, 'ArrowUp')).toBe(1);
    expect(key(0.3, 'ArrowLeft')).toBe(0.3);
    expect(key(0.3, 'Tab')).toBeUndefined();
  });
});
