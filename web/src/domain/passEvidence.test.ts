import { describe, expect, it } from 'vitest';
import type { PassEvidence } from '../api/passEvidence';
import {
  captureEmpty,
  closedAgain,
  evidenceFigures,
  fieldFigures,
  folderPassHeld,
  evidenceState,
  headlineCapture,
  percentText,
} from './passEvidence';

const base: PassEvidence = {
  modelId: 'm',
  threshold: 0.8,
  reason: 'miss_bound_exceeded',
  override: null,
  missRateTarget: 0.05,
  defects: 7,
  misses: 1,
  upper95: 0.5207029735913071,
  needed: 86,
  onlyGood: false,
  targetReviewShare: 0.1,
  reviewRanking: [],
};

describe('자동 합격 근거의 화면 상태', () => {
  it('예외는 지정된 같은 모델에서만 폴더 검사에 적용한다', () => {
    const released = { ...base, override: { actor: '담당자', at: 1 } };
    expect(folderPassHeld(released, null)).toBe(true);
    expect(folderPassHeld(released, undefined)).toBe(true);
    expect(folderPassHeld(released, 'other')).toBe(true);
    expect(folderPassHeld(released, 'm')).toBe(false);
    expect(folderPassHeld({ ...released, reason: 'confirmed_pass_miss' }, 'm')).toBe(true);
    expect(folderPassHeld(base, 'm')).toBe(true);
    expect(folderPassHeld({ ...base, reason: null }, 'm')).toBe(false);
  });

  it('보류·허용·담당자 허용·불량 검증 없음을 구별한다', () => {
    expect(evidenceState(base)).toBe('held');
    expect(evidenceState({ ...base, reason: null })).toBe('open');
    expect(evidenceState({ ...base, override: { actor: 'kim', at: 1 } })).toBe('released');
    expect(evidenceState({ ...base, reason: null, onlyGood: true })).toBe('goodOnly');
  });

  it('상한은 보수적으로 올리고 목표는 그대로 백분율로 쓴다', () => {
    expect(percentText(0.22092219194555585, 'up')).toBe('22.1%');
    expect(percentText(0.0487, 'up')).toBe('4.9%');
    expect(percentText(0.05)).toBe('5%');
    expect(percentText(0.025)).toBe('2.5%');
    expect(percentText(1, 'up')).toBe('100%');
    // 정확히 소수 첫째 자리인 값은 올리지 않는다
    expect(percentText(0.221, 'up')).toBe('22.1%');
  });

  it('숫자들은 서로 맞는다: 막은 수 + 놓친 수 = 확인한 수, 진행 막대의 목표 = 확인 + 더 필요', () => {
    const f = evidenceFigures(base);
    expect(f.checked).toEqual({ defects: 7, caught: 6, missed: 1 });
    expect(f.bound).toEqual({ upper: '52.1%', target: '5%', within: false });
    expect(f.needed).toBe(86);
    expect(f.progress).toEqual({ have: 7, goal: 93 });
  });

  it('열린 상태는 진행 막대가 없고 목표를 충족한다', () => {
    const f = evidenceFigures({
      ...base,
      reason: null,
      defects: 60,
      misses: 0,
      upper95: 0.0487,
      needed: 0,
    });
    expect(f.bound?.within).toBe(true);
    expect(f.progress).toBeNull();
  });

  it('불량이 없으면 확인한 수와 상한을 말하지 않는다', () => {
    const f = evidenceFigures({ ...base, defects: 0, misses: 0, upper95: null, needed: 59 });
    expect(f.checked).toBeNull();
    expect(f.bound).toBeNull();
    expect(f.progress).toEqual({ have: 0, goal: 59 });
  });

  it('불량 수나 놓친 수가 빠지면 전부 막았다고 하거나 상한과 진행률을 추정하지 않는다', () => {
    for (const counts of [
      { defects: null, misses: null },
      { defects: 6, misses: null },
      { defects: 6, misses: 7 },
      { defects: 6, misses: -1 },
      { defects: 6.5, misses: 1 },
    ]) {
      const f = evidenceFigures({ ...base, ...counts });
      expect(f.checked).toBeNull();
      expect(f.bound).toBeNull();
      expect(f.progress).toBeNull();
      expect(f.needed).toBeNull();
    }
  });

  it('대표 구간은 10%, 없으면 가장 작은 구간이고 불량이 없는 목록은 따로 말한다', () => {
    const rows = [
      { fraction: 0.05, reviewed: 2, total: 34, defectsFound: 1, totalDefects: 2 },
      { fraction: 0.1, reviewed: 4, total: 34, defectsFound: 2, totalDefects: 2 },
    ];
    expect(headlineCapture(rows)?.fraction).toBe(0.1);
    expect(headlineCapture(rows.slice(0, 1))?.fraction).toBe(0.05);
    expect(captureEmpty(rows)).toBe(false);
    expect(captureEmpty([{ ...rows[0]!, defectsFound: 0, totalDefects: 0 }])).toBe(true);
    expect(headlineCapture([{ ...rows[0]!, defectsFound: 0, totalDefects: 0 }])).toBeNull();
  });
});

describe('현장 근거의 상태와 숫자', () => {
  const field = {
    caught: 1,
    missed: 1,
    confirmedGood: 4,
    approximateUnits: false,
    auditBundles: 3,
    auditCaught: 0,
    auditEligibleCaught: 0,
    auditMissed: 1,
    auditGood: 2,
    auditPending: 0,
    auditUpper95: 1,
    unsampledConfirmations: 1,
    unsampledGood: 1,
    unsampledDefects: 0,
    observedPassMiss: true,
    lastChange: null,
  };
  it('양품만으로 시작해 열린 모델은 "미검증 허용", 현장 근거가 없는 모델은 이전처럼 "불량 검증 없음"', () => {
    const good = { ...base, onlyGood: true, reason: null };
    expect(evidenceState(good)).toBe('goodOnly');
    expect(evidenceState({ ...good, verified: null })).toBe('goodOnly');
    expect(evidenceState({ ...good, verified: false })).toBe('unverified');
    expect(evidenceState({ ...good, verified: false, reason: 'miss_bound_exceeded' })).toBe('held');
    expect(evidenceState({ ...good, verified: true })).toBe('open');
  });
  it('진행 막대는 현장에서 확인한 불량도 센다 (defects는 검증 + 현장)', () => {
    const f = evidenceFigures({
      ...base,
      defects: 61,
      misses: 1,
      needed: 30,
      validation: { defects: 59, misses: 0 },
      field,
    });
    expect(f.progress).toEqual({ have: 61, goal: 91 });
  });
  it('근거 보기 숫자는 검증·현장·표본을 따로 낸다', () => {
    const ff = fieldFigures({ ...base, validation: { defects: 59, misses: 0 }, field });
    expect(ff?.validation).toEqual({ defects: 59, misses: 0 });
    expect(ff?.field).toEqual({ defects: 2, caught: 1, missed: 1, good: 4 });
    expect(ff?.audit).toEqual({ bundles: 3, caught: 0, missed: 1, good: 2, pending: 0 });
    expect(ff?.unsampled).toBe(1);
    expect(fieldFigures(base)).toBeNull();
  });
  it('다시 닫힘: 표본 놓침·현장 놓침·근거 변화를 구별하고, 열려 있으면 없다', () => {
    const held = { ...base, field, closedAgainReason: 'field_pass_miss' };
    expect(closedAgain(held)).toEqual({ kind: 'miss', misses: 1, audit: true });
    expect(
      closedAgain({
        ...held,
        closedAgainReason: 'confirmed_pass_miss',
        field: { ...field, auditMissed: 0, missed: 0 },
      }),
    ).toEqual({ kind: 'miss', misses: 1, audit: false });
    expect(closedAgain({ ...held, closedAgainReason: 'field_gate_closed' })).toEqual({
      kind: 'closed',
    });
    expect(closedAgain({ ...held, reason: null })).toBeNull();
    expect(closedAgain({ ...held, closedAgainReason: null })).toBeNull();
  });
});
