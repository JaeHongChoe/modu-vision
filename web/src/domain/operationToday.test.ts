import { describe, expect, it } from 'vitest';
import type { Decision } from '../api/line';
import { countableToday, runOfDecision, todayCounts } from './operationToday';
import { browserDay } from './operationTime';

const d = (over: Partial<Decision>): Decision => ({
  decisionId: 'run1-1',
  time: '2026-12-09T01:00:00+00:00',
  project: 'p',
  source: 'watch',
  modelId: 'm',
  modelVersion: null,
  policy: null,
  policyVersion: null,
  photoHash: null,
  name: 'a.png',
  verdict: '합격',
  reasons: [],
  regions: [],
  overrideHistory: [],
  ...over,
});

describe('todayCounts', () => {
  it('같은 초에 소수점 자리와 시간대 표기가 달라도 늦은 접수 시각을 쓴다', () => {
    const counts = todayCounts([
      d({ source: 'api', time: '2026-12-09T14:06:01+09:00' }),
      d({ source: 'api', time: '2026-12-09T05:06:01.012Z' }),
    ]);
    expect(counts.lineLast).toBe('2026-12-09T05:06:01.012Z');
  });
  it('counts verdicts, people and trial photos separately', () => {
    const c = todayCounts([
      d({ decisionId: 'run1-1', verdict: '합격' }),
      d({ decisionId: 'run1-2', verdict: '불합격', overrideHistory: [{ actor: 'a' }] }),
      d({ decisionId: 'run1-3', verdict: '재검', time: '2026-12-09T02:00:00+00:00' }),
      d({ decisionId: 'line-x', source: 'api', verdict: 'NG', time: '2026-12-09T03:00:00Z' }),
      d({ decisionId: 'run2-1', source: 'run', verdict: '합격', trial: true }),
    ]);
    expect(c).toMatchObject({ inspected: 4, pass: 1, fail: 2, waiting: 1, confirmed: 1, trial: 1 });
    expect(c.lineLast).toBe('2026-12-09T03:00:00Z');
    expect(c.lastByRun.get('run1')).toBe('2026-12-09T02:00:00+00:00');
    expect(c.lastByRun.has('run2')).toBe(true);
  });

  it('같은 사진을 이어받은 이력은 빼고 예전 작업자 기록만 있는 확정도 센다', () => {
    const history = [{ decision: 'OK' }];
    const carriedDecision = {
      decision: 'OK',
      sourceRun: 'prior',
      reviewedAt: null,
      reviewer: null,
    };
    for (const extra of [{ carriedDecision }, { decisionSourceRun: 'prior' }]) {
      expect(
        todayCounts([d({ verdict: '합격', overrideHistory: history, ...extra })]).confirmed,
      ).toBe(0);
    }
    expect(
      todayCounts([d({ verdict: '합격', overrideHistory: [{ reviewer: 'viewer' }] })]).confirmed,
    ).toBe(1);
  });

  it('되돌린 확정과 근거가 달라진 사진을 빼고 재검이라는 이름도 종류로 센다', () => {
    const counts = todayCounts([
      d({ verdict: '재검', overrideHistory: [{ event: 'undo', decision: null }] }),
      d({ verdict: '재검', overrideHistory: [{ event: 'decision', decision: 'NG' }] }),
      d({
        verdict: '합격',
        source: 'api',
        overrideHistory: [{ decision: 'NG' }, { decision: null }],
      }),
      d({ verdict: '분류 · 재검', sorting: true, overrideHistory: [{ decision: '재검' }] }),
      d({ verdict: '분류 · NG', sorting: true }),
    ]);
    expect(counts).toMatchObject({
      inspected: 5,
      pass: 1,
      fail: 0,
      waiting: 2,
      confirmed: 1,
      sorted: 2,
    });
  });

  it('되돌림과 이어받은 판정은 사람이 이번 검사에서 확정한 사진으로 세지 않는다', () => {
    const confirmed = { decision: 'NG' };
    const undo = { event: 'undo', decision: null };
    const records = [
      d({ source: 'run', verdict: '재검', overrideHistory: [confirmed, undo] }),
      d({ source: 'watch', verdict: '합격', overrideHistory: [confirmed, undo] }),
      d({ source: 'api', verdict: '합격', overrideHistory: [confirmed, { decision: null }] }),
      d({
        source: 'api',
        verdict: '불합격',
        overrideHistory: [confirmed, { decision: null }, confirmed],
      }),
      d({
        source: 'run',
        verdict: '불합격',
        decisionSourceRun: 'earlier',
        overrideHistory: [confirmed],
      }),
      d({ source: 'watch', verdict: '불합격', overrideHistory: [confirmed] }),
      d({ source: 'run', verdict: '재검', overrideHistory: [confirmed] }),
    ];
    expect(todayCounts(records)).toMatchObject({
      inspected: 7,
      pass: 2,
      fail: 3,
      waiting: 2,
      confirmed: 2,
    });
    for (const [i, row] of records.entries())
      expect(todayCounts([row]).confirmed).toBe([3, 5].includes(i) ? 1 : 0);
  });

  it('uses the instant for the last input even when zone or fractional precision differs', () => {
    const counts = todayCounts([
      d({ source: 'api', time: '2026-12-09T15:01:03+09:00' }),
      d({ source: 'api', time: '2026-12-09T06:01:03.010Z' }),
      d({ time: '2026-12-09T06:01:03Z' }),
      d({ time: '2026-12-09T06:01:03.010+00:00' }),
    ]);
    expect(counts.lineLast).toBe('2026-12-09T06:01:03.010Z');
    expect(counts.lastByRun.get('run1')).toBe('2026-12-09T06:01:03.010+00:00');
  });

  it('excludes invalid dates, sources, verdicts and the next midnight from today', () => {
    const lower = Date.parse('2026-03-01T00:00:00Z'),
      upper = Date.parse('2026-03-02T00:00:00Z');
    const time = '2026-03-01T00:00:00.000Z';
    const valid = (over: Partial<Decision>) => countableToday(d({ time, ...over }), lower, upper);
    expect(valid({})).toBe(true);
    expect(valid({ time: '2026-03-02T08:59:59.999999+09:00' })).toBe(true);
    expect(valid({ time: '2026-03-02T09:00:00+09:00' })).toBe(false);
    expect(valid({ time: '2026-02-29T00:00:00Z' })).toBe(false);
    expect(valid({ time: '2026-03-01T24:00:00+09:00' })).toBe(false);
    expect(valid({ time: '2026-02-28T23:59:59.999999Z' })).toBe(false);
    expect(valid({ verdict: '미상' })).toBe(false);
    expect(valid({ verdict: '분류 · NG', sorting: true })).toBe(true);
    expect(valid({ verdict: '분류 · 재검', sorting: true })).toBe(true);
    expect(valid({ verdict: '미상', sorting: true })).toBe(false);
    expect(valid({ verdict: '분류 · ', sorting: true })).toBe(false);
    expect(valid({ trial: 1 as unknown as boolean })).toBe(false);
    expect(valid({ modelId: [] as unknown as string })).toBe(false);
    expect(valid({ modelId: undefined as unknown as string })).toBe(false);
    expect(valid({ time: '2026-03-01' })).toBe(false);
    expect(valid({ time: '2026-03-01T01:00:00' })).toBe(false);
    expect(valid({ time: '2026-03-01T01:00:00+00:60' })).toBe(false);
    expect(valid({ source: 'unknown' as Decision['source'] })).toBe(false);
  });

  it('reads the run number from the decision number', () => {
    expect(runOfDecision({ decisionId: 'abc-def-12', source: 'watch' })).toBe('abc-def');
    expect(runOfDecision({ decisionId: 'abc-12', source: 'api' })).toBeNull();
  });

  it('starts today at the midnight of the installation, wherever the browser is', () => {
    // 15:30 UTC on the 9th is already 00:30 of the 10th in the installation (Asia/Seoul).
    expect(browserDay(new Date('2026-12-09T15:30:00Z'))).toEqual({
      timeZone: 'Asia/Seoul',
      day: '2026-12-10',
      start: '2026-12-09T15:00:00.000Z',
      end: '2026-12-10T15:00:00.000Z',
      now: '2026-12-09T15:30:00.000Z',
    });
    expect(browserDay(new Date('2026-12-31T14:59:00Z'))).toMatchObject({
      day: '2026-12-31',
      end: '2026-12-31T15:00:00.000Z',
    });
  });
});
