import { describe, expect, it } from 'vitest';
import { decisionVerdict, perThousand, shareText } from './resultDecision';

describe('결과 화면 판단 요약', () => {
  it('검사 금지 모델은 다른 사정과 관계없이 모델 개선이다', () => {
    expect(decisionVerdict({ forbidden: true, missed: 0, held: false })).toBe('improve');
  });

  it('놓친 불량이 있거나 비교할 불량이 없으면 조건부다', () => {
    expect(decisionVerdict({ forbidden: false, missed: 2, held: false })).toBe('caution');
    expect(decisionVerdict({ forbidden: false, missed: 0, held: false, noDefects: true })).toBe(
      'caution',
    );
  });

  it('보류 중이거나 놓친 수를 모르면 지정할 수 있다고만 쓰지 않는다', () => {
    expect(decisionVerdict({ forbidden: false, missed: 0, held: true })).toBe('held');
    expect(decisionVerdict({ forbidden: false, missed: undefined, held: false })).toBe('held');
    expect(decisionVerdict({ forbidden: false, missed: 0, held: false })).toBe('ready');
  });

  it('비율은 1보다 작으면 100%로 올리지 않는다', () => {
    expect(shareText(74, 79)).toBe('93.6%');
    expect(shareText(999, 1000)).toBe('99.9%');
    expect(shareText(9999, 10000)).toBe('99.9%');
    expect(shareText(0, 6)).toBe('0%');
    expect(shareText(6, 6)).toBe('100%');
    expect(shareText(1, 0)).toBe('—');
    expect(shareText(1, 10001)).toBe('0.1% 미만');
  });

  it('하루 검사량을 1,000장당으로', () => {
    expect(perThousand(881, 1000)).toBe(881);
    expect(perThousand(446, 2000)).toBe(223);
    expect(perThousand(1, 0)).toBeNull();
  });
});
