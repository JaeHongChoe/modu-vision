import { describe, expect, it } from 'vitest';
import { HELD_GATE, OPEN_GATE, fakeEvidence, neededMore, rankedCapture, upper95 } from './evidence';
import { buildResults } from './results';

describe('가짜 근거의 계산은 서버(scipy)와 같다', () => {
  // 서버에서 backend.api.v2.classification_gate의 upper95·needed로 잰 값
  const reference: [number, number, number, number, number, number][] = [
    [1, 7, 0.5207029735913071, 86, 229, 39],
    [0, 7, 0.34816365513116077, 52, 142, 22],
    [0, 12, 0.22092219194555585, 47, 137, 17],
    [0, 59, 0.04950760988822693, 0, 90, 0],
    [0, 27, 0.10501923017634426, 32, 122, 2],
    [2, 40, 0.14915196127321298, 84, 273, 21],
    [1, 100, 0.046559811453538935, 0, 136, 0],
  ];
  it.each(reference)('놓침 %i / 불량 %i', (k, n, bound, at5, at2, at10) => {
    expect(upper95(k, n)).toBeCloseTo(bound, 9);
    expect(neededMore(k, n, 0.05)).toBe(at5);
    expect(neededMore(k, n, 0.02)).toBe(at2);
    expect(neededMore(k, n, 0.1)).toBe(at10);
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
    expect([e.defects, e.misses, e.needed]).toEqual([7, 1, 86]);
    const results = buildResults('goodbad', {});
    expect(results.facts[0]?.text).toContain('불량 7장 중 6장');
    // 혼동표의 불량 행: 놓침 1 + 검출 6 = 7
    expect(results.confusion?.cells[1]).toEqual([1, 6]);
    const ten = e.reviewRanking.find((r) => r.fraction === 0.1);
    expect(ten).toMatchObject({ reviewed: 4, total: 34, defectsFound: 2, totalDefects: 2 });
  });

  it('열린 예시: 결과의 불량 60장 모두 검출 = 근거의 60개 모두 막음, 목표 충족', () => {
    const e = fakeEvidence(OPEN_GATE, 0.05);
    expect(e.reason).toBeNull();
    expect([e.defects, e.misses, e.needed]).toEqual([60, 0, 0]);
    const results = buildResults('goodbad', {}, true);
    expect(results.facts[0]?.text).toContain('불량 60장 중 60장');
    expect(results.confusion?.cells[1]).toEqual([0, 60]);
  });

  it('목표를 바꾸면 같은 근거로 허용 여부와 필요량만 다시 판단한다', () => {
    expect(fakeEvidence(HELD_GATE, 0.1)).toMatchObject({
      reason: 'miss_bound_exceeded',
      needed: 39,
    });
    // 열린 근거에는 먼저 허용한 기록이 의미가 없다
    expect(fakeEvidence(OPEN_GATE, 0.05, { actor: 'kim', at: 1 }).override).toBeNull();
  });
});
