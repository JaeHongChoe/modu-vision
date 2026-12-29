import { describe, expect, it } from 'vitest';
import { ruleLimit, thresholdPercent, scorePercentText } from './thresholdText';

it('사진별 점수는 끝값에 아주 가까워도 정확한 0과 1을 구분한다', () => {
  expect([0, 1e-11, 0.0001, 0.720932, 0.9999, 0.99999999, 1, NaN].map(scorePercentText)).toEqual([
    '0%',
    '0.01% 미만',
    '0.01%',
    '72.09%',
    '99.99%',
    '99.99% 초과',
    '100%',
    '—',
  ]);
});

describe('thresholdPercent', () => {
  it('never writes a threshold below one as 100%', () => {
    expect(thresholdPercent(0.9976)).toBe('99.76%');
    expect(thresholdPercent(0.99999)).toBe('99.999%');
    expect(thresholdPercent(0.9999999)).toBe('99.99999%');
    expect(thresholdPercent(0.9999999999999999)).toBe('99.99999999999999%');
  });
  it('never writes a threshold above zero as 0%', () => {
    expect(thresholdPercent(0.00004)).toBe('0.004%');
    expect(thresholdPercent(1e-11)).toBe('0.000000001%');
  });
  it('keeps whole and short values short', () => {
    expect(thresholdPercent(0.5)).toBe('50%');
    expect(thresholdPercent(0.905)).toBe('90.5%');
    expect(thresholdPercent(1)).toBe('100%');
    expect(thresholdPercent(0)).toBe('0%');
  });
});

it('규칙의 조건은 소수 넷째 자리에서 안쪽으로 줄인다', () => {
  for (const t of [0.000000001, 0.98040001, 0.6 - 0.2, 0.40009983, 0.9999999999]) {
    expect(ruleLimit(t, '이상')).toBeGreaterThanOrEqual(t);
    expect(ruleLimit(t, '미만')).toBeLessThanOrEqual(t);
  }
  expect(ruleLimit(0.40009983, '미만', true)).toBe(40.0099);
});
