import { expect, it } from 'vitest';
import { shownScale } from './useSeenAtFullSize';

it('줄인 브라우저에서도 100%로 보인 사진은 100%로 센다', () => {
  // Chrome이 90%에서 알리는 비율. 곱하면 0.9999999999999999가 된다
  const ninety = 0.8999999761581421;
  expect(ninety * (1 / ninety)).toBeLessThan(1);
  for (const ratio of [0.5, 0.67, 0.75, 0.8, ninety, 0.9, 1]) {
    expect(shownScale(1 / ratio, ratio)).toBeGreaterThanOrEqual(1);
    // 화면이 알리는 배율은 소수 넷째 자리까지다
    expect(shownScale(Number((1 / ratio).toFixed(4)), ratio)).toBeGreaterThanOrEqual(1);
  }
});

it('100%에 이르지 않은 사진은 100%로 세지 않고, 확대한 브라우저는 더 쳐주지 않는다', () => {
  expect(shownScale(1, 0.9)).toBe(0.9);
  expect(shownScale(1.32, 0.75)).toBeLessThan(1);
  expect(shownScale(0.999, 1)).toBeLessThan(1);
  expect(shownScale(0.5, 2)).toBe(0.5);
  expect(shownScale(1, 0)).toBe(1);
});
