import { describe, expect, it } from 'vitest';
import { countedScale } from './stageView';
import { neededScale, percentText, sightAt, worse } from './neededScale';

/** 1366×768 화면의 사진 칸에 맞춘 5,000×4,000 사진의 배율 (브라우저 픽셀) */
const FITTED = 0.12;

describe('가장 작은 불량에 필요한 배율', () => {
  it('불량이 12 브라우저 픽셀이 되는 배율이다', () => {
    expect(neededScale(3)).toBe(4);
    expect(neededScale(12)).toBe(1);
    expect(neededScale(40)).toBeCloseTo(0.3);
    expect(neededScale(null)).toBeNull();
  });
  it('1%로 올린다: 말하는 수와 이르러야 하는 배율이 같다', () => {
    expect(neededScale(11)).toBe(1.1);
    expect(neededScale(7)).toBe(1.72);
    expect(neededScale(9)).toBe(1.34);
    expect(neededScale(1000)).toBe(0.02);
    for (let pixels = 1; pixels <= 2000; pixels++) {
      const scale = neededScale(pixels)!;
      expect(percentText(scale)).toBe(`${Math.round(scale * 100)}%`);
      expect(pixels * scale).toBeGreaterThanOrEqual(12 - 1e-6);
      expect(pixels * (scale - 0.01)).toBeLessThan(12);
    }
  });
  it('1픽셀보다 작은 이름표는 1픽셀로 센다', () => {
    for (const pixels of [0.5, 0.00012, 0.0001, 1e-12]) {
      expect(neededScale(pixels)).toBe(12);
      expect(sightAt(pixels, 5)).toBe('unseen');
      expect(sightAt(pixels, 6)).toBe('hard');
      expect(sightAt(pixels, 12)).toBeNull();
    }
  });
  it('크기를 알면 6과 12를 경계로 나눈다', () => {
    expect(sightAt(3, FITTED)).toBe('unseen');
    expect(sightAt(49, FITTED)).toBe('unseen');
    expect(sightAt(50, FITTED)).toBe('hard');
    expect(sightAt(99, FITTED)).toBe('hard');
    expect(sightAt(100, FITTED)).toBeNull();
    expect(sightAt(3, 4)).toBeNull();
  });
  it('크기를 모르면 줄어 보일 때만 말한다', () => {
    expect(sightAt(null, FITTED)).toBe('reduced');
    expect(sightAt(null, 1)).toBeNull();
    expect(sightAt(null, 2)).toBeNull();
  });
  it('원본 크기를 모르면 말하지 않는다', () => {
    expect(sightAt(3, null)).toBeNull();
    expect(sightAt(null, null)).toBeNull();
  });
  // 화면 표시 배율 1.25배는 창이 그만큼 좁아질 뿐, 브라우저 픽셀로 센 값의 뜻은 같다.
  it.each([1, 1.25, 1.5, 2])('화면 표시 배율 %s에서도 브라우저 픽셀로 센다', (ratio) => {
    const fitted = countedScale(FITTED / ratio, ratio);
    expect(fitted).toBeCloseTo(FITTED / ratio);
    expect(sightAt(50, fitted)).toBe(ratio === 1 ? 'hard' : 'unseen');
    expect(countedScale(neededScale(3)!, ratio)).toBe(4);
  });
  it('브라우저를 50%로 보면 두 배로 확대해야 같은 배율이다', () => {
    expect(countedScale(8, 0.5)).toBe(neededScale(3));
  });
  it('같은 검토에서는 더 나쁠 때만 다시 말한다', () => {
    expect(worse('hard', null)).toBe(true);
    expect(worse('unseen', 'hard')).toBe(true);
    expect(worse('hard', 'hard')).toBe(false);
    expect(worse('hard', 'unseen')).toBe(false);
    expect(worse(null, null)).toBe(false);
  });
  it('배율은 실제보다 크게 말하지 않는다', () => {
    expect(percentText(0.1299)).toBe('12%');
    expect(percentText(0.0999)).toBe('9.9%');
    expect(percentText(0.9999)).toBe('99%');
    expect(percentText(0.29)).toBe('29%');
    expect(percentText(4)).toBe('400%');
  });
});
