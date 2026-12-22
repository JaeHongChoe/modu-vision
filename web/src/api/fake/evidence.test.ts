import { describe, expect, it } from 'vitest';
import { HELD_GATE, OPEN_GATE, fakeEvidence, neededMore, rankedCapture, upper95 } from './evidence';
import { buildResults } from './results';

describe('가짜 근거의 계산은 서버(순차 규칙)와 같다', () => {
  // 서버에서 backend.api.v2.sequential_gate의 upper95·needed로 잰 값
  const reference: [number, number, number, number, number, number][] = [
    [1, 7, 0.6051028877758902, 120, 316, 55],
    [0, 7, 0.4709589085421825, 90, 240, 40],
    [0, 12, 0.3209357648177523, 85, 235, 35],
    [0, 97, 0.04967911897423725, 0, 150, 0],
    [0, 27, 0.16357939550170653, 70, 220, 20],
    [2, 40, 0.18421305746228117, 118, 359, 37],
    [1, 140, 0.04541264152142112, 0, 183, 0],
  ];
  it.each(reference)('놓침 %i / 불량 %i', (k, n, bound, at5, at2, at10) => {
    expect(upper95(k, n)).toBeCloseTo(bound, 9);
    expect(neededMore(k, n, 0.05)).toBe(at5);
    expect(neededMore(k, n, 0.02)).toBe(at2);
    expect(neededMore(k, n, 0.1)).toBe(at10);
  });

  it('목표 5%에서 놓침 없이 열리는 선은 97묶음이다 (60묶음은 보류)', () => {
    expect(neededMore(0, 0, 0.05)).toBe(97);
    expect(neededMore(0, 60, 0.05)).toBe(37);
  });

  it('불량이 없으면 상한이 없고 모두 놓치면 100%', () => {
    expect(upper95(0, 0)).toBeNull();
    expect(upper95(3, 3)).toBe(1);
  });

  it('상위 구간은 경계의 동점을 모두 넣는다', () => {
    const rows = rankedCapture([
      [0.9, true],
      [0.5, false],
      [0.5, true],
      [0.1, false],
    ]);
    // 5~25%는 1장이지만, 50%의 경계(0.5) 동점 두 장은 함께 들어가 3장이 된다
    expect(rows.map((r) => [r.reviewed, r.defectsFound])).toEqual([
      [1, 1],
      [1, 1],
      [1, 1],
      [3, 2],
    ]);
  });
});

describe('가짜 화면의 숫자는 서로 맞는다', () => {
  it('보류 예시: 결과의 불량 7장 중 1장 놓침 = 근거의 확인 7개·놓침 1개', () => {
    const e = fakeEvidence(HELD_GATE, 0.05);
    expect(e.reason).toBe('miss_bound_exceeded');
    expect([e.defects, e.misses, e.needed]).toEqual([7, 1, 120]);
    const results = buildResults('goodbad', {});
    expect(results.facts[0]?.text).toContain('불량 7장 중 6장');
    // 혼동표의 불량 행: 놓침 1 + 검출 6 = 7
    expect(results.confusion?.cells[1]).toEqual([1, 6]);
    const ten = e.reviewRanking.find((r) => r.fraction === 0.1);
    expect(ten).toMatchObject({ reviewed: 4, total: 34, defectsFound: 2, totalDefects: 2 });
  });

  it('열린 예시: 결과의 검증 불량 60장 모두 검출, 근거는 현장에서 확인한 97묶음 모두 막음으로 목표 충족', () => {
    const e = fakeEvidence(OPEN_GATE, 0.05);
    expect(e.reason).toBeNull();
    expect([e.defects, e.misses, e.needed]).toEqual([97, 0, 0]);
    const results = buildResults('goodbad', {}, true);
    expect(results.facts[0]?.text).toContain('불량 60장 중 60장');
    expect(results.confusion?.cells[1]).toEqual([0, 60]);
  });

  it('목표를 바꾸면 같은 근거로 허용 여부와 필요량만 다시 판단한다', () => {
    expect(fakeEvidence(HELD_GATE, 0.1)).toMatchObject({
      reason: 'miss_bound_exceeded',
      needed: 55,
    });
    // 열린 근거에는 먼저 허용한 기록이 의미가 없다
    expect(fakeEvidence(OPEN_GATE, 0.05, { actor: 'kim', at: 1 }).override).toBeNull();
  });
});
