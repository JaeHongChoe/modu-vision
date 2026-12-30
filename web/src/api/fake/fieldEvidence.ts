import type { FieldCounts } from '../passEvidence';
import { fieldNeeded, fieldUpper95 } from '../../domain/sequentialGate';

/**
 * 가짜 어댑터의 현장 근거. 서버(backend/api/v2/field_evidence.py)의 셈을 사진 한 장 = 한 묶음으로 줄여 따라 한다:
 * - 처음 열기 전(held)에는 모든 사진을 사람이 확인하고, 연 뒤에는 무작위 표본(audit)만 확인한다.
 * - 놓침: 사람이 불량으로 확정했는데 모델이라면 합격시켰을 사진. 막음: 불량 확정 중 놓침이 아닌 것.
 * - 막음은 도착 순서로 앞선 확인이 모두 끝난 것만 센다. 놓침은 바로 센다.
 * - 표본 밖(unsampled) 확인은 표시만 하고 근거에 넣지 않는다.
 * - 보류 중 자동 불합격(rejected)은 사람이 확정한 것만 센다. 확정하지 않은 것은 기다리지도 세지도 않는다.
 */

export type Stream = 'held' | 'audit' | 'unsampled' | 'rejected';

export interface FieldRow {
  runId: string;
  rowId: number;
  stream: Stream;
  /** 사람 확인 전 모델이라면 합격시켰을까 */
  wouldPass: boolean;
  /** 실제로 사람 확인 없이 합격으로 나갔다 (연 뒤의 표본 밖 합격) */
  automaticPass: boolean;
  decision: string | null;
  reviewedAt: string | null;
}

export function summarize(rows: readonly FieldRow[]): FieldCounts {
  const t: FieldCounts = {
    caught: 0,
    missed: 0,
    confirmedGood: 0,
    approximateUnits: rows.length > 0,
    auditBundles: 0,
    auditCaught: 0,
    auditEligibleCaught: 0,
    auditMissed: 0,
    auditGood: 0,
    auditPending: 0,
    auditUpper95: null,
    unsampledConfirmations: 0,
    unsampledGood: 0,
    unsampledDefects: 0,
    observedPassMiss: false,
    lastChange: null,
  };
  let pending = false;
  for (const r of rows) {
    const truth = r.decision === 'OK' || r.decision === 'NG' ? r.decision : null;
    if (r.stream === 'rejected' && truth === null) continue;
    if (r.reviewedAt && (!t.lastChange || r.reviewedAt > t.lastChange)) t.lastChange = r.reviewedAt;
    const miss = truth === 'NG' && r.wouldPass;
    if (r.stream === 'unsampled') {
      if (truth) t.unsampledConfirmations += 1;
      if (truth === 'OK') t.unsampledGood += 1;
      if (truth === 'NG') t.unsampledDefects += 1;
      // 표본 밖에서 자동 합격된 사진이 불량으로 드러나면 그것도 열린 동안의 놓침이다
      if (miss && r.automaticPass) t.observedPassMiss = true;
      continue;
    }
    pending ||= truth === null;
    if (r.stream === 'audit') {
      if (miss) t.observedPassMiss = true;
      t.auditBundles += 1;
      if (miss) t.auditMissed += 1;
      if (truth === null) t.auditPending += 1;
      if (truth === 'NG' && !miss) t.auditCaught += 1;
      if (truth === 'NG' && !miss && !pending) t.auditEligibleCaught += 1;
      if (truth === 'OK') t.auditGood += 1;
    }
    if (miss) t.missed += 1;
    if (truth === 'NG' && !miss && !pending) t.caught += 1;
    if (truth === 'OK') t.confirmedGood += 1;
  }
  t.auditUpper95 = fieldUpper95(t.auditMissed, t.auditEligibleCaught + t.auditMissed);
  return t;
}

export interface Gate {
  /** 보류 (모델이 양품으로 본 사진도 사람이 확인한다) */
  reviewAllNormal: boolean;
  reason: string | null;
  verified: boolean;
  independentDefects: number;
  independentMisses: number;
  missRateUpper95: number | null;
  additionalZeroMissDefectsNeeded: number;
}

/** 현장 근거로 지금의 허용 여부 (서버 permission과 같은 식, 담당자 허용은 따로 본다) */
export function permission(field: FieldCounts, target: number): Gate {
  const defects = field.caught + field.missed;
  const misses = field.missed;
  const bound = fieldUpper95(misses, defects);
  const verified = bound !== null && bound <= target;
  const reason = verified ? null : 'miss_bound_exceeded';
  return {
    reviewAllNormal: reason !== null,
    reason,
    verified,
    independentDefects: defects,
    independentMisses: misses,
    missRateUpper95: bound,
    additionalZeroMissDefectsNeeded: fieldNeeded(misses, defects, target),
  };
}

/** 확정·되돌리기 하나가 남길 알림 (서버 refresh와 같은 조건). 남기지 않으면 null */
export function noticeFor(
  prior: Gate,
  now: Gate,
  change: {
    runId: string;
    rowId: number;
    stream: Stream;
    wouldPass: boolean;
    before: string | null;
    after: string | null;
    modelId: string | null;
    time: string;
  },
): Record<string, unknown> | null {
  const newMiss = change.after === 'NG' && change.before !== 'NG' && change.wouldPass;
  const closed = now.reviewAllNormal && !prior.reviewAllNormal;
  const opened = !now.reviewAllNormal && prior.reviewAllNormal;
  if (!opened && !closed && !(newMiss && change.stream === 'audit')) return null;
  return {
    type: opened ? 'field_gate_opened' : newMiss ? 'field_pass_miss' : 'field_gate_closed',
    missSource: change.stream === 'unsampled' ? 'automatic' : change.stream,
    time: change.time,
    modelId: change.modelId,
    decisionId: `${change.runId}-${change.rowId}`,
    runId: change.runId,
    rowId: String(change.rowId),
    lineDecisionId: null,
    goodOnlyUnverified: false,
    goodOnlyFirstMiss: false,
    gate: now,
    previousGate: prior,
  };
}
