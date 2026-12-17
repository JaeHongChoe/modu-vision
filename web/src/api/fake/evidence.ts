import type { CaptureRow, PassEvidence } from '../passEvidence';
import { fieldNeeded, fieldUpper95 } from '../../domain/sequentialGate';

/**
 * 가짜 어댑터의 자동 합격 근거. 서버(backend/api/v2/sequential_gate.py)와 같은 순차 규칙을 쓴다:
 * 현장에서 확인한 불량 묶음의 미검률 상한과, 이후 놓치는 불량이 없을 때 더 필요한 묶음 수.
 * 목표 5%에서 놓침 없이 97묶음을 확인해야 열린다.
 */

/** 미검률의 상한. 불량이 없으면 null */
export const upper95 = fieldUpper95;

/** 이후 놓치는 불량이 없을 때 상한이 목표 이하가 되기까지 더 필요한 불량 묶음 수 */
export const neededMore = fieldNeeded;

/** 재검 목록의 점수 순위(높을수록 불량 의심)에서 상위 구간의 포착. 경계 동점은 모두 넣는다. */
export function rankedCapture(ranking: readonly [number, boolean][]): CaptureRow[] {
  const sorted = [...ranking].sort((a, b) => b[0] - a[0]);
  const totalDefects = sorted.filter(([, bad]) => bad).length;
  return [0.05, 0.1, 0.25, 0.5].map((fraction) => {
    const k = Math.ceil(sorted.length * fraction);
    const edge = k ? sorted[k - 1]![0] : Number.POSITIVE_INFINITY;
    const top = sorted.filter(([score]) => k > 0 && score >= edge);
    return {
      fraction,
      reviewed: top.length,
      total: sorted.length,
      defectsFound: top.filter(([, bad]) => bad).length,
      totalDefects,
    };
  });
}

export interface FakeGate {
  defects: number;
  misses: number;
  /** 재검 목록: [불량 의심 점수, 실제 불량] */
  reviewList: [number, boolean][];
}

/**
 * 양품/불량 예시의 검증: 불량 7장 중 1장을 놓침(확신도 61%로 양품 판정), 양품 33장 중 1장 과검출.
 * 자동 불합격 6장(불량 5 · 양품 1)을 뺀 34장이 재검 목록이고 그중 불량은 2장이다.
 */
export const HELD_GATE: FakeGate = {
  defects: 7,
  misses: 1,
  reviewList: [
    [0.52, true],
    [0.45, false],
    [0.39, true],
    [0.31, false],
    ...Array.from({ length: 30 }, (_, i): [number, boolean] => [0.28 - i * 0.008, false]),
  ],
};

/** 자동 합격이 열린 예시 (?record=auto-pass-open): 현장에서 확인한 불량 97묶음을 모두 막음 (목표 5%의 개방선) */
export const OPEN_GATE: FakeGate = {
  defects: 97,
  misses: 0,
  reviewList: [
    [0.47, false],
    [0.41, false],
    [0.33, false],
    ...Array.from({ length: 9 }, (_, i): [number, boolean] => [0.3 - i * 0.02, false]),
  ],
};

export function fakeEvidence(
  gate: FakeGate,
  missRateTarget: number,
  override: PassEvidence['override'] = null,
  modelId: string | null = null,
): PassEvidence {
  const bound = upper95(gate.misses, gate.defects);
  const reason = bound === null || bound > missRateTarget ? 'miss_bound_exceeded' : null;
  return {
    modelId,
    threshold: 0.9,
    reason,
    override: reason ? override : null,
    missRateTarget,
    defects: gate.defects,
    misses: gate.misses,
    upper95: bound,
    needed: neededMore(gate.misses, gate.defects, missRateTarget),
    onlyGood: false,
    targetReviewShare: 0.1,
    reviewRanking: rankedCapture(gate.reviewList),
  };
}
