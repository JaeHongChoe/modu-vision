import { expect, it } from 'vitest';
import { emptyTimeline, foldEvents, type StepItem } from './timeline';
import { describeStep } from './describe';
import { announcements } from './announce';
import { screenPath } from './sync';
import { call, ok } from './testEvents';

const base = {
  timeZone: 'UTC',
  start: '2026-02-01',
  end: '2026-02-14',
  periodDays: 14,
  uncertainRecords: 0,
  deletedPending: 0,
  totals: {
    total: 18,
    passed: 6,
    failed: 11,
    pending: 1,
    routed: 11,
    yieldRate: 6 / 17,
    reviewRate: 11 / 18,
  },
};
function show(value: Record<string, unknown>) {
  const t = foldEvents(emptyTimeline(), [call('operation_trends'), ok('operation_trends', value)]);
  const step = t.items[0] as StepItem;
  const lines = describeStep(step, t);
  return {
    ...lines,
    link: step.link && screenPath('demo', step.link, step),
    spoken: announcements({}, t, 'demo').messages.join(' '),
  };
}

it('조회 기간과 두 분모, 보류 중인 모델의 불량 및 미확정 수를 알립니다', () => {
  const s = show({
    ...base,
    deletedPending: 1,
    hold: { held: 3, confirmedPass: 1, confirmedFail: 1, open: 1, basisUnknown: 2 },
  });
  expect(s.title).toBe('운영 추이 확인');
  expect(s.link).toBe('/p/demo/operate/trends?days=14');
  expect(s.lines[0]).toBe('2026-02-01 ~ 2026-02-14 · UTC');
  expect(s.lines[1]).toBe('운영 검사 18장 · 불합격 11장 · 확인 대기 1장');
  expect(s.spoken).toContain('확정분 수율 35.3% · 판정이 정해진 17장 중 합격 6장');
  expect(s.spoken).toContain('재검률 61.1% · 처음 재검으로 보낸 사진 11장');
  expect(s.spoken).toContain('삭제한 검사의 기록');
  expect(s.spoken).toContain('1장을 불합격으로 확정');
  expect(s.spoken).toContain('대조를 기다리는 사진 1장');
  expect(s.spoken).toContain('대조에서 제외한 사진 2장');
  expect(s.warningLines).toEqual([4, 5, 6, 7]);
});

it('모두 미확정, 확정 중 합격 0장, 기간 내 검사 없음의 의미를 구별합니다', () => {
  const totals = {
    total: 1,
    pending: 1,
    passed: 0,
    failed: 0,
    routed: 1,
    yieldRate: null,
    reviewRate: 1,
  };
  const open = show({ ...base, totals });
  expect(open.spoken).toContain('확인 대기 사진을 확정하면 표시합니다.');
  expect(open.spoken).not.toContain('확정분 수율 0.0%');
  const zero = show({ ...base, totals: { ...totals, pending: 0, failed: 1, yieldRate: 0 } });
  expect(zero.spoken).toContain('확정분 수율 0.0%');
  const empty = show({
    ...base,
    totals: { ...totals, total: 0, pending: 0, routed: 0, reviewRate: null },
  });
  expect(empty.spoken).toContain('이 기간에 운영 검사 기록이 없습니다.');
  expect(empty.spoken).not.toContain('%');
});

it('기다리는 합격 후보가 적으면 화면과 같은 범위로 말하고, 범위가 맞지 않으면 말하지 않습니다', () => {
  const totals = { total: 100, passed: 90, failed: 5, pending: 5, candidates: 5, routed: 50 };
  const rates = { yieldRate: 0.9, yieldHigh: 0.95, reviewRate: 0.5 };
  expect(show({ ...base, totals: { ...totals, ...rates } }).spoken).toContain(
    '확정분 수율 90.0%~95.0% · 판정이 정해진 95장 중 합격 90장',
  );
  expect(show({ ...base, totals: { ...totals, ...rates, yieldHigh: 0.99 } }).spoken).not.toContain(
    '%',
  );
});

it('과거 하루 목록, 준비 중, 읽기 오류 또는 서로 맞지 않는 값으로 수율을 단정하지 않습니다', () => {
  const partial = show({
    ...base,
    uncertainRecords: 2,
    knownFailed: 3,
    knownMisses: 2,
    knownDeletedPending: 1,
  });
  expect(partial.spoken).toContain('이 기간에 확인된 불합격 3장');
  expect(partial.spoken).toContain('놓쳤을 불량 2장');
  expect(partial.spoken).toContain('최소 1장은 삭제한 검사');
  expect(partial.spoken).not.toMatch(/%|없습니다/);
  expect(partial.warningLines).toEqual([1, 2, 3, 4]);
  expect(partial.spoken).toContain('2건을 읽지 못했습니다');
  expect(show({ ...base, preparing: true }).spoken).toContain('이전 결정 기록을 정리하고 있습니다');
  for (const r of [
    { days: [{ total: 12 }] },
    { ...base, preparing: true },
    { ...base, uncertainRecords: 2 },
    { ...base, uncertainRecords: null },
    { ...base, partial: true },
    { ...base, periodDays: 11 },
    { ...base, start: '2026-02-31' },
    { ...base, deletedPending: 2 },
    { ...base, totals: { ...base.totals, total: 17 } },
    { ...base, totals: { ...base.totals, yieldRate: 1 } },
  ]) {
    const s = show(r);
    expect(s.spoken).not.toMatch(/%|불합격 0장|기록이 없습니다/);
    expect(s.warningLines).toHaveLength(1);
  }
  expect(show({ ...base, periodDays: 11 }).link).toBe('/p/demo/operate/trends');
});
