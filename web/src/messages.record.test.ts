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

/** 저장한 평가가 지금의 모델 파일로 한 것인지 확인되지 않을 때 지정 창과 결과 확인이 함께 쓰는 말 */
const other: EvaluationFilesNotice = { status: 'other', canReevaluate: true };
const say = (facts: Partial<EvaluationFilesNotice>) =>
  record.evaluationFiles({ ...other, ...facts });

describe('모델 파일과 평가', () => {
  it('두 단계를 모두 말한다: 지금 파일의 결과는 다시 평가, 자동 합격은 다시 학습', () => {
    for (const status of ['other', 'unrecorded'] as const) {
      expect(say({ status })).toContain('다시 평가하십시오');
      expect(say({ status })).toContain('자동 합격의 근거로 쓰려면 다시 학습하십시오.');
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
