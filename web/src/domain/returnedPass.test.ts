import { describe, expect, it } from 'vitest';
import type { InspectionRow } from '../api/inspection';
import { reviewFlow } from '../messages.review';
import { returnedCause, returnedWithoutCause } from './returnedPass';

const passed = (over: Partial<InspectionRow> = {}): InspectionRow => ({
  id: 1,
  name: '1.png',
  verdict: 'REVIEW',
  decision: 'REVIEW',
  recordedVerdict: 'OK',
  reviewer: 'a',
  reviewedAt: null,
  decisionRevision: 1,
  ...over,
});
const stop = (code: string, message: string) => passed({ handoutStop: { code, message } });

describe('재검으로 돌아온 합격의 사유', () => {
  it.each([
    ['normal_label_changed', '판정한 뒤 양품 이름표가 바뀌었습니다.'],
    ['model_files_changed', '판정한 뒤 운영 모델의 파일이 바뀌었습니다.'],
    ['conflicting_decisions', '같은 사진에 합격이 아니라는 사람의 판정이 있습니다.'],
    ['drift_hold', '사진이 들어온 뒤 변화 감지로 자동 합격을 보류했습니다.'],
  ])('서버가 준 사유를 그대로 말한다 (%s)', (code, message) => {
    const row = stop(code, message);
    expect(returnedCause(row)).toBe(message.slice(0, -1));
    expect(returnedWithoutCause(row)).toBe(false);
    const line = reviewFlow.decidedLine('재검', '이민수', '14:05', 'other', returnedCause(row));
    expect(line).toBe(`합격 의견을 냈습니다 · ${message.slice(0, -1)} · 이민수 · 14:05`);
  });

  it('할 일이 이어지는 긴 문장에서는 사유를 말하는 첫 문장만 쓴다', () => {
    const row = stop('record_unmatched', '판정 기록을 확인할 수 없습니다. 다시 판정하십시오.');
    expect(returnedCause(row)).toBe('판정 기록을 확인할 수 없습니다');
  });

  it('기록에 사유가 없으면 없다고 말한다', () => {
    expect(returnedCause(passed())).toBeNull();
    expect(returnedWithoutCause(passed())).toBe(true);
    expect(returnedWithoutCause(passed({ decision: null }))).toBe(true);
    expect(reviewFlow.decidedLine('재검', null, null, 'other', null)).toBe(
      '합격 의견을 냈습니다 · 재검이 된 사유가 기록에 없습니다',
    );
  });

  it('두 사람 확인을 기다리는 합격과 합격이 아니었던 사진에는 말하지 않는다', () => {
    expect(returnedWithoutCause(passed({ secondCheck: 'pending' }))).toBe(false);
    expect(returnedWithoutCause(passed({ recordedVerdict: null, decision: null }))).toBe(false);
  });
});
