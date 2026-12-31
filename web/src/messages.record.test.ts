import { describe, expect, it } from 'vitest';
import type { EvaluationFilesNotice } from './api/types';
import { record } from './messages.record';

describe('학습할 때와 달라진 사진', () => {
  it('재배정한 사진은 이름표를 바꾼 장수와 분리한다', () => {
    const change = { added: 160, removed: 0, edited: 38, splitOnlyCount: 38, count: 198 };
    expect(record.changed(change)).toBe(
      '그 뒤 사진 198장이 바뀌었습니다(추가 160장 · 학습·평가 배정만 변경 38장). 다음 학습부터 반영됩니다.',
    );
    expect(record.changedSince({ ...change, splitOnlyCount: 37 })).toBe(
      '학습 후 사진 198장이 바뀌었습니다(추가 160장 · 이름표나 파일 변경 1장 · 학습·평가 배정만 변경 37장).',
    );
    const only = { ...change, added: 0, count: 38 };
    expect(record.changed(only)).toBe(
      '그 뒤 사진 38장의 학습·평가 배정만 바뀌었습니다. 다음 학습부터 반영됩니다.',
    );
    expect(record.duringTrainingCount(only)).toContain(
      '사진 38장의 학습·평가 배정만 바뀌었습니다.',
    );
  });
  it('학습 자료 해시만 있으면 바뀐 항목을 추측하지 않는다', () => {
    const only = { added: 0, removed: 0, edited: 3, splitOnlyCount: null, count: 3 };
    expect(record.changedSince(only)).toBe('학습 후 사진 3장의 학습 자료가 바뀌었습니다.');
    expect(record.changedSince({ ...only, added: 1, count: 4 })).toBe(
      '학습 후 사진 4장이 바뀌었습니다(추가 1장 · 학습 자료 변경 3장).',
    );
  });
  it.each([
    [730, 0, 0, '사진 730장이 추가되었습니다.'],
    [0, 1, 0, '사진 1장이 삭제되었습니다.'],
    [0, 0, 4, '사진 4장의 이름표나 파일이 바뀌었습니다.'],
    [1, 2, 0, '사진 3장이 바뀌었습니다(추가 1장 · 삭제 2장).'],
    [999, 0, 1, '사진 1,000장이 바뀌었습니다(추가 999장 · 이름표나 파일 변경 1장).'],
    [2, 1, 3, '사진 6장이 바뀌었습니다(추가 2장 · 삭제 1장 · 이름표나 파일 변경 3장).'],
  ] as const)('추가 %i장, 삭제 %i장, 수정 %i장을 구별합니다', (added, removed, edited, text) => {
    const change = { added, removed, edited, count: added + removed + edited };
    expect(record.changedSince(change)).toBe('학습 후 ' + text);
    expect(record.changed(change)).toBe('그 뒤 ' + text + ' 다음 학습부터 반영됩니다.');
    expect(record.duringTrainingCount(change)).toBe(
      '학습 중입니다. 학습을 시작한 뒤 ' +
        (added || removed ? text : '고친 사진 4장은') +
        ' 다음 학습부터 반영됩니다.',
    );
  });
});

describe('현재 기준으로 다시 평가한 수치', () => {
  const said = (metrics: Record<string, number | null>) =>
    record
      .currentEvaluation({
        id: 'e',
        evaluatedAt: '2026-12-29T00:00:00Z',
        evaluated: 1200,
        originalTotal: 1200,
        metrics,
      })
      .split(' · ')
      .slice(2);
  it('양품 이름표가 없는 종류 분류는 놓친 불량 대신 정답 수를 말한다', () => {
    expect(said({ total: 1200, wrong: 3, missed: null, falseRejects: null, review: 5 })).toEqual([
      '시험 사진 1,200장',
      '정답 1,197 / 1,200장',
    ]);
  });
  it('양품과 불량을 가르는 모델은 측정하지 못한 놓친 불량도 미측정으로 말한다', () => {
    const counts = { total: 1200, wrong: 3, goods: 700, defects: 500, review: 5 };
    expect(said({ ...counts, missed: 2 })).toEqual([
      '시험 사진 1,200장',
      '놓친 불량 2장',
      '사람이 확인할 사진 5장',
    ]);
    expect(said({ ...counts, missed: null })[1]).toBe('놓친 불량 미측정');
    expect(said({ total: 1200, wrong: null, missed: null, review: 5 })[1]).toBe('놓친 불량 미측정');
  });
});

/** 저장한 평가가 지금의 모델 파일로 한 것인지 확인되지 않을 때 지정 창과 결과 확인이 함께 쓰는 말 */
const other: EvaluationFilesNotice = { status: 'other', canReevaluate: true };
const say = (facts: Partial<EvaluationFilesNotice>) =>
  record.evaluationFiles({ ...other, ...facts });

describe('모델 파일과 평가', () => {
  it('지금 파일의 결과는 다시 평가로 보고, 그 결과가 자동 합격의 근거는 아니라고 말한다', () => {
    for (const status of ['other', 'unrecorded'] as const) {
      expect(say({ status })).toContain('다시 평가하십시오');
      expect(say({ status })).toContain('다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.');
    }
    expect(say({ status: 'unrecorded' })).toContain('기록이 없습니다');
  });

  it('시험 사진이 없으면 다시 평가를 권하지 않는다', () => {
    expect(say({ canReevaluate: false })).toContain('다시 평가할 시험 사진이 없습니다.');
    expect(say({ canReevaluate: false })).not.toContain('다시 평가하십시오');
  });

  it('지금 파일로 다시 평가했으면 그 기록을 가리킨다', () => {
    const text = say({ reevaluatedAt: '2026-12-25T02:00:00+00:00' });
    expect(text).toMatch(/2026-12-2\d .*다시 평가한 기록에 있습니다/);
    expect(text).not.toContain('다시 평가하십시오');
  });

  it('이전 버전의 모델은 측정이 아니라 처음 시작할 때의 기록이라고 말한다', () => {
    const text = say({ status: 'noted', notedAt: '2026-12-25T01:00:00+00:00' });
    expect(text).toContain('확인할 수 없습니다');
    expect(text).toMatch(/처음 시작한 2026-12-2\d/);
  });
});

it('열지 못한 원본만 자동으로 다시 확인하며 학습 방향이 계속 미확인이면 새 학습을 안내한다', () => {
  const unread = { status: 'unknown', photos: 0, unread: 2 } as const;
  for (const text of [record.orientationTraining(unread), record.trainingHold(unread)]) {
    expect(text).toContain('2장');
    expect(text).toContain('원본을 열지 못한 사진은 서버가 자동으로 다시 확인합니다.');
    expect(text).toContain(
      '이 안내가 계속 남으면 다시 학습하십시오. 이 모델의 자동 합격은 보류됩니다.',
    );
  }
});

it('학습할 수 없는 사람에게는 새 학습을 시키지 않고 누가 하는지 말한다 (R745)', () => {
  for (const learned of [
    { status: 'affected', photos: 12, unread: 0 },
    { status: 'unknown', photos: 0, unread: 2 },
  ] as const) {
    expect(record.orientationTraining(learned)).toContain('다시 학습하십시오.');
    const told = record.orientationTraining(learned, true);
    expect(told).toContain('담당자가 다시 학습해야 합니다. 이 모델의 자동 합격은 보류됩니다.');
    expect(told).not.toContain('하십시오');
  }
});

it('평가 방향이 계속 미확인이면 다시 평가할 수 있는지에 따라 다음 작업을 안내한다', () => {
  const unread = { status: 'unknown', photos: 0, unread: 3 } as const;
  const start =
    '평가 사진 3장의 방향 정보를 확인하지 못해 이 평가의 수치가 검사 성능을 나타내는지 알 수 없습니다. 원본을 열지 못한 사진은 서버가 자동으로 다시 확인합니다. 이 안내가 계속 남으면 ';
  expect(record.orientation({ ...unread, canReevaluate: true })).toBe(
    start + '다시 평가하십시오. 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.',
  );
  expect(record.orientation({ ...unread, canReevaluate: false })).toBe(
    start + '다시 학습하십시오.',
  );
});
