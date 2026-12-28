import { describe, expect, it } from 'vitest';
import { ApiError, type InspectionRow } from '../../api';
import {
  currentLast,
  decisionError,
  settlementSides,
  decisionMarks,
  latestRow,
  noMarks,
  remainingReview,
  storedAs,
  undoTarget,
  type DecisionMarks,
  type MarkAction,
} from './useDecisions';

const row = (over: Partial<InspectionRow> = {}): InspectionRow => ({
  id: 7,
  name: 'a.png',
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});
const recorded = row({ decision: 'NG', decisionRevision: 1, reviewer: 'x' });

describe('확정 직후의 되돌리기', () => {
  it('확정한 기록이 없으면 되돌릴 행이 없다', () => {
    expect(undoTarget(null, [row()])).toBeUndefined();
  });

  it('목록이 확정 전 행을 들고 있어도 서버가 돌려준 기록 번호로 되돌린다', () => {
    const last = { rowId: 7, label: '불합격', row: recorded };
    expect(undoTarget(last, [row()])).toBe(recorded);
    expect(undoTarget(last, [])).toBe(recorded);
  });

  it('목록을 다시 읽어 같거나 더 새로운 기록 번호가 오면 그 행을 쓴다', () => {
    const last = { rowId: 7, label: '불합격', row: recorded };
    const live = row({ decision: 'NG', decisionRevision: 1 });
    expect(undoTarget(last, [live])).toBe(live);
    const other = row({ decision: 'OK', decisionRevision: 3 });
    expect(undoTarget(last, [other])).toBe(other);
    expect(currentLast(last, [live])).toBe(last);
    expect(currentLast(last, [other])).toBeNull();
    expect(currentLast(last, [row({ decisionRevision: 2 })])).toBeNull();
    expect(currentLast(last, [row({ decision: 'NG', decisionRevision: 3 })])).toBeNull();
    expect(currentLast(last, [row()])).toBe(last);
    expect(currentLast(last, [])).toBe(last);
  });
});

describe('저장한 뒤의 문장은 서버가 저장한 것을 따른다', () => {
  const disputed = (opinion: string) =>
    row({
      needsReview: true,
      disputedOpinion: opinion,
      decisionRevision: 2,
    } as Partial<InspectionRow>);

  it('다른 사람의 불합격에 누른 합격은 확정이 아니라 다른 의견이다', () => {
    expect(storedAs(disputed('OK'), 'OK')).toBe('disagreement');
  });

  it('다른 사람의 합격에 누른 불합격은 확정이 아니라 다른 의견이다', () => {
    expect(storedAs(disputed('NG'), 'NG')).toBe('disagreement');
  });

  it('기록한 합격이 지금 재검이면 확정했다고 하지 않는다', () => {
    expect(storedAs(row({ decision: 'REVIEW', decisionRevision: 1 }), 'OK')).toBe('waiting');
    expect(storedAs(row({ needsReview: true, decisionRevision: 2 }), 'OK')).toBe('review');
  });

  it('현재 판정이 된 것만 확정이다', () => {
    expect(storedAs(recorded, 'NG')).toBe('decided');
  });
});

describe('이견 정리 창의 두 판정', () => {
  it('서버가 이견으로 표시한 사진은 그 값을 쓴다', () => {
    const pass = row({ disputedDecision: 'OK', disputedOpinion: 'NG' });
    expect(settlementSides(pass)).toEqual({ standing: 'OK', opinion: 'NG' });
    const undone = row({ disputedDecision: 'NG', disputedOpinion: null });
    expect(settlementSides(undone)).toEqual({ standing: 'NG', opinion: null });
  });

  it('다른 사람의 불합격 의견으로 보류된 합격은 합격과 불합격이다', () => {
    expect(settlementSides(row({ decision: 'REVIEW' }))).toEqual({ standing: 'OK', opinion: 'NG' });
    expect(settlementSides(row({ decision: 'OK' }))).toEqual({ standing: 'OK', opinion: 'NG' });
  });

  it('불합격이 남은 사진은 불합격과 합격이다', () => {
    expect(settlementSides(recorded)).toEqual({ standing: 'NG', opinion: 'OK' });
  });
});

describe('기록하는 중이라는 표시는 서버의 답을 알면 끝난다', () => {
  const after = (...actions: MarkAction[]): DecisionMarks => actions.reduce(decisionMarks, noMarks);
  const sent = (choice: string, over: Partial<InspectionRow> = {}, at = 100): MarkAction => ({
    type: 'sent',
    row: row(over),
    choice,
    at,
    sorting: false,
  });
  const stored = (over: Partial<InspectionRow>): MarkAction => ({
    type: 'stored',
    row: row({ decisionRevision: 1, ...over }),
    sorting: false,
  });

  it('두 사람 확인에서 재검으로 답한 합격: 표시가 끝나고 재검 수는 줄지 않는다', () => {
    const marks = after(
      sent('OK'),
      stored({ decision: 'REVIEW', recordedVerdict: 'OK', secondCheck: 'pending' }),
    );
    expect(marks.onWay.size).toBe(0);
    expect(marks.events).toEqual([{ at: 100, delta: 0 }]);
    expect(marks.saved.get(7)?.decision).toBe('REVIEW');
  });

  it('두 번째 확인을 기다리는 불합격: 이미 불합격이므로 재검 수가 준다', () => {
    const marks = after(sent('NG'), stored({ decision: 'NG', secondCheck: 'pending' }));
    expect(marks.onWay.size).toBe(0);
    expect(marks.events).toEqual([{ at: 100, delta: -1 }]);
  });

  it('다른 의견으로 기록되어 재검으로 남은 판정: 표시가 끝나고 재검 수는 줄지 않는다', () => {
    const marks = after(
      sent('OK'),
      stored({ needsReview: true, disputedOpinion: 'OK', returnedForDisagreement: true }),
    );
    expect(marks.onWay.size).toBe(0);
    expect(marks.events).toEqual([{ at: 100, delta: 0 }]);
  });

  it('저장하지 못하면 표시만 끝나고 아무것도 기록하지 않는다', () => {
    expect(after(sent('NG'), { type: 'failed', id: 7 })).toEqual(noMarks);
  });

  it('응답 전의 두 번째 누름은 아무것도 바꾸지 않는다', () => {
    const once = after(sent('NG'));
    expect(decisionMarks(once, sent('OK', {}, 200))).toBe(once);
    expect(once.onWay.get(7)).toEqual({ at: 100, recheck: true, leaves: true });
  });

  it('합격은 응답이 올 때까지, 자동 판정의 정정은 처음부터 남은 수에서 빼지 않는다', () => {
    expect(after(sent('OK')).onWay.get(7)?.leaves).toBe(false);
    const automatic = after(sent('NG', { verdict: 'OK' }), stored({ decision: 'NG' }));
    expect(automatic.events).toEqual([]);
  });

  it('되돌리면 재검 수가 실제로 달라진 만큼만 바뀐다', () => {
    const undone = (from: Partial<InspectionRow>, to: Partial<InspectionRow>) =>
      after(sent('OK'), stored(from), {
        type: 'undone',
        row: row({ decisionRevision: 1, ...from }),
        restored: row({ decisionRevision: 2, ...to }),
        sentAt: 300,
        at: 400,
        sorting: false,
      });
    // 확정한 판정을 되돌리면 재검이 한 장 는다
    const again = undone({ decision: 'NG' }, {});
    expect(again.saved.size).toBe(0);
    expect(again.events.at(-1)).toEqual({ at: 400, delta: 1 });
    // 두 번째 확인을 기다리던 합격은 되돌리기 전에도 재검이었다
    expect(undone({ decision: 'REVIEW' }, {}).events).toEqual([{ at: 100, delta: 0 }]);
    // 되돌려 자동 불합격이 되면 한 장 준다. 요약에 이미 들어 있을 수 있어 보낸 시각을 쓴다
    expect(undone({ decision: 'REVIEW' }, { verdict: 'NG' }).events.at(-1)).toEqual({
      at: 300,
      delta: -1,
    });
  });

  it('다른 곳에서 바뀐 사진은 이 화면의 기록을 버리고, 바뀐 것이 없으면 그대로다', () => {
    const marks = after(sent('NG'), stored({ decision: 'NG' }));
    expect(decisionMarks(marks, { type: 'listed', rows: [row({ decisionRevision: 1 })] })).toBe(
      marks,
    );
    expect(
      decisionMarks(marks, { type: 'listed', rows: [row({ decisionRevision: 2 })] }).saved.size,
    ).toBe(0);
  });

  it('두 번째 사람이 동의하면 기록 번호가 같아도 목록의 판정을 보인다', () => {
    const waiting = row({ decision: 'REVIEW', decisionRevision: 1 });
    const agreed = row({ decision: 'OK', decisionRevision: 1 });
    expect(latestRow(agreed, new Map([[7, waiting]]))).toBe(agreed);
    expect(latestRow(row(), new Map([[7, waiting]])).decision).toBe('REVIEW');
  });
});

describe('남은 확인 수', () => {
  const base = {
    loaded: 40,
    hasMore: true,
    serverCount: 200,
    summaryAt: 1000,
    sending: [],
    events: [],
  };

  it('목록을 다 읽었으면 읽은 대기 행 수가 남은 수다', () => {
    expect(remainingReview({ ...base, hasMore: false, loaded: 3 })).toBe(3);
  });

  it('읽지 않은 쪽이 있으면 서버가 센 수를 고치지 않고 보인다', () => {
    expect(remainingReview(base)).toBe(200);
  });

  it('보낸 확정은 서버 응답 전부터 남은 수에서 빠진다', () => {
    expect(remainingReview({ ...base, sending: [1100, 1200, 1300, 1400, 1500] })).toBe(195);
  });

  it('요약을 받은 뒤의 확정만 더 빼고, 요약에 이미 들어간 확정은 두 번 빼지 않는다', () => {
    const events = [
      { at: 900, delta: -1 },
      { at: 1100, delta: -1 },
      { at: 1200, delta: -1 },
      { at: 1300, delta: 1 },
    ];
    expect(remainingReview({ ...base, events })).toBe(199);
  });

  it('읽은 대기 행보다 작게 보이지 않는다', () => {
    expect(remainingReview({ ...base, serverCount: 10, sending: [1100, 1200] })).toBe(40);
  });
});

describe('거절된 확정의 문장', () => {
  it('이어받은 판정이 바뀌면 다른 곳에서 확정한 것으로 단정하지 않는다', () => {
    const conflict = new ApiError('revision_conflict', '최신 검사 결과를 다시 확인하십시오.');
    const copy = row({ decision: 'OK', decisionRevision: 1, decisionSourceRun: 'original' });
    expect(decisionError(conflict, copy)).toContain('이어받은 판정이 바뀌어 기록하지 않았습니다.');
    expect(decisionError(conflict, recorded)).toContain('다른 곳에서 먼저 확정되거나 되돌려져');
  });

  it('다른 사람이 맡은 사진은 풀리는 때와 넘겨받는 곳을 말한다', () => {
    const text = decisionError(new ApiError('claimed', '다른 사람이 검토 중입니다.'));
    expect(text).toContain('다른 사람이 맡아 확인하는 사진입니다.');
    expect(text).toContain('프로젝트 설정의 맡은 확인에서 넘겨받을 수 있습니다.');
  });

  it('모르는 거절은 서버의 문장을 그대로 보인다', () => {
    expect(decisionError(new ApiError('other', '서버 문장'))).toBe('서버 문장');
  });
});
