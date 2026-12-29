import { describe, expect, it } from 'vitest';
import { reviewFlow } from '../messages.review';
import { shortcuts } from '../messages.workscreen';
import type { InspectionRow } from '../api/inspection';
import {
  modelOpinion,
  overturned,
  passAsksTwice,
  passConfirmation,
  passNeedsConfirm,
} from './reviewOpinion';
import { previousDecisionLine } from './inspection';

const row = (over: Partial<InspectionRow>): InspectionRow => ({
  id: 1,
  name: 'a.jpg',
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});

describe('합격을 한 번 더 누르는 조건 (첫 확인과 두 사람 확인이 함께 쓴다)', () => {
  const good = { lean: 'good' as const, line: '', hidden: false };
  it('모델이 양품으로 보았고 다른 사유가 없는 사진만 한 번에 받는다', () => {
    expect(passAsksTwice(row({}), good, false)).toBe(false);
    expect(passAsksTwice(undefined, null, false)).toBe(false);
    for (const over of [
      { needsReview: true },
      { rejectedBefore: true },
      { verdict: 'NG' as const },
      { reason: 'legacy_model_inputs' },
      { handoutStop: { code: 'x', message: '내보낼 수 없습니다.' } },
      { decisionSourceRun: 'run', decision: 'NG' },
    ])
      expect(passAsksTwice(row(over), good, false)).toBe(true);
    expect(passAsksTwice(row({}), good, true)).toBe(true);
    expect(passAsksTwice(row({}), { ...good, lean: 'defect' }, false)).toBe(true);
    expect(passAsksTwice(row({}), { ...good, lean: 'unknown' }, false)).toBe(true);
  });
  it('앞선 불합격만 사유이면 그 사실을 말하고, 화면의 단추 이름과 키를 쓴다', () => {
    const text = passConfirmation(row({ rejectedBefore: true }), good, false, null, {
      label: '판정에 동의',
    });
    expect(text).toMatch(/^이 사진은 앞서 불합격으로 판정된 적이 있습니다[.]/);
    expect(text).toContain('Enter 키를 누르거나 ‘판정에 동의’ 단추를 한 번 더 누르십시오.');
  });
});

describe('합격을 한 번 더 확인하는 사유', () => {
  const held = row({ needsReview: true, reason: 'low_confidence', reasonCode: 'changed_evidence' });
  it.each([
    [{ returnedForDisagreement: true }, '이 사진에 사람들의 의견이 갈려 다시 확인해야 합니다.'],
    [{ returnedFor: 'source_decision_changed' }, '원래 검사에서 판정이 바뀌었거나 취소되었습니다.'],
    [{ returnedFor: 'conflicting_decisions' }, '같은 사진에 사람이 내린 판정이 서로 다릅니다.'],
    [
      { returnedFor: 'settlement_open' },
      '이견 정리(양품)를 저장했습니다. 불량 의견이 남아 있어 아직 합격이 아닙니다.',
    ],
    [{ returnedFor: 'region_defect' }, '사람이 이 사진의 영역을 불량으로 확인했습니다.'],
    [
      { returnedFor: 'deleted_inspection_reject' },
      '기록이 바뀐 검사나 삭제한 검사에서 사람이 같은 사진을 불합격으로 판정했습니다.',
    ],
    [
      { returnedFor: 'record_unmatched', decisionRevision: 3 },
      '판정 기록을 확인할 수 없어 합격으로 두지 않습니다.',
    ],
    [
      { returnedFor: 'source_decision_waiting' },
      '앞선 검사의 판정이 아직 두 사람 확인을 기다리고 있어 이어받지 않았습니다.',
    ],
    [{}, '판정 근거가 바뀐 사진입니다.'],
    [{ decisionRevision: 4 }, '확정이 취소되어 판정 근거를 다시 확인해야 합니다.'],
    [{ reasonCode: 'legacy_model_inputs' }, '학습 또는 평가 사진을 온전히 읽지 못해'],
    [{ reasonCode: 'new_hold', reasonMessage: '다시 비교하십시오.' }, '다시 비교하십시오.'],
  ] satisfies [Partial<InspectionRow>, string][])('서버가 보낸 현재 사유 %s', (fields, reason) => {
    const photo = { ...held, ...fields };
    const text = passConfirmation(photo, null, false, null);
    expect(text.startsWith(reason)).toBe(true);
    expect(text).toContain(
      '양품이 확실할 때만 Enter 키를 누르거나 ‘합격으로 확정’ 단추를 한 번 더 누르십시오.',
    );
    if (!photo.returnedForDisagreement) {
      expect(previousDecisionLine(photo, 'row', false)).toContain(reason);
      expect(previousDecisionLine(photo, 'body', false)).toContain(reason);
    }
  });

  it('사유가 빠진 기록에 처음 재검한 이유나 과거 검사 이력을 덧붙이지 않는다', () => {
    const photo = {
      ...held,
      reasonCode: 'low_confidence',
      reasonMessage: '처음 재검한 사유',
      previousDecision: { sourceRun: 'run', decision: 'OK' },
    };
    expect(previousDecisionLine(photo, 'body', false)).toBeNull();
    const text = passConfirmation(photo, null, false, null);
    expect(text).toContain('사유를 확인할 수 없습니다.');
    expect(text).not.toMatch(/처음 재검|이전 검사|근거가 바뀐/);
  });

  it('이전 불합격과 양품 이름표 변경, 확인 불가, 모델 판단 없음과 재검 구간을 구분한다', () => {
    const reject = row({ decisionSourceRun: 'run', decision: 'NG' });
    expect(passConfirmation(reject, null, false, null)).toContain('이전 검사에서 사람이 불합격');
    const photo = row({});
    expect(passConfirmation(photo, null, true, '양품')).toContain('양품 이름표가 바뀐');
    expect(passConfirmation(photo, null, true, null)).toContain('양품 이름표를 확인할 수 없');
    const unknown = modelOpinion(photo, 'anomaly', null);
    expect(passConfirmation(photo, unknown, false, null)).toContain('모델이 판정하지 못한');
    const band = row({ reason: 'low_confidence', score: 0.4, threshold: 0.3, failThreshold: 0.5 });
    expect(passConfirmation(band, modelOpinion(band, 'anomaly', null), false, null)).toContain(
      '합격 후보에 들지 않아 사람이 판정합니다.',
    );
    const defect = row({ verdict: 'NG' });
    expect(passConfirmation(defect, modelOpinion(defect, 'location', null), false, null)).toContain(
      '모델 판단과 다르게 합격으로 확정합니다.',
    );
  });
});

describe('모델 판단과 합격 확정의 안전 규칙', () => {
  it('양품/불량 분류: 예측한 이름표와 확신도를 말하고, 불량 쪽이면 합격에 한 번 더 누르기가 필요하다', () => {
    const defect = modelOpinion(row({ prediction: '불량', confidence: 0.92 }), 'goodbad', '양품');
    expect(defect.lean).toBe('defect');
    expect(defect.line).toBe('불량 · 확신도 92%');
    expect(passNeedsConfirm(defect)).toBe(true);
    const good = modelOpinion(row({ prediction: '양품', confidence: 0.64 }), 'goodbad', '양품');
    expect(good.lean).toBe('good');
    expect(passNeedsConfirm(good)).toBe(false);
  });

  it('0과 1에 아주 가까운 확신도도 끝값과 구분한다', () => {
    const score = (confidence: number) =>
      modelOpinion(row({ prediction: '양품', confidence }), 'goodbad', '양품').line;
    expect(score(0.999999)).toBe('양품 · 확신도 99.99% 초과');
    expect(score(0.000001)).toBe('양품 · 확신도 0.01% 미만');
    expect(score(1)).toBe('양품 · 확신도 100%');
  });

  it('양품 확신도 99.86%로 보류된 사진을 100%로 보이지 않는다', () => {
    const review = modelOpinion(
      row({ prediction: '양품', confidence: 0.9986, reason: 'low_confidence' }),
      'goodbad',
      '양품',
    );
    expect(review.line).toBe('양품 · 확신도 99.86%');
  });

  it('이상 영역: 점수와 불합격 기준으로 판단을 읽는다', () => {
    const o = modelOpinion(row({ score: 0.41, threshold: 0.35 }), 'anomaly', null);
    expect(o.lean).toBe('defect');
    expect(o.line).toContain('0.410');
    expect(o.line).toContain('0.350');
    expect(modelOpinion(row({ score: 0.1, threshold: 0.35 }), 'anomaly', null).lean).toBe('good');
  });

  it('이상 점수가 두 경계 사이이면 불량이라고 단언하지 않으며 합격은 재확인한다', () => {
    const opinion = (score: number, failThreshold: number | null = 0.959) =>
      modelOpinion(
        row({ score, threshold: 0.892, passThreshold: 0.892, failThreshold }),
        'anomaly',
        null,
      );
    expect(opinion(0.891).lean).toBe('good');
    expect(opinion(0.892).lean).toBe('unknown');
    expect(opinion(0.894).line).toContain('재검 구간');
    expect(passNeedsConfirm(opinion(0.894))).toBe(true);
    expect(opinion(0.959).line).toContain('불합격 기준 0.9590 이상');
    expect(opinion(0.959).lean).toBe('defect');
    expect(opinion(0.89198, null).line).toContain('0.89198');
    expect(opinion(0.89199999991, null).line).toContain('0.89199999991');
    const full = row({
      score: 0.8834092020988464,
      threshold: 0.8859336376190186,
      failThreshold: 0.9500728249549866,
    });
    expect(modelOpinion(full, 'anomaly', null).exactLine).toContain('0.8859336376190186 미만');
    expect(modelOpinion(full, 'anomaly', null).exactLine).toContain('0.8834092020988464');
    const sample = row({ ...full, fieldAssignment: { stream: 'audit', percent: 100 } });
    expect(modelOpinion(sample, 'anomaly', null).exactLine).toBeUndefined();
    expect(opinion(0.99, null).lean).toBe('unknown');
    expect(passNeedsConfirm(opinion(0.99, null))).toBe(true);
    expect(opinion(0.99, null).line).toContain('합격 후보 기준 0.8920 이상');
    expect(opinion(0.99, null).line).not.toContain('자동 불합격 기준이 없어');
    // 도움말은 코드의 규칙(passNeedsConfirm 등)과 같은 말을 한다: 양품 판단은 한 번, 나머지는 안내 뒤 한 번 더
    expect(reviewFlow.keys(true)).toContain('모델이 양품으로 본 사진은 한 번');
    expect(reviewFlow.keys(true)).toContain('0.4초');
    expect(reviewFlow.keys(true)).toContain('O 모델 표시 숨기기·복원');
    expect(reviewFlow.keys(false)).not.toContain('O 모델 표시 숨기기·복원');
    expect(reviewFlow.keys(false)).toContain('안내가 뜬 뒤 Enter로 한 번 더');
    expect(shortcuts.reviewBinary(true).find(([key]) => key === 'P')?.[1]).toContain(
      '안내가 뜬 뒤 Enter로 한 번 더',
    );
  });

  it('검출·분할: 찾은 박스·영역 수로 판단한다', () => {
    expect(modelOpinion(row({ boxes: [] }), 'location', null).lean).toBe('good');
    const seg = modelOpinion(
      row({ regions: [{ cls: 'x', x: 0, y: 0, w: 1, h: 1, confidence: 0.9 }] }),
      'segmentation',
      null,
    );
    expect(seg.lean).toBe('defect');
    expect(seg.line).toBe('불량 · 불량 영역 1곳');
  });

  it('처리하지 못한 사진은 판단이 없고 합격에 한 번 더 누르기가 필요하다', () => {
    const o = modelOpinion(
      row({ reason: 'processing_failed', prediction: '양품', confidence: 0.9 }),
      'goodbad',
      '양품',
    );
    expect(o.lean).toBe('unknown');
    expect(passNeedsConfirm(o)).toBe(true);
  });

  it('무작위 표본은 모델 판단을 숨기고 단추 동작을 다른 사진과 같게 둔다', () => {
    const o = modelOpinion(
      row({ prediction: '불량', confidence: 0.9, fieldAssignment: { stream: 'audit' } }),
      'goodbad',
      '양품',
    );
    expect(o.hidden).toBe(true);
    expect(o.line).not.toContain('불량 ·');
    expect(passNeedsConfirm(o)).toBe(false);
    expect(overturned(o, 'OK')).toBe(false);
  });

  it('이어받은 불합격을 바꾸는 행은 사람이 정한 값을 기준으로 한다', () => {
    const o = modelOpinion(
      row({
        verdict: 'REVIEW',
        decision: 'NG',
        decisionSourceRun: 'old',
        prediction: '양품',
        confidence: 0.9,
      }),
      'goodbad',
      '양품',
    );
    expect(o.lean).toBe('defect');
    expect(passNeedsConfirm(o)).toBe(true);
  });

  it('모델 판단과 다른 확정만 뒤집은 것으로 본다', () => {
    const defect = modelOpinion(row({ prediction: '불량', confidence: 0.9 }), 'goodbad', '양품');
    expect(overturned(defect, 'OK')).toBe(true);
    expect(overturned(defect, 'NG')).toBe(false);
    expect(overturned(defect, null)).toBe(false);
  });
});
