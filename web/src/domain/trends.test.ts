import { describe, expect, it } from 'vitest';
import type { HoldComparison, TrendDay } from '../api/generated';
import {
  OTHER,
  dayName,
  daysWithoutMiss,
  grainFor,
  holdState,
  noYieldDrawn,
  paretoRows,
  pointName,
  rateText,
  pendingShare,
  recordsQuery,
  trendPoints,
  vitalFew,
  yieldRange,
  yieldText,
} from './trends';

const day = (d: string, total: number, passed: number, failed: number, routed = 0): TrendDay => ({
  day: d,
  total,
  passed,
  failed,
  pending: total - passed - failed,
  routed,
  candidates: 0,
  yieldRate: passed + failed ? passed / (passed + failed) : null,
  reviewRate: total ? routed / total : null,
});

describe('운영 추이 점', () => {
  it('90일까지는 날마다, 1년은 주마다 묶습니다', () => {
    expect(grainFor(7)).toBe('day');
    expect(grainFor(90)).toBe('day');
    expect(grainFor(92)).toBe('day');
    expect(grainFor(93)).toBe('week');
    expect(grainFor(365)).toBe('week');
  });

  it('주마다 묶을 때 합계에서 수율과 재검률을 다시 계산합니다 (평균의 평균이 아님)', () => {
    // 2026-11-29(일) / 11-30(월) ~ 12-06(일) / 12-07(월)
    const days = [
      day('2026-11-29', 10, 10, 0, 1),
      day('2026-11-30', 100, 90, 10, 50),
      day('2026-12-01', 0, 0, 0),
      day('2026-12-06', 300, 297, 1, 30),
      day('2026-12-07', 5, 5, 0, 0),
    ];
    const weeks = trendPoints(days, 'week');
    expect(weeks.map((w) => [w.from, w.to])).toEqual([
      ['2026-11-29', '2026-11-29'],
      ['2026-11-30', '2026-12-06'],
      ['2026-12-07', '2026-12-07'],
    ]);
    const w = weeks[1]!;
    expect(w.total).toBe(400);
    expect(w.pending).toBe(2);
    expect(w.yieldRate).toBeCloseTo(387 / 398, 10);
    expect(w.reviewRate).toBeCloseTo(80 / 400, 10);
    expect(trendPoints([day('2026-12-01', 0, 0, 0)], 'day')[0]!.yieldRate).toBeNull();
    expect(trendPoints([], 'week')).toEqual([]);
  });

  it('서버가 비워 둔 수율과 보내지 않은 합격 후보 수를 0장으로 채우지 않습니다', () => {
    const known = day('2026-12-01', 100, 90, 10);
    const empty = { ...day('2026-12-02', 30, 19, 1), yieldRate: null };
    delete empty.candidates;
    expect(trendPoints([empty], 'day')[0]).toMatchObject({ yieldRate: null, yieldHigh: null });
    const week = trendPoints([known, empty], 'week')[0]!;
    expect(week).toMatchObject({ total: 130, passed: 109, candidates: null, yieldRate: null });
    // 기다리는 사진이 없는 날은 후보도 없으므로 주의 수율을 낼 수 있다.
    const settled = day('2026-12-02', 20, 19, 1);
    delete settled.candidates;
    expect(trendPoints([known, settled], 'week')[0]!.yieldRate).toBeCloseTo(109 / 120, 10);
  });

  it('기다리는 합격 후보가 있으면 수율을 범위로, 같게 읽히면 하나로, 5%p보다 넓으면 적지 않습니다', () => {
    // backend/tests/test_review_counts.py와 같은 값
    expect(yieldRange(9_700, 299, 1)).toEqual({ yieldRate: 0.97, yieldHigh: 0.9701 });
    expect(yieldRange(90, 5, 5)).toEqual({ yieldRate: 0.9, yieldHigh: 0.95 });
    for (const [passed, failed, candidates] of [
      [90, 4, 6],
      [0, 0, 3],
      [0, 2, 2],
    ] as const)
      expect(yieldRange(passed, failed, candidates)).toEqual({ yieldRate: null, yieldHigh: null });
    expect(yieldText(yieldRange(9_700, 299, 1))).toBe('97.0%');
    expect(yieldText(yieldRange(90, 5, 5))).toBe('90.0%~95.0%');
    expect(yieldText(yieldRange(90, 4, 6))).toBe('—');
    const week = trendPoints(
      [
        { ...day('2026-12-01', 60, 57, 3), candidates: 0 },
        { ...day('2026-12-02', 40, 33, 2), candidates: 5 },
      ],
      'week',
    );
    expect(week[0]).toMatchObject({ yieldRate: 0.9, yieldHigh: 0.95 });
  });

  it('주가 해를 넘으면 시작일과 종료일의 연도를 모두 표시합니다', () => {
    const span = { from: '2025-12-29', to: '2026-01-04' };
    expect(pointName(span)).toMatch(/^2025년 12월 29일 .* ~ 2026년 1월 4일 /);
    expect(pointName(span, 'short')).not.toContain('~');
  });

  it('날짜 이름은 시간대를 바꾸지 않고 그 날짜를 그대로 씁니다', () => {
    expect(dayName('2026-12-02')).toContain('12월 2일');
    const oneDay = { from: '2026-12-02', to: '2026-12-02' };
    expect(pointName(oneDay, 'year')).toBe('2026년 ' + dayName(oneDay.from));
    expect(pointName(oneDay)).toBe(dayName(oneDay.from));
    expect(pointName({ from: '2026-11-30', to: '2026-12-06' })).toMatch(/11월 30일.*~.*12월 6일/);
    expect(pointName({ from: '2026-11-30', to: '2026-12-06' }, 'short')).not.toContain('~');
  });
});

describe('불량 종류 Pareto', () => {
  it('많은 순서, 종류 없음은 같은 수에서 뒤로, 누적은 100%로 끝납니다', () => {
    const rows = paretoRows([
      { type: null, count: 5 },
      { type: '찍힘', count: 5 },
      { type: '긁힘', count: 30 },
      { type: '이물', count: 10 },
    ]);
    expect(rows.map((r) => r.type)).toEqual(['긁힘', '이물', '찍힘', null]);
    expect(rows.at(-1)!.cumulative).toBeCloseTo(1, 10);
    expect(rows[0]!.share).toBeCloseTo(0.6, 10);
    expect(vitalFew(rows)).toBe(2);
  });

  it('종류가 많으면 나머지를 기타로 접고, 0장은 뺍니다', () => {
    const items = Array.from({ length: 12 }, (_, i) => ({ type: `t${i}`, count: 12 - i }));
    const rows = paretoRows([...items, { type: 'zero', count: 0 }], 8);
    expect(rows).toHaveLength(8);
    expect(rows[7]!.type).toBe(OTHER);
    expect(rows[7]!.folded).toBe(5);
    expect(rows[7]!.count).toBe(5 + 4 + 3 + 2 + 1);
    expect(paretoRows([])).toEqual([]);
  });
});

const hold = (h: Partial<HoldComparison>): HoldComparison => ({
  modelId: 'm',
  held: 0,
  confirmedPass: 0,
  confirmedFail: 0,
  open: 0,
  basisUnknown: 0,
  firstHeldDay: null,
  lastMissDay: null,
  misses: [],
  ...h,
});

describe('보류 기간의 모델 판단 대조', () => {
  it('놓쳤을 불량이 하나라도 있으면 그것을 먼저 말합니다', () => {
    expect(holdState(null)).toBe('none');
    expect(holdState(hold({}))).toBe('none');
    expect(holdState(hold({ held: 10, confirmedPass: 9, confirmedFail: 1 }))).toBe('missed');
    expect(holdState(hold({ held: 10, confirmedPass: 9, open: 1 }))).toBe('agreed');
    expect(holdState(hold({ held: 3, open: 3 }))).toBe('open');
  });

  it('놓쳤을 불량이 없던 날 수는 마지막으로 나온 날, 없으면 보류 첫 판단부터 셉니다', () => {
    expect(
      daysWithoutMiss(
        hold({ lastMissDay: '2026-12-02', firstHeldDay: '2026-01-01' }),
        '2026-12-12',
      ),
    ).toBe(10);
    expect(daysWithoutMiss(hold({ firstHeldDay: '2026-12-01' }), '2026-12-12')).toBe(11);
    expect(daysWithoutMiss(hold({}), '2026-12-12')).toBeNull();
  });

  it('전년도 이후의 경과 일수와 날짜를 밝히고 미래·없는 날짜는 오늘로 세지 않습니다', () => {
    expect(daysWithoutMiss(hold({ lastMissDay: '2025-11-27' }), '2026-12-12')).toBe(380);
    expect(daysWithoutMiss(hold({ lastMissDay: '2026-12-13' }), '2026-12-12')).toBeNull();
    expect(daysWithoutMiss(hold({ lastMissDay: '2026-02-30' }), '2026-12-12')).toBeNull();
    expect(daysWithoutMiss(hold({ firstHeldDay: '2026-02-28' }), '날짜 없음')).toBeNull();
    expect(dayName('2025-11-27', 'full')).toContain('2025년 11월 27일');
    expect(dayName('2026-12-14', 'full')).toBe('2026년 12월 14일 월요일');
  });
});

describe('표시', () => {
  it('비율은 소수 한 자리이고 100%에 아주 가까워도 100%로 올리지 않습니다', () => {
    expect(rateText(0.9734)).toBe('97.3%');
    expect(rateText(0.99996)).toBe('99.9%');
    expect(rateText(1)).toBe('100.0%');
    expect(rateText(0.0001)).toBe('0.1% 미만');
    expect(rateText(null)).toBe('—');
  });

  it('결정 기록으로 가는 조건을 주소에 담습니다 (종류 없음은 빈 값)', () => {
    const q = new URLSearchParams(
      recordsQuery({ from: '2026-12-01', to: '2026-12-07', type: null, verdict: '불합격' }),
    );
    expect(q.get('from')).toBe('2026-12-01');
    expect(q.has('type') && q.get('type')).toBe('');
    expect(q.get('verdict')).toBe('불합격');
    expect(new URLSearchParams(recordsQuery({ held: true })).get('held')).toBe('1');
  });
});

describe('확인 대기의 몫', () => {
  it('첫날처럼 확인 대기가 많으면 그 몫을 함께 보인다', () => {
    expect(pendingShare({ total: 350, pending: 292 })).toBeCloseTo(0.834, 3);
    expect(pendingShare({ total: 0, pending: 0 })).toBeNull();
  });
});

it('선이 하루라도 그려지면 확인 대기 사진을 확정하라는 말을 하지 않는다', () => {
  const none = { yieldRate: null };
  expect(noYieldDrawn(none, [none, none])).toBe(true);
  expect(noYieldDrawn(none, [{ yieldRate: 0.83 }, none])).toBe(false);
  expect(noYieldDrawn({ yieldRate: 0.9 }, [none])).toBe(false);
});
