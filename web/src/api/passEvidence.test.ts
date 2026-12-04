import { describe, expect, it } from 'vitest';
import { passEvidenceFromOperating, passEvidenceFromPolicy } from './passEvidence';

/** backend/api/v2/classification_gate.policy가 돌려주는 모양 (검증 불량 12묶음을 모두 막음) */
const classification = {
  split: 'val',
  source: 'training_crossfit',
  reason: 'miss_bound_exceeded',
  reviewAllNormal: true,
  selectedThreshold: 0.83,
  effectiveThreshold: 0.83,
  missRateTarget: 0.05,
  independentDefects: 12,
  independentMisses: 0,
  missRateUpper95: 0.22092219194555585,
  additionalZeroMissDefectsNeeded: 47,
  validationRanking: [],
  validationReviewRanking: [
    { fraction: 0.05, reviewed: 7, total: 121, defectsFound: 1, totalDefects: 1, defectShare: 1 },
    { fraction: 0.1, reviewed: 13, total: 121, defectsFound: 1, totalDefects: 1, defectShare: 1 },
    { fraction: 0.25, reviewed: 31, total: 121, defectsFound: 1, totalDefects: 1, defectShare: 1 },
    { fraction: 0.5, reviewed: 61, total: 121, defectsFound: 1, totalDefects: 1, defectShare: 1 },
  ],
  autoOkOverride: null,
  limitation: '…',
};

describe('자동 합격 근거: 서버 정책 → 화면', () => {
  it('분류의 위험 상한 정책을 그대로 옮긴다', () => {
    const e = passEvidenceFromPolicy(classification, 'job_1');
    expect(e).toMatchObject({
      modelId: 'job_1',
      threshold: 0.83,
      reason: 'miss_bound_exceeded',
      override: null,
      missRateTarget: 0.05,
      defects: 12,
      misses: 0,
      needed: 47,
      onlyGood: false,
    });
    expect(e?.upper95).toBeCloseTo(0.2209, 4);
    expect(e?.reviewRanking.map((r) => r.reviewed)).toEqual([7, 13, 31, 61]);
  });

  it('이상 영역 3판은 threshold를 합격 기준으로, modelId는 결과의 값을 쓴다', () => {
    const e = passEvidenceFromPolicy({
      modelId: 'job_9',
      policyVersion: 3,
      threshold: 0.41,
      passThreshold: 0.41,
      reason: null,
      missRateTarget: 0.05,
      independentDefects: 60,
      independentMisses: 0,
      missRateUpper95: 0.0487,
      additionalZeroMissDefectsNeeded: 0,
      targetReviewShare: 0.1,
    });
    expect(e).toMatchObject({ modelId: 'job_9', threshold: 0.41, reason: null, needed: 0 });
    expect(e?.targetReviewShare).toBe(0.1);
  });

  it('양품만으로 정한 이상 영역은 불량 검증이 없다고 표시한다', () => {
    const e = passEvidenceFromPolicy({
      policyVersion: 2,
      reason: null,
      onlyGoodCalibration: true,
      defectsVerified: false,
      threshold: 0.5,
      targetReviewShare: 0.1,
    });
    expect(e?.onlyGood).toBe(true);
    expect(e?.defects).toBeNull();
    expect(e?.upper95).toBeNull();
  });

  it('위험 상한이 없는 이전 정책과 빈 값은 근거를 만들지 않는다', () => {
    expect(
      passEvidenceFromPolicy({ reason: 'independent_defect_missed', threshold: 0.4 }),
    ).toBeNull();
    expect(passEvidenceFromPolicy(null)).toBeNull();
    expect(passEvidenceFromPolicy(undefined)).toBeNull();
  });

  it('허용 기록은 켠 것만, 순위의 잘못된 행은 버린다', () => {
    const e = passEvidenceFromPolicy({
      ...classification,
      autoOkOverride: {
        enabled: true,
        actor: 'kim',
        at: 1_796_000_000,
        reason: 'miss_bound_exceeded',
      },
      validationReviewRanking: [{ fraction: 0.1 }, ...classification.validationReviewRanking],
    });
    expect(e?.override).toEqual({ actor: 'kim', at: 1_796_000_000 });
    expect(e?.reviewRanking).toHaveLength(4);
    expect(
      passEvidenceFromPolicy({
        ...classification,
        autoOkOverride: { enabled: false, actor: 'kim' },
      })?.override,
    ).toBeNull();
  });
});

describe('결과의 운영 근거(operatingEvidence)', () => {
  const base = {
    modelId: 'm1',
    missRateTarget: 0.05,
    independentDefects: 7,
    independentMisses: 1,
    caught: 6,
    missRateUpper95: 0.5207,
    additionalZeroMissDefectsNeeded: 86,
    threshold: 0.9,
    validationReviewRanking: [
      { fraction: 0.1, reviewed: 4, total: 34, defectsFound: 2, totalDefects: 2 },
    ],
  };
  it('held는 사유와 숫자를 그대로 옮긴다', () => {
    const e = passEvidenceFromOperating({
      ...base,
      status: 'held',
      reason: 'miss_bound_exceeded',
    });
    expect(e?.reason).toBe('miss_bound_exceeded');
    expect(e?.defects).toBe(7);
    expect(e?.misses).toBe(1);
    expect(e?.needed).toBe(86);
    expect(e?.reviewRanking).toHaveLength(1);
  });
  it('open은 사유가 없고, 담당자 허용은 사유와 허용 기록을 함께 남긴다', () => {
    expect(passEvidenceFromOperating({ ...base, status: 'open', reason: null })?.reason).toBeNull();
    const released = passEvidenceFromOperating({
      ...base,
      status: 'open',
      reason: 'miss_bound_exceeded',
      autoOkOverride: { enabled: true, actor: 'kim', at: 1764600000 },
    });
    expect(released?.override?.actor).toBe('kim');
    expect(released?.reason).toBe('miss_bound_exceeded');
  });
  it('no_evidence는 근거가 없다 (짐작하지 않는다). 양품만으로 정한 모델은 불량 검증 없음이다', () => {
    expect(
      passEvidenceFromOperating({
        modelId: 'm',
        status: 'no_evidence',
        reason: null,
        missRateTarget: 0.05,
      }),
    ).toBeNull();
    const good = passEvidenceFromOperating({
      modelId: 'm',
      status: 'no_evidence',
      reason: 'no_independent_defect_check',
      missRateTarget: 0.05,
      onlyGoodCalibration: true,
      targetReviewShare: 0.1,
    });
    expect(good?.onlyGood).toBe(true);
    expect(good?.targetReviewShare).toBe(0.1);
  });
});

describe('현장 근거 (operatingEvidence의 fieldEvidence·validation·verified·closedAgainReason)', () => {
  const field = {
    caught: 3,
    missed: 1,
    confirmedGood: 40,
    approximateUnits: true,
    auditBundles: 12,
    auditCaught: 2,
    auditEligibleCaught: 2,
    auditPending: 1,
    auditMissed: 1,
    auditGood: 8,
    auditUpper95: 0.9,
    unsampledConfirmations: 2,
    unsampledGood: 2,
    unsampledDefects: 0,
    observedPassMiss: true,
    lastChange: '2026-12-03T05:00:00+00:00',
  };
  it('검증과 현장을 나눠 옮기고, 합친 수는 defects·misses에 그대로 둔다', () => {
    const e = passEvidenceFromOperating({
      modelId: 'm',
      status: 'held',
      reason: 'miss_bound_exceeded',
      missRateTarget: 0.05,
      independentDefects: 16,
      independentMisses: 1,
      validationDefects: 12,
      validationMisses: 0,
      fieldEvidence: field,
      verified: false,
      closedAgainReason: 'field_pass_miss',
    });
    expect(e?.defects).toBe(16);
    expect(e?.validation).toEqual({ defects: 12, misses: 0 });
    expect(e?.field?.caught).toBe(3);
    expect(e?.field?.auditMissed).toBe(1);
    expect(e?.field?.lastChange).toBe('2026-12-03T05:00:00+00:00');
    expect(e?.verified).toBe(false);
    expect(e?.closedAgainReason).toBe('field_pass_miss');
  });
  it('프로젝트 상세의 정책은 fieldConfig에서 검증 몫을 읽는다', () => {
    const e = passEvidenceFromPolicy({
      ...classification,
      fieldConfig: { validationDefects: 12, validationMisses: 0 },
      fieldEvidence: field,
      verified: false,
      closedAgainReason: null,
    });
    expect(e?.validation).toEqual({ defects: 12, misses: 0 });
    expect(e?.field?.confirmedGood).toBe(40);
    expect(e?.closedAgainReason).toBeNull();
  });
  it('이전 서버(필드 없음)는 현장 값을 만들지 않는다', () => {
    const e = passEvidenceFromPolicy(classification);
    expect(e && 'field' in e).toBe(false);
    expect(e && 'verified' in e).toBe(false);
  });
});
