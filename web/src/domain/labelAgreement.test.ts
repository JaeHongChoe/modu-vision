import { describe, expect, it } from 'vitest';
import {
  boxAgreement,
  boxIou,
  labelAgreement,
  reviewDifference,
  rowBelow,
  scoreText,
  summarize,
} from './labelAgreement';

const box = (cls: string, x: number, y: number, w: number, h: number) => ({ cls, x, y, w, h });

describe('종류별 일치 점수 (서버 label_quality와 같은 규칙)', () => {
  it('분류에서 양품을 고른 방향을 확인한 뒤에만 누락을 안내한다', () => {
    const project = { normalLabel: '기준' };
    const first = {
      task: 'classification',
      firstLabel: '기준',
      secondLabel: '찍힘',
      missedByFirst: 1,
    };
    const second = { ...first, firstLabel: '찍힘', secondLabel: '기준' };
    expect(reviewDifference(first, project)).toBe('first');
    expect(reviewDifference(second, project)).toBe('second');
    expect(
      reviewDifference(second, { normalLabel: null, legacyNormalLabels: ['기준', '다른 기준'] }),
    ).toBe('second');
    expect(reviewDifference({ ...second, secondLabel: '긁힘' }, project)).toBe('labels');
    expect(
      reviewDifference({ ...second, secondLabel: '찍힘', missedByFirst: 0 }, project),
    ).toBeNull();
    expect(reviewDifference(first, { normalLabel: null })).toBe('labels');
    expect(reviewDifference(first)).toBe('labels');
    expect(
      reviewDifference({ ...first, task: 'anomaly', firstLabel: 'defect', secondLabel: 'good' }),
    ).toBe('second');
    expect(
      reviewDifference({ ...first, task: 'anomaly', firstLabel: 'good', secondLabel: 'defect' }),
    ).toBe('first');
    expect(reviewDifference({ task: 'detection', missedByFirst: 1 })).toBe('first');
    expect(reviewDifference({ task: 'segmentation', missedByFirst: 0 })).toBeNull();
  });

  it('IoU', () => {
    expect(boxIou(box('a', 0, 0, 10, 10), box('a', 0, 0, 10, 10))).toBe(1);
    expect(boxIou(box('a', 0, 0, 10, 10), box('a', 20, 0, 10, 10))).toBe(0);
    expect(boxIou(box('a', 0, 0, 10, 10), box('a', 1, 0, 10, 10))).toBeCloseTo(90 / 110);
  });

  it('빠뜨린 결함과 더 그린 박스가 점수를 낮춘다', () => {
    const first = [box('긁힘', 0, 0, 10, 10), box('찍힘', 50, 50, 10, 10)];
    const second = [box('긁힘', 1, 0, 10, 10), box('긁힘', 80, 0, 5, 5)];
    const rows = Object.fromEntries(boxAgreement(first, second).map((r) => [r.cls, r]));
    expect(rows['긁힘']).toMatchObject({ first: 1, second: 2, matched: 1, missedByFirst: 1 });
    expect(rows['긁힘']!.score).toBeCloseTo(90 / 110 / 2, 4);
    expect(rows['찍힘']).toMatchObject({ score: 0, missedBySecond: 1, missedByFirst: 0 });
    expect(summarize(Object.values(rows), 0.5)).toMatchObject({ overall: 0, below: true });
  });

  it('거의 닿기만 한 박스는 같은 결함으로 보지 않는다', () => {
    const [row] = boxAgreement([box('c', 0, 0, 10, 10)], [box('c', 9.5, 0, 10, 10)]);
    expect(row).toMatchObject({ matched: 0, missedByFirst: 1, missedBySecond: 1, score: 0 });
  });

  it('둘 다 결함이 없으면 일치', () => {
    expect(boxAgreement([], [])).toEqual([]);
    expect(summarize([], 0.5)).toEqual({ overall: 1, missedByFirst: 0, below: false });
  });

  it('사진 이름표', () => {
    expect(labelAgreement('NG', 'NG')).toEqual([
      {
        cls: 'NG',
        unit: 'photo',
        first: 1,
        second: 1,
        matched: 1,
        score: 1,
        missedByFirst: 0,
        missedBySecond: 0,
      },
    ]);
    const rows = labelAgreement('OK', 'NG');
    expect(rows.map((r) => r.cls)).toEqual(['NG', 'OK']);
    expect(rows[0]).toMatchObject({ missedByFirst: 1, score: 0 });
    expect(labelAgreement(null, null)).toEqual([]);
  });

  it('실제 겹친 비율로 동의 의견 의무와 색상을 정하고 기준·양 끝값을 넘겨 쓰지 않는다', () => {
    const rows = boxAgreement([box('c', 0, 0, 101, 101)], [box('c', 6, 6, 68, 75)]);
    const score = 5100 / 10201;
    expect(rows[0]!.score).toBe(score);
    expect(rowBelow(rows[0]!, 0.5)).toBe(true);
    expect(summarize(rows, 0.5)).toMatchObject({ overall: score, below: true });
    expect(scoreText(score, 0.5)).toBe('50% 미만');
    expect(scoreText(0.5, 0.5)).toBe('50%');
    expect(scoreText(0.5, 0.50001)).toBe('50%');
    expect(scoreText(0.4998, 0.5)).toBe('49.98%');
    expect(scoreText(2 / 5001, 0.5)).toBe('0.04%');
    expect(scoreText(1 / 50000, 0.5)).toBe('0.01% 미만');
    expect(scoreText(49999 / 50000, 0.5)).toBe('99.99% 초과');
    expect(scoreText(0, 0.5)).toBe('0%');
    expect(scoreText(1, 0.5)).toBe('100%');
    expect(scoreText(NaN, 0.5)).toBe('—');
  });

  it('기준 미달 판단과 표시', () => {
    const [row] = boxAgreement([box('c', 0, 0, 10, 10)], [box('c', 0, 0, 10, 12)]);
    expect(rowBelow(row!, 0.5)).toBe(false);
    expect(rowBelow(row!, 0.9)).toBe(true);
    expect(scoreText(0.8333)).toBe('83%');
  });
});
