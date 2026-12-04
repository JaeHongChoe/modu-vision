import { describe, expect, it } from 'vitest';
import { noticeFor, permission, summarize, type FieldRow } from './fieldEvidence';

const row = (
  id: number,
  stream: FieldRow['stream'],
  wouldPass: boolean,
  decision: string | null,
) => ({
  runId: 'r1',
  rowId: id,
  stream,
  wouldPass,
  automaticPass: false,
  decision,
  reviewedAt: decision ? `2026-12-03T00:00:0${id}Z` : null,
});

describe('가짜 현장 근거 (서버 field_evidence와 같은 셈)', () => {
  it('막음은 앞선 사진이 모두 확인된 뒤에만 센다', () => {
    const early = summarize([row(1, 'held', true, null), row(2, 'held', false, 'NG')]);
    expect(early.caught).toBe(0);
    const done = summarize([row(1, 'held', true, 'OK'), row(2, 'held', false, 'NG')]);
    expect(done.caught).toBe(1);
    expect(done.confirmedGood).toBe(1);
  });
  it('검증 60개 + 현장 1개면 목표 4.8%를 충족해 열리고, 표본의 놓침 하나로 다시 닫힌다', () => {
    const v = { defects: 60, misses: 0 };
    expect(permission(v, summarize([]), 0.048).reviewAllNormal).toBe(true);
    expect(permission(v, summarize([]), 0.048).additionalZeroMissDefectsNeeded).toBe(1);
    const opened = summarize([row(1, 'held', false, 'NG')]);
    const openGate = permission(v, opened, 0.048);
    expect(openGate.reviewAllNormal).toBe(false);
    const rows = [row(1, 'held', false, 'NG'), { ...row(2, 'audit', true, 'NG'), runId: 'r2' }];
    const after = summarize(rows);
    expect(after.auditMissed).toBe(1);
    expect(after.observedPassMiss).toBe(true);
    const closed = permission(v, after, 0.048);
    expect(closed.reviewAllNormal).toBe(true);
    const notice = noticeFor(openGate, closed, {
      runId: 'r2',
      rowId: 2,
      stream: 'audit',
      wouldPass: true,
      before: null,
      after: 'NG',
      modelId: 'm',
      time: 't',
    });
    expect(notice).toMatchObject({
      type: 'field_pass_miss',
      decisionId: 'r2-2',
      runId: 'r2',
      rowId: '2',
      goodOnlyFirstMiss: false,
    });
    const openedNotice = noticeFor(permission(v, summarize([]), 0.048), openGate, {
      runId: 'r1',
      rowId: 1,
      stream: 'held',
      wouldPass: false,
      before: null,
      after: 'NG',
      modelId: 'm',
      time: 't',
    });
    expect(openedNotice).toMatchObject({ type: 'field_gate_opened', runId: 'r1', rowId: '1' });
    expect(openedNotice?.gate).toMatchObject({ independentDefects: 61, independentMisses: 0 });
  });
  it('표본 밖 확인은 표시만 하고 근거에 넣지 않는다', () => {
    const s = summarize([row(1, 'unsampled', false, 'NG')]);
    expect(s.unsampledConfirmations).toBe(1);
    expect(s.caught).toBe(0);
  });
});
