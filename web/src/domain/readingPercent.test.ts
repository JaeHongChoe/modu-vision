import { expect, it } from 'vitest';
import { confidenceText, percent } from './reading';

it('읽기 정확도는 틀린 것이 남아 있으면 100.0%로, 맞은 것이 있으면 0.0%로 쓰지 않는다', () => {
  expect(percent(1999 / 2000)).toBe('99.9% 초과');
  expect(percent(0.9994)).toBe('99.9%');
  expect(percent(1)).toBe('100.0%');
  expect(percent(1 / 3000)).toBe('0.1% 미만');
  expect(percent(0)).toBe('0.0%');
  expect(percent(0.875)).toBe('87.5%');
});

it('확신도는 정확도가 아니므로 이전과 같이 반올림한 값을 쓴다', () => {
  expect(confidenceText(0.9999)).toBe('100.0%');
  expect(confidenceText(0.987)).toBe('98.7%');
});
