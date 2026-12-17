import { describe, expect, it } from 'vitest';
import { reviewFlow } from '../messages.review';
import { shortcuts } from '../messages.workscreen';
import type { InspectionRow } from '../api/inspection';
import { modelOpinion, overturned, passNeedsConfirm } from './reviewOpinion';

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
    expect(reviewFlow.keys(true)).toContain('추가 확인 안내');
    expect(reviewFlow.keys(true)).toContain('O 찾은 영역 표시');
    expect(reviewFlow.keys(false)).not.toContain('O 찾은 영역 표시');
    expect(reviewFlow.keys(false)).toContain('추가 확인 안내');
    expect(shortcuts.reviewBinary(true).find(([key]) => key === 'P')?.[1]).toContain(
      '사진을 다시 보고',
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
