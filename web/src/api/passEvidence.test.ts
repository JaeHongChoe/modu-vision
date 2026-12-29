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
  it('검증 때 따로 확인한 불량 수만 있으면 놓침을 0으로 채우지 않는다', () => {
    const expected = { defects: 4, misses: null };
    expect(
      passEvidenceFromPolicy({ ...classification, fieldConfig: { validationDefects: 4 } })
        ?.validation,
    ).toEqual(expected);
    expect(passEvidenceFromOperating({ status: 'held', validationDefects: 4 })?.validation).toEqual(
      expected,
    );
  });
  it('담당자가 확인한 저장 평가와 현장 근거 두 판을 그대로 보냅니다', () => {
    const criterion = { rule: 'held', ruleRevision: 0, approvalRevision: '"confirmed"' };
    const saved = passEvidenceFromPolicy({
      ...classification,
      passCriterion: criterion,
      releaseRevision: '"release-reviewed"',
    });
    expect(saved?.passCriterion).toMatchObject(criterion);
    expect(saved?.releaseRevision).toBe('"release-reviewed"');
    expect(
      passEvidenceFromPolicy({ ...classification, passCriterion: { rule: 'held' } })?.passCriterion,
    ).not.toHaveProperty('approvalRevision');
  });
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
    const verified = passEvidenceFromOperating({
      ...base,
      status: 'open',
      reason: null,
      verified: true,
      fieldEvidence: { caught: 120, missed: 0 },
      independentDefects: 120,
      independentMisses: 0,
      additionalZeroMissDefectsNeeded: 0,
      missRateUpper95: 0.04042782559026982,
    });
    expect(verified?.verified).toBe(true);
    expect(verified?.incompleteOpenPolicy).toBeUndefined();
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
  it('프로젝트 상세에 남은 표본 묶음과 추첨 당시의 기한을 구분하고 잘못된 값은 미확인으로 둔다', () => {
    const read = (auditPending: unknown, pendingDeadline: unknown) =>
      passEvidenceFromPolicy(
        { ...classification, fieldEvidence: { ...field, auditPending, pendingDeadline } },
        'm',
      )?.field;
    expect(read(0, null)).toMatchObject({
      auditPending: 0,
      auditPendingKnown: true,
      pendingDeadline: null,
    });
    expect(read(2, 1_800_000_000.25)).toMatchObject({
      auditPending: 2,
      auditPendingKnown: true,
      pendingDeadline: 1_800_000_000.25,
    });
    for (const [count, deadline] of [
      [-1, NaN],
      [0.5, 1e100],
      [undefined, '1'],
      [null, -4],
    ]) {
      expect(read(count, deadline)).toMatchObject({
        auditPendingKnown: false,
        pendingDeadline: null,
      });
    }
  });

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

describe('운영 모델을 다시 지정한 뒤 들어온 부품', () => {
  const fresh = {
    since: 100,
    confirmedGood: 1,
    caught: 1,
    missed: 0,
    missRateUpper95: 0.9693877551,
    additionalZeroMissDefectsNeeded: 96,
  };
  const policy = {
    ...classification,
    reason: 'unmeasured_pass_miss',
    independentDefects: 0,
    reentryEvidence: fresh,
  };
  it('결과와 프로젝트 모두 먼저 들어온 사진 때문에 집계 전인 새 부품 수를 구분합니다', () => {
    for (const e of [passEvidenceFromOperating(policy), passEvidenceFromPolicy(policy)]) {
      expect(e?.reentry).toEqual(fresh);
      expect(e?.defects).toBe(0);
      expect(e?.reason).toBe('unmeasured_pass_miss');
    }
  });
  it('기록이 불완전하면 재지정 후 놓침이 0이라는 근거를 만들지 않습니다', () => {
    for (const entry of [
      null,
      { ...fresh, missed: null },
      { ...fresh, caught: -1 },
      { ...fresh, confirmedGood: 0.5 },
    ]) {
      expect(
        passEvidenceFromOperating({ ...policy, reentryEvidence: entry })?.reentry,
      ).toBeUndefined();
    }
  });
});

describe('운영 모델 재지정 뒤 새 근거', () => {
  const reentryEvidence = {
    since: 1_730_000_000,
    caught: 2,
    missed: 0,
    confirmedGood: 1,
    additionalZeroMissDefectsNeeded: 95,
    missRateUpper95: 0.96,
  };
  const policy = {
    ...classification,
    reason: 'redesignation_confirmation_required',
    reentryEvidence,
  };
  it('누적 결과와 재지정 이후에 새로 확인한 묶음을 나누어 읽는다', () => {
    const e = passEvidenceFromPolicy(policy);
    expect(e?.defects).toBe(12);
    expect(e?.reentry).toEqual(reentryEvidence);
    expect(passEvidenceFromOperating(policy)?.reentry).toEqual(reentryEvidence);
    expect(
      passEvidenceFromPolicy({
        ...policy,
        reentryEvidence: { ...reentryEvidence, caught: 0, missRateUpper95: null },
      })?.reentry?.missRateUpper95,
    ).toBeNull();
  });
  it('누락, 음수, 소수인 묶음 수나 잘못된 시각·상한을 0으로 표시하지 않는다', () => {
    for (const bad of [
      { missed: undefined },
      { caught: -1 },
      { confirmedGood: 0.1 },
      { additionalZeroMissDefectsNeeded: undefined },
      { additionalZeroMissDefectsNeeded: -1 },
      { since: Number.NaN },
      { missRateUpper95: 2 },
    ]) {
      const e = passEvidenceFromPolicy({
        ...policy,
        reentryEvidence: { ...reentryEvidence, ...bad },
      });
      expect(e?.reason).toBe(policy.reason);
      expect(e?.reentry).toBeNull();
    }
    // 자동 합격을 열지 않는 버전의 서버는 더 필요한 수를 null로 보낸다. 나머지 수는 그대로 보인다.
    const closed = passEvidenceFromPolicy({
      ...policy,
      reentryEvidence: { ...reentryEvidence, additionalZeroMissDefectsNeeded: null },
    });
    expect(closed?.reentry).toMatchObject({
      ...reentryEvidence,
      additionalZeroMissDefectsNeeded: null,
    });
    expect(passEvidenceFromPolicy(classification)?.reentry).toBeUndefined();
  });
});
