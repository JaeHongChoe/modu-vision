import { describe, expect, it } from 'vitest';
import { detectionJudgment } from '../api/http/detectionMapping';
import { judgmentFromServer } from '../api/http/mapping';
import { heldReason } from './heldReason';

const photo = { id: 'judged', file: 'a.png', url: 'blob:x' };
const HELD = '자동 합격이 보류되어 재검으로 판정했습니다.';
const REGION = '검사 영역이 바뀐 뒤 운영 모델을 다시 평가하지 않아 자동 합격을 보류했습니다.';

describe('자동 합격이 보류된 단일 사진', () => {
  it('판정 문장이 이미 말하는 이유와 모르는 이유는 더하지 않는다', () => {
    expect(heldReason('pass_candidate_held')).toBe('');
    expect(heldReason('low_confidence')).toBe('');
    expect(heldReason(null)).toBe('');
    expect(heldReason('new_code')).toBe('');
    expect(heldReason('inspection_region_changed')).toBe(REGION);
  });

  it('분류는 양품으로 본 것과 보류를 함께 말하고 확신도 탓으로 돌리지 않는다', () => {
    const judge = (reason: string, heldModelGood: boolean) =>
      judgmentFromServer(
        {
          modelId: 'm',
          name: 'a.png',
          prediction: '양품',
          confidence: 0.99,
          verdict: 'REVIEW',
          reason,
          heldModelGood,
        },
        photo,
        null,
      ).reason;
    expect(judge('pass_candidate_held', true)).toContain("'양품'");
    expect(judge('pass_candidate_held', true)).toContain(HELD);
    expect(judge('inspection_region_changed', true)).toContain(`${HELD} `);
    expect(judge('inspection_region_changed', true)).toContain(REGION);
    expect(judge('normal_label_required', false)).toContain('양품 이름표가 정해지지 않아');
    for (const [reason, held] of [
      ['pass_candidate_held', true],
      ['normal_label_required', false],
    ] as const)
      expect(judge(reason, held)).not.toContain('기준 미만');
    expect(judge('low_confidence', false)).toContain('기준 미만');
  });

  it('검출은 불량 후보가 없다는 것과 보류를 함께 말한다', () => {
    const judge = (reason: string) =>
      detectionJudgment(
        {
          name: 'a.png',
          width: 9,
          height: 9,
          boxes: [],
          verdict: 'REVIEW',
          reason,
          heldModelGood: true,
        },
        photo,
        1,
      ).reason;
    expect(judge('pass_candidate_held')).toContain('불량 후보를 찾지 못했습니다.');
    expect(judge('pass_candidate_held')).toContain(HELD);
    expect(judge('trial_run')).toContain('비운영 검사입니다.');
  });
});
