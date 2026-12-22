import { describe, expect, it } from 'vitest';
import { wholeNumber } from './CareForm';

describe('보관 개수와 기한의 입력', () => {
  it('빈 칸과 정수가 아닌 값을 0으로 읽지 않는다', () => {
    for (const text of ['', ' ', '-1', '1.5', '1e3', '일곱', '1000000'])
      expect(wholeNumber(text, 0, 36500)).toBeNull();
  });
  it('범위 안의 정수만 받는다', () => {
    expect(wholeNumber(' 30 ', 0, 36500)).toBe(30);
    expect(wholeNumber('0', 0, 36500)).toBe(0);
    expect(wholeNumber('0', 1, 9999)).toBeNull();
    expect(wholeNumber('36501', 0, 36500)).toBeNull();
  });
});
