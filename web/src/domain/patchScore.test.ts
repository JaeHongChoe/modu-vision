import { it, expect } from 'vitest';
import { patchScore, patchThreshold } from './patchScore';

it('사진 점수와 불합격 기준을 반올림해도 판정이 뒤집혀 보이지 않는다', () => {
  const t = 0.6423630251159668;
  expect(patchThreshold(t)).toBe(String(t));
  expect(patchThreshold(0.5)).toBe('0.500');
  expect(patchScore(t, t)).toBe(String(t));
  expect(patchScore(t + 0.00001, t)).toBe(String(t + 0.00001));
  expect(patchScore(0.49999, 0.5)).toBe('0.49999');
  expect(patchScore(0.7213215, t)).toBe('0.721');
});
