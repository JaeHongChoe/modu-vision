import { describe, expect, it } from 'vitest';
import type { DriftDay } from '../api/generated';
import {
  dayLabel,
  percent,
  summarizeWindow,
  verdictMix,
  limitPercent,
  shiftLimit,
  comparedPercent,
} from './drift';
import { drift as M } from '../messages.field';

function day(over: Partial<DriftDay> & { day: string }): DriftDay {
  return {
    status: 'unknown',
    volume: 0,
    verdictMix: {},
    reviewRate: null,
    reviewed: 0,
    overrideRate: null,
    passToFailRate: null,
    passToFail: 0,
    failToPass: 0,
    scores: null,
    inputs: {},
    alerts: [],
    ...over,
  };
}
const t = { reviewRate: 0.2, passToFailRate: 0.02, inputRelativeChange: 0.25 };

describe('변화 감지 기간 요약', () => {
  it('기록이 없으면 모든 항목이 아직 알 수 없음입니다', () => {
    const s = summarizeWindow([day({ day: '2026-12-01' }), day({ day: '2026-12-02' })], t);
    expect(s.volume).toBe(0);
    expect(s.rates.map((r) => r.state)).toEqual(['unknown', 'unknown']);
    expect(s.rates[0]!.overall).toBeNull();
    expect(s.outCount).toBe(0);
  });

  it('허용 범위는 입력한 소수 자리를 보존하며 매우 작은 값도 0으로 표시하지 않습니다', () => {
    expect(shiftLimit(20.019, -2)).toBe(0.20019);
    expect(shiftLimit(0.20019, 2)).toBe(20.019);
    expect(shiftLimit(1e-8, -2)).toBe(1e-10);
    expect(shiftLimit(1e-10, 2)).toBe(1e-8);
    expect(limitPercent(1e-10)).toBe('0.00000001%');
    expect(limitPercent(0.20019)).toBe('20.019%');
  });

  it('이전 모델이 판정한 사진은 따로 세고, 세는 중이면 0으로 보이지 않습니다', () => {
    const before = day({ day: '2026-12-01', otherModels: 36 });
    const now = day({ day: '2026-12-02', volume: 10, otherModels: 4 });
    const s = summarizeWindow([before, now], t);
    expect([s.volume, s.otherModels]).toEqual([10, 40]);
    expect(summarizeWindow([before, { ...now, otherModels: null }], t).otherModels).toBeNull();
  });

  it('자동 합격을 보류한 날의 재검률은 보이되 허용 범위와 비교하지 않습니다', () => {
    const closed = day({
      day: '2026-12-01',
      volume: 10,
      reviewRate: 1,
      reviewJudged: false,
      passToFailRate: 0,
    });
    const s = summarizeWindow([closed], t);
    expect(s.rates[0]).toMatchObject({ overall: 1, outDays: 0, closedDays: 1, state: 'unknown' });
    expect(s.outCount).toBe(0);
    const unasked = summarizeWindow([{ ...closed, passToFailRate: null }], t);
    expect(unasked.rates.map((r) => r.state)).toEqual(['unknown', 'unknown']);
    expect(unasked.outCount).toBe(0);
    const open = day({ day: '2026-12-02', volume: 10, reviewRate: 0.3 });
    expect(summarizeWindow([closed, open], t).rates[0]).toMatchObject({
      outDays: 1,
      closedDays: 1,
      state: 'out',
    });
  });

  it('재검률은 장수로 묶고, 하루라도 넘으면 벗어남입니다', () => {
    const s = summarizeWindow(
      [
        day({
          day: '2026-12-01',
          volume: 100,
          reviewRate: 0.1,
          verdictMix: { 합격: 85, 재검: 10, 불합격: 5 },
        }),
        day({
          day: '2026-12-02',
          volume: 20,
          reviewRate: 0.3,
          verdictMix: { 합격: 12, 재검: 6, 불합격: 2 },
        }),
      ],
      t,
    );
    const review = s.rates[0]!;
    expect(review.count).toEqual({ part: 16, total: 120 });
    expect(review.overall).toBeCloseTo(16 / 120, 6);
    expect(review.outDays).toBe(1);
    expect(review.state).toBe('out');
    expect(review.peak).toEqual({ day: '2026-12-02', value: 0.3 });
    expect(s.mix).toEqual({ pass: 97, review: 16, fail: 7 });
    expect(s.volume).toBe(120);
    expect(s.outCount).toBeGreaterThan(0);
  });

  it('이미 확정한 재검과 아직 남은 재검을 분리하고 기록이 없는 날을 전체에서 숨기지 않습니다', () => {
    const first = day({
      day: '2026-12-01',
      volume: 11,
      reviewRate: 5 / 11,
      verdictMix: { 불합격: 11 },
      reviewed: 11,
    });
    const report = summarizeWindow([first, day({ day: '2026-12-02' })], t);
    expect(report.mix.review).toBe(0);
    expect(report.rates[0]!.count).toEqual({ part: 5, total: 11 });
    expect(report.rates[0]!.missingDays).toBe(0);
    const partial = summarizeWindow(
      [first, day({ day: '2026-12-02', volume: 19, reviewRate: null })],
      t,
    );
    expect(partial.rates[0]!.overall).toBeNull();
    expect(partial.rates[0]!.peak?.day).toBe(first.day);
    expect(partial.rates[0]!.count).toEqual({ part: 5, total: 11 });
    expect(partial.rates[0]!.missingDays).toBe(1);
    expect(partial.rates[0]!.state).toBe('out');
  });

  it('합격을 번복한 수는 가장 높은 날에 사람이 확인한 합격 수와 대조합니다', () => {
    const flip = summarizeWindow(
      [
        day({ day: '2026-12-01', volume: 30, passToFail: 1, passReviewed: 5, passToFailRate: 0.2 }),
        day({
          day: '2026-12-02',
          volume: 50,
          passToFail: 2,
          passReviewed: 20,
          passToFailRate: 0.1,
        }),
      ],
      t,
    ).rates[1]!;
    expect(flip.count).toEqual({ part: 1, total: 5 });
    expect(flip.peak?.day).toBe('2026-12-01');
  });

  it('합격 → 불합격 변경률은 날마다의 값으로 판단하고 번복 장수를 셉니다', () => {
    const s = summarizeWindow(
      [
        day({
          day: '2026-12-01',
          volume: 50,
          reviewRate: 0.1,
          reviewed: 10,
          overrideRate: 0.2,
          passToFailRate: 0.01,
          passToFail: 1,
          failToPass: 1,
        }),
        day({ day: '2026-12-02', volume: 40, reviewRate: 0.05, reviewed: 0 }),
      ],
      t,
    );
    const flip = s.rates[1]!;
    expect(flip.state).toBe('ok');
    expect(flip.knownDays).toBe(1);
    expect(flip.overall).toBeNull();
    expect(s.reviewed).toBe(10);
    expect(s.overturned).toBe(2);
    expect(s.outCount).toBe(0);
  });

  it('재검으로 온 사진의 확정은 뒤집은 판정으로 세지 않습니다', () => {
    // 서버의 overrideRate는 재검 → 확정도 "다름"으로 센다. 화면은 합격·불합격을 뒤집은 수만 쓴다.
    const s = summarizeWindow(
      [
        day({
          day: '2026-12-01',
          volume: 350,
          reviewed: 46,
          overrideRate: 1,
          passToFail: 0,
          failToPass: 0,
        }),
      ],
      t,
    );
    expect(s.reviewed).toBe(46);
    expect(s.overturned).toBe(0);
  });

  it('알림은 새 날짜부터 모읍니다', () => {
    const alert = (metric: string) => ({ metric, value: 0.5, threshold: 0.2, evidence: [] });
    const s = summarizeWindow(
      [
        day({ day: '2026-12-01', alerts: [alert('reviewRate')] }),
        day({ day: '2026-12-02', alerts: [alert('brightness')] }),
      ],
      t,
    );
    expect(s.alerts.map((a) => a.day)).toEqual(['2026-12-02', '2026-12-01']);
  });

  it('읽을 수 없는 기록은 따로 세고 다른 숫자에는 넣지 않습니다', () => {
    const s = summarizeWindow(
      [day({ day: '2026-12-01', unreadableRecords: 2 }), day({ day: '2026-12-02', volume: 3 })],
      t,
    );
    expect([s.unreadable, s.volume]).toEqual([2, 3]);
    expect(M.volume.unreadable(s.unreadable)).toContain('2건을 읽지 못했습니다');
  });

  it('판정 구성 열쇠가 없으면 0장입니다', () => {
    expect(verdictMix({ verdictMix: { 합격: 3 } })).toEqual({ pass: 3, review: 0, fail: 0 });
  });

  it('종류 이름이 판정과 같아도 검사량과 사람의 종류 확인을 각각 한 번만 셉니다', () => {
    const s = summarizeWindow(
      [
        day({
          day: '2026-12-01',
          volume: 4,
          sortingCount: 4,
          sortedByPerson: 1,
          verdictMix: { '분류 · 재검': 2, '분류 · OK': 1, 재검: 1 },
        }),
        day({
          day: '2026-12-02',
          volume: 3,
          sortingCount: 2,
          sortedByPerson: 1,
          verdictMix: { '분류 · OK': 1, 불합격: 1, 합격: 1 },
        }),
      ],
      t,
    );
    expect(s.volume).toBe(7);
    expect(s.mix).toEqual({ pass: 1, fail: 1, review: 1 });
    expect(s.sortingCount).toBe(6);
    expect(s.sortedByPerson).toBe(2);
    expect(s.classified).toBe(4);
    expect(Object.fromEntries(s.categories)).toEqual({ 재검: 2, OK: 2 });
    expect(s.reviewed).toBe(0);
  });
});

describe('표시 형식', () => {
  it('적은 양을 0으로, 전체 미만을 100%로 반올림하지 않고 설정과 측정을 구분합니다', () => {
    expect(M.volume.perDay(1 / 30)).toBe('하루 평균 0.1장 미만');
    expect(M.volume.perDay(11 / 7)).toBe('하루 평균 약 1.6장');
    expect(M.volume.perDay(3)).toBe('하루 평균 3장');
    expect(M.volume.share(1, 50000)).toContain('0.1% 미만');
    expect(M.volume.share(49999, 50000)).toContain('99.9% 초과');
    expect(M.volume.share(0, 0)).not.toContain('0%');
    expect(limitPercent(0.2001)).toBe('20.01%');
    expect(comparedPercent(0.2000001, 0.2)).toBe('20% 초과');
    expect(comparedPercent(0.2001, 0.2)).toBe('20.01%');
    expect(comparedPercent(0.2001, 0.2001)).toBe('20.01%');
  });
  it('비율은 10% 미만에서 소수 첫째 자리까지 씁니다', () => {
    expect(percent(0.0612)).toBe('6.1%');
    expect(percent(0.2)).toBe('20%');
    expect(percent(0.125)).toBe('13%');
    expect(percent(0)).toBe('0%');
    expect(percent(null)).toBe('');
  });
  it('날짜는 세계 표준시 표기 없이 월·일로 씁니다', () => {
    const label = dayLabel('2026-12-02');
    expect(label).toMatch(/12월 [12]일/);
    expect(label).not.toMatch(/UTC|표준시/);
    expect(dayLabel('잘못된 값')).toBe('잘못된 값');
  });
});
