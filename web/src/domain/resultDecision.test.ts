import { describe, expect, it } from 'vitest';
import { evalCharts } from '../messages.evalcharts';
import { weak } from '../messages.weak';
import { decisionVerdict, foundText, perThousand, shareText } from './resultDecision';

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

  it('찾은 비율은 실제보다 크게 쓰지 않는다', () => {
    expect(foundText(199, 200)).toBe('99.5%');
    expect(foundText(2, 3)).toBe('66.6%');
    expect(foundText(1, 1000)).toBe('0.1%');
    expect(foundText(1, 1001)).toBe('0.1% 미만');
    for (let whole = 1; whole <= 400; whole++)
      for (let part = 1; part < whole; part++) {
        const text = foundText(part, whole);
        const shown = Number.parseFloat(text) / 100;
        expect(shown).toBeLessThanOrEqual(part / whole + 1e-12);
        expect(part / whole - shown).toBeLessThan(0.001);
        // 서버가 나눈 비율만 있을 때도 같은 글이고, 놓친 비율과 더하면 100%를 넘지 않는다
        expect(foundText(part / whole, 1)).toBe(text);
        expect(shown + Number.parseFloat(shareText(whole - part, whole)) / 100).toBeCloseTo(1, 9);
      }
  });

  it('찾은 비율도 딱 떨어지면 그대로이고, 하나라도 놓쳤으면 100%가 아니다', () => {
    expect(foundText(1, 8)).toBe('12.5%');
    expect(foundText(7, 100)).toBe('7.0%');
    expect(foundText(29, 100)).toBe('29.0%');
    expect(foundText(999, 1000)).toBe('99.9%');
    expect(foundText(99999, 100000)).toBe('99.9%');
    expect(foundText(0, 6)).toBe('0%');
    expect(foundText(6, 6)).toBe('100%');
    expect(foundText(1, 0)).toBe('—');
  });

  it('결과 화면의 찾은 사진과 찾은 불량도 같은 비율을 쓴다', () => {
    expect(weak.item.photo(199, 200)).toContain('199장에서 불량을 하나 이상 찾았습니다 (99.5%)');
    expect(weak.item.object(199, 200, '곳')).toContain('199곳을 찾았습니다 (99.5%)');
    expect(weak.item.object(200, 200, '개')).toContain('(100%)');
  });

  it('하루 검사량을 1,000장당으로', () => {
    expect(perThousand(881, 1000)).toBe(881);
    expect(perThousand(446, 2000)).toBe(223);
    expect(perThousand(1, 0)).toBeNull();
  });
});
