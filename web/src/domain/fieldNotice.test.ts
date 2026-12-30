import { describe, expect, it } from 'vitest';
import { evidence } from '../messages.evidence';
import { fieldNotice, photoOfDecision } from './fieldNotice';

const open = { reviewAllNormal: false, reason: null, verified: true };
const held = { reviewAllNormal: true, reason: 'miss_bound_exceeded', verified: false };
const unverified = { reviewAllNormal: false, reason: null, verified: false };

describe('홈 요약의 현장 알림', () => {
  it('삭제한 검사에는 사진 링크를 만들지 않고 기한 초과 알림을 유지합니다', () => {
    const n = { type: 'overdue_audit', decisionId: 'a1b2c3-7', deletedRun: true };
    for (const data of [n, { ...n, runId: 'a1b2c3', rowId: 7 }]) {
      expect(fieldNotice(data)).toMatchObject({
        kind: 'overdueAudit',
        photo: null,
        decisionId: 'a1b2c3-7',
      });
    }
  });
  it('열린 자동 합격이 표본의 놓침으로 닫혔다', () => {
    const n = fieldNotice({
      type: 'field_pass_miss',
      time: '2026-12-03T06:10:00+00:00',
      modelId: 'm',
      decisionId: 'a1b2c3-7',
      gate: held,
      previousGate: open,
    });
    expect(n?.kind).toBe('closedByMiss');
    expect(n?.photo).toEqual({ runId: 'a1b2c3', photoId: '7' });
    expect(n?.time).toBe('2026-12-03T06:10:00+00:00');
  });
  it('양품만으로 시작한 미검증 허용에서 첫 놓침', () => {
    expect(
      fieldNotice({ type: 'field_pass_miss', gate: held, previousGate: unverified })?.kind,
    ).toBe('goodOnlyFirstMiss');
  });
  it('놓쳤지만 열린 채, 이미 닫힌 뒤의 놓침, 근거 변화로 닫힘', () => {
    expect(fieldNotice({ type: 'field_pass_miss', gate: open, previousGate: open })?.kind).toBe(
      'missStillOpen',
    );
    expect(fieldNotice({ type: 'field_pass_miss', gate: held, previousGate: held })?.kind).toBe(
      'missWhileHeld',
    );
    expect(fieldNotice({ type: 'field_gate_closed', gate: held, previousGate: open })?.kind).toBe(
      'closed',
    );
  });
  it('모르는 꼴은 알리지 않고, 라인 결정 번호는 사진을 열 수 없다', () => {
    expect(fieldNotice(null)).toBeNull();
    expect(fieldNotice({ type: 'something' })).toBeNull();
    expect(photoOfDecision('line:2026-12-03:abc')).toBeNull();
    expect(photoOfDecision(null)).toBeNull();
  });
  it('계약 값이 있으면 짐작하지 않는다: runId·rowId로 사진, 라인 결정은 라인 사진, goodOnlyFirstMiss', () => {
    const n = fieldNotice({
      type: 'field_pass_miss',
      decisionId: 'whatever',
      runId: 'run9',
      rowId: '12',
      lineDecisionId: null,
      goodOnlyFirstMiss: false,
      gate: held,
      previousGate: unverified,
    });
    // 전후 판단만 보면 첫 놓침처럼 보이지만 서버가 아니라고 했다
    expect(n?.kind).toBe('closedByMiss');
    expect(n?.photo).toEqual({ runId: 'run9', photoId: '12' });
    const line = fieldNotice({
      type: 'field_pass_miss',
      decisionId: 'a1b2c3-7',
      lineDecisionId: 'a1b2c3-7',
      linePhotoUrl: '/api/v2/projects/p/line-decisions/a1b2c3-7/photo',
      goodOnlyFirstMiss: true,
      gate: held,
      previousGate: unverified,
    });
    expect(line?.kind).toBe('goodOnlyFirstMiss');
    expect(line?.photo).toBeNull();
    expect(line?.linePhotoUrl).toBe('/api/v2/projects/p/line-decisions/a1b2c3-7/photo');
  });
  it('열림은 근거로 센 불량과 놓친 수를 함께 말한다', () => {
    const n = fieldNotice({
      type: 'field_gate_opened',
      decisionId: 'r-1',
      runId: 'r',
      rowId: '1',
      gate: { ...open, independentDefects: 61, independentMisses: 0 },
      previousGate: held,
    });
    expect(n?.kind).toBe('opened');
    expect(n?.basis).toEqual({ defects: 61, misses: 0 });
  });
});

it('놓친 불량의 출처가 확인될 때만 표본 또는 이미 합격한 부품이라고 한다', () => {
  for (const [source, phrase] of [
    ['audit', '표본 확인에서'],
    ['automatic', '이미 자동 합격한 부품에서'],
    ['held', '합격을 보류한 부품에서'],
  ] as const) {
    const n = fieldNotice({
      type: 'field_pass_miss',
      gate: held,
      previousGate: open,
      missSource: source,
    })!;
    for (const automaticPass of [true, false])
      expect(evidence.notice[n.kind]('예', n.missSource, automaticPass)).toContain(phrase);
  }
  expect(evidence.notice.missWhileHeld('예')).not.toContain('표본');
});

describe('R707: 놓친 불량이 확인된 알림', () => {
  const said = (automaticPass: boolean, goodOnlyFirstMiss: boolean) => {
    const n = fieldNotice({
      type: 'field_pass_miss',
      goodOnlyFirstMiss,
      gate: { reviewAllNormal: true },
      previousGate: { reviewAllNormal: false },
    })!;
    return evidence.notice[n.kind]('나사', n.missSource, automaticPass);
  };

  it('자동 합격을 열지 않는 버전에서는 확인된 사실만 말한다', () => {
    expect(said(false, false)).toBe('나사: 놓친 불량이 확인되었습니다.');
    expect(said(false, true)).toBe('나사: 놓친 불량이 확인되었습니다.');
  });

  it('자동 합격을 여는 버전에서는 닫았다고 말한다', () => {
    expect(said(true, false)).toBe('나사: 놓친 불량이 확인되어 자동 합격을 다시 닫았습니다.');
    expect(said(true, true)).toContain('자동 합격을 닫았습니다');
  });
});
