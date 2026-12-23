import { describe, expect, it } from 'vitest';
import { evalCharts } from '../messages.evalcharts';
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

  it('놓친 비율은 실제보다 작게 쓰지 않는다', () => {
    expect(shareText(1, 7)).toBe('14.3%');
    expect(shareText(1, 3)).toBe('33.4%');
    expect(shareText(74, 79)).toBe('93.7%');
    expect(shareText(1, 1000)).toBe('0.1%');
    expect(shareText(1, 999)).toBe('0.2%');
    expect(shareText(1, 10001)).toBe('0.1% 미만');
    for (let whole = 1; whole <= 400; whole++)
      for (let part = 1; part < whole; part++) {
        const shown = Number.parseFloat(shareText(part, whole)) / 100;
        expect(shown).toBeGreaterThanOrEqual(part / whole - 1e-12);
        expect(shown - part / whole).toBeLessThan(0.001);
      }
  });

  it('딱 떨어지는 비율은 그대로이고, 모두 놓치지 않았으면 100%가 아니다', () => {
    expect(shareText(1, 8)).toBe('12.5%');
    expect(shareText(7, 100)).toBe('7.0%');
    expect(shareText(29, 100)).toBe('29.0%');
    expect(shareText(999, 1000)).toBe('99.9%');
    expect(shareText(9999, 10000)).toBe('99.9% 초과');
    expect(shareText(0, 6)).toBe('0%');
    expect(shareText(6, 6)).toBe('100%');
    expect(shareText(1, 0)).toBe('—');
  });

  it('판정 기준 카드의 칸과 문장도 같은 비율을 쓴다', () => {
    for (const [missed, defects] of [
      [1, 7],
      [1, 3],
      [2, 1999],
    ] as const) {
      const share = shareText(missed, defects);
      expect(evalCharts.tileMissed(missed, defects)).toContain(` 중 ${share}`);
      expect(evalCharts.missedCost(missed, defects)).toContain(`(${share})`);
    }
  });

  it('하루 검사량을 1,000장당으로', () => {
    expect(perThousand(881, 1000)).toBe(881);
    expect(perThousand(446, 2000)).toBe(223);
    expect(perThousand(1, 0)).toBeNull();
  });
});
