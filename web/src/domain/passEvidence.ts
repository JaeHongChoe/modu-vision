import type { CaptureRow, FieldCounts, PassEvidence } from '../api/passEvidence';

/**
 * 자동 합격 근거의 화면 상태.
 * - open: 독립 검증으로 목표를 만족해 자동 합격이 열려 있다
 * - held: 근거가 모자라거나 놓친 불량이 있어 보류 중
 * - released: 보류 사유가 있지만 담당자가 먼저 허용했다 (감사 기록)
 * - goodOnly: 양품만으로 기준을 정했다. 불량 검증이 없다 (현장 근거 계약이 없는 이전 서버)
 * - unverified: 양품만으로 시작해 "미검증 상태에서 합격 허용"으로 열려 있다. 불량 검증은 아직 없다
 */
export type EvidenceState = 'open' | 'held' | 'released' | 'goodOnly' | 'unverified';

/** 영역이나 합격선이 달라져도 이전 중지 기록을 먼저 확인한다. */
export function isModelStop(reason?: string | null): boolean {
  return (
    reason === 'confirmed_pass_miss' ||
    reason === 'unmeasured_pass_miss' ||
    reason === 'overdue_audit'
  );
}

export function evidenceState(e: PassEvidence): EvidenceState {
  if (isModelStop(e.reason)) return 'held';
  // 현장 근거를 계산하지 않은 모델(이전 서버·현장 설정 전): 양품만으로 정한 모델은 늘 "불량 검증 없음"
  if (e.onlyGood && typeof e.verified !== 'boolean') return 'goodOnly';
  if (!e.reason) return e.onlyGood && e.verified !== true ? 'unverified' : 'open';
  return e.override ? 'released' : 'held';
}

/** 지정 전에 허용한 단일 사진 예외는 폴더 검사에 적용되지 않으며 지정하면서 해제된다. */
export function folderPassHeld(
  e: PassEvidence | null | undefined,
  activeModelId: string | null | undefined,
): boolean {
  if (!e) return false;
  const state = evidenceState(e);
  return (
    state === 'held' || (state === 'released' && (!activeModelId || activeModelId !== e.modelId))
  );
}

/** 목표와 비교해 보수적으로 읽도록 놓침 상한을 백분율 소수 첫째 자리에서 올린다. */
export const upperPercent = (v: number) => Math.ceil(v * 1000 - 1e-9) / 10;

/** 0~1 비율을 백분율 글자로. 상한은 보수적으로 올림(소수 첫째 자리), 목표·구간은 그대로. */
export function percentText(v: number, mode: 'up' | 'plain' = 'plain'): string {
  const p = v * 100;
  const shown = mode === 'up' ? upperPercent(v) : Math.round(p * 10) / 10;
  const clamped = Math.min(100, Math.max(0, shown));
  return `${Number.isInteger(clamped) ? clamped.toFixed(0) : clamped.toFixed(1)}%`;
}

export interface EvidenceFigures {
  /** 확인한 독립 불량 묶음 수와 그중 막은 수 */
  checked: { defects: number; caught: number; missed: number } | null;
  /** 상한 (보수적 올림 글자)과 목표 안에 드는가 */
  bound: { upper: string; target: string; within: boolean } | null;
  /** 자동 합격을 열기까지 더 필요한 불량 묶음 수 (이미 열렸으면 0) */
  needed: number | null;
  /** 진행 막대: 확인한 수 / 필요한 전체 수 (보류 중이고 서버가 필요량을 줬을 때만) */
  progress: { have: number; goal: number } | null;
}

export function evidenceFigures(e: PassEvidence): EvidenceFigures {
  const { defects, misses } = e;
  if (
    defects === null ||
    !Number.isSafeInteger(defects) ||
    defects < 0 ||
    misses === null ||
    !Number.isSafeInteger(misses) ||
    misses < 0 ||
    misses > defects
  )
    return { checked: null, bound: null, needed: null, progress: null };
  const checked = defects > 0 ? { defects, missed: misses, caught: defects - misses } : null;
  const bound =
    checked && e.upper95 !== null && e.upper95 > 0 && e.upper95 <= 1
      ? {
          upper: percentText(e.upper95, 'up'),
          target: percentText(e.missRateTarget),
          within: e.upper95 <= e.missRateTarget,
        }
      : null;
  const needed =
    e.needed !== null && Number.isSafeInteger(e.needed) && e.needed >= 0 ? e.needed : null;
  // 양품만으로 정한 이전 서버의 모델은 필요량이 뜻이 없다. 현장 근거 계약이 있으면 양품만 시작도 같은 셈이다.
  const progress =
    needed !== null && needed > 0 && !(e.onlyGood && typeof e.verified !== 'boolean')
      ? { have: defects, goal: defects + needed }
      : null;
  return { checked, bound, needed, progress };
}

/** 근거 보기 안의 현장 확인 숫자. 서버가 현장 근거를 주지 않으면 null */
export interface FieldFigures {
  /** 학습 때 검증한 불량 (서버가 따로 주지 않으면 null) */
  validation: NonNullable<PassEvidence['validation']> | null;
  /** 현장에서 사람이 확인한 불량: 막음·놓침, 양품 확인(근거가 아니다) */
  field: { defects: number; caught: number; missed: number; good: number };
  /** 연 뒤 무작위 표본. 표본이 하나도 없으면 null */
  audit: {
    bundles: number;
    caught: number;
    missed: number;
    good: number;
    pending: number;
  } | null;
  /** 연 뒤 표본 밖에서 확인한 수 (근거에 넣지 않는다) */
  unsampled: number;
  approximate: boolean;
}

export function fieldFigures(e: PassEvidence): FieldFigures | null {
  const f: FieldCounts | null | undefined = e.field;
  if (!f) return null;
  return {
    validation: e.validation ?? null,
    field: {
      defects: f.caught + f.missed,
      caught: f.caught,
      missed: f.missed,
      good: f.confirmedGood,
    },
    audit:
      f.auditBundles > 0
        ? {
            bundles: f.auditBundles,
            caught: f.auditCaught,
            missed: f.auditMissed,
            good: f.auditGood,
            pending: f.auditPending,
          }
        : null,
    unsampled: f.unsampledConfirmations,
    approximate: f.approximateUnits,
  };
}

/**
 * 다시 닫혔는가와 그 이유. 서버의 closedAgainReason은 보류 중일 때만 값이 있다.
 * - miss: 열린 동안 합격으로 빠져나갈 불량이 사람 확인으로 드러났다 (표본에서였는지 함께)
 * - closed: 확인 결과 근거가 목표를 넘었다
 */
export function closedAgain(
  e: PassEvidence,
): { kind: 'miss'; misses: number; audit: boolean } | { kind: 'closed' } | null {
  const reason = e.closedAgainReason;
  if (!reason || evidenceState(e) !== 'held') return null;
  if (reason === 'field_gate_closed') return { kind: 'closed' };
  const f = e.field;
  const audit = !!f && f.auditMissed > 0;
  const misses = f ? (audit ? f.auditMissed : f.missed) : 0;
  return { kind: 'miss', misses: Math.max(1, misses), audit };
}

/** 재검 목록 순위에서 보여 줄 대표 구간: 10%가 있으면 10%, 없으면 가장 작은 구간 */
export function headlineCapture(rows: readonly CaptureRow[]): CaptureRow | null {
  const usable = rows.filter((r) => r.total > 0 && r.totalDefects > 0);
  return (
    usable.find((r) => Math.abs(r.fraction - 0.1) < 1e-9) ??
    [...usable].sort((a, b) => a.fraction - b.fraction)[0] ??
    null
  );
}

/** 재검 목록에 불량이 하나도 없었는가 (자동 불합격이 먼저 처리했거나 검증 불량이 없었다) */
export const captureEmpty = (rows: readonly CaptureRow[]): boolean =>
  rows.length > 0 && rows.every((r) => r.totalDefects === 0);
