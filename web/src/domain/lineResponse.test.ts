import { describe, expect, it } from 'vitest';
import { assumedOf, cycleText, durationMs, mainMiss, overLimit, paceText } from './lineResponse';

const none = { busy: 0, timeout: 0, late: 0, limited: 0, failed: 0, resent: 0 };

describe('라인 응답', () => {
  it('가장 많은 원인 하나를 고르고, 모두 제시간이면 고르지 않는다', () => {
    expect(mainMiss(none)).toBeNull();
    expect(mainMiss({ ...none, busy: 2, limited: 3 })).toBe('limited');
    expect(mainMiss({ ...none, late: 1 })).toBe('late');
  });

  it('가정한 기한은 비움, 쓸 수 있는 초, 쓸 수 없는 값을 가린다', () => {
    expect(assumedOf(' ')).toBeUndefined();
    expect(assumedOf('0.35')).toBe(0.35);
    expect(assumedOf('60')).toBe(60);
    for (const bad of ['0', '-1', '61', '1e1', 'abc', '0.0001', '1,5'])
      expect(assumedOf(bad)).toBeNull();
  });

  it('1초부터는 초로 적는다', () => {
    expect(durationMs(310.4)).toBe('310 ms');
    expect(durationMs(1234)).toBe('1.23초');
  });

  it('간격이 한도에 꼭 맞으면 들어가고, 측정하지 못했으면 말하지 않는다', () => {
    expect([499, 499.9, 500, null].map((ms) => overLimit(ms, 120))).toEqual([
      true,
      true,
      false,
      false,
    ]);
  });

  it('반올림이 한도의 안과 밖을 바꾸지 않는다', () => {
    expect([499.9, 499.99995, 500, 400, 1234].map(cycleText)).toEqual([
      '499.9 ms',
      '499.9 ms',
      '500 ms',
      '400 ms',
      '1.23초',
    ]);
    expect([499.9, 499.99995, 500, 500.1, 400].map(paceText)).toEqual([
      '120.1',
      '120.1',
      '120',
      '120',
      '150',
    ]);
    expect(overLimit(499.99995, 120)).toBe(true);
  });
});
