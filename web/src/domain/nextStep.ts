/**
 * 결과·검사 시작 화면의 다음 행동 하나.
 * 제목이 이 모델로 검사하지 말라고 하면(약한 위치, 승인된 사전 학습 파일 없이 처음부터 학습) 같은 화면과 검사 시작 화면에서
 * 검사를 권하지 않고, 검사 시작을 막는다. 주 행동은 보류 원인에 따른다: 처음부터 학습·약한 위치는 다시 학습,
 * 사진이 원인일 때만 불량 사진 추가, 검출·분할의 근거 부족은 따로 확인한 검사 결과.
 */

import type { DenseReading } from './denseReading';
import type { PassEvidence } from '../api/passEvidence';
import type { RoutingForecast } from '../api/routingForecast';
import { evidenceState } from './passEvidence';

/** 보류 중 자동 합격 블록의 주 행동. none이면 주 단추를 두지 않는다(원인을 모른다). */
export type HoldAction = 'miss' | 'role' | 'retrain' | 'photos' | 'inspections' | 'none';

/**
 * 사진이 원인인 보류: 모델이 불량을 놓쳤다. 사진을 더 넣고 다시 학습한다.
 * (다시 학습하면 새 모델이 되어 현장 근거는 처음부터 다시 모은다.)
 */
const PHOTO_REASONS = new Set(['independent_defect_missed', 'calibration_defect_missed']);

/** 현장 근거가 모자라거나 표본 확인이 밀린 보류: 다시 학습이 아니라 현장에서 확인한 검사 결과로 풀린다 */
const FIELD_REASONS = new Set([
  'redesignation_confirmation_required',
  'miss_bound_exceeded',
  'no_independent_defect_check',
  'overdue_audit',
  'confirmed_pass_miss',
]);

/**
 * 보류 사유의 주 행동.
 * - 처음부터 학습(scratch_initialization)과 약한 위치(insufficient_localization)는 다시 학습이다.
 * - 현장 근거 부족(miss_bound_exceeded 등)과 표본 기한 초과는 모든 작업에서 검사 결과 확인이다.
 *   자동 합격은 합격선을 고정한 뒤 현장에서 확인한 불량으로만 열리고, 다시 학습하면 근거가 0에서 다시 시작한다.
 * - 합격선이 없는 모델은 사진을 더 넣는 것만으로는 열리지 않는다. 다시 학습해 열 수 있다고 서버가
 *   알린 때만(passLine.retrain) 다시 학습이고, 그 밖에는 주 단추를 두지 않는다.
 * - 사진이 원인인 사유만 불량 사진 추가다. 그 밖(입력 확인 불가 등)은 주 단추를 두지 않는다.
 */
export function holdAction(
  reason: string | null | undefined,
  passLine?: PassEvidence['passLine'],
): HoldAction {
  if (reason === 'no_training_pass_cutoff' || neverOpens(reason))
    return passLine?.retrain ? 'retrain' : 'none';
  if (reason === 'unmeasured_pass_miss') return 'miss';
  if (reason === 'label_added_after_training') return 'retrain';
  if (reason === 'normal_label_changed') return 'role';
  if (reason === 'scratch_initialization' || reason === 'insufficient_localization')
    return 'retrain';
  if (reason && FIELD_REASONS.has(reason)) return 'inspections';
  if (reason && PHOTO_REASONS.has(reason)) return 'photos';
  return 'none';
}

/**
 * 합격 기준을 정하지 못하는 모델: 사진을 늘리거나 현장에서 확인해도 자동 합격이 열리지 않는다
 * (서버 verdict.NO_CUTOFF_FAMILY).
 */
export const neverOpens = (reason: string | null | undefined): boolean =>
  reason === 'trained_from_nothing' ||
  reason === 'model_without_pass_cutoff' ||
  reason === 'more_than_two_labels';

/** 저장 평가와 현장을 따로 판정하는 모델만 해당한다. 중지·재지정·영역 보류 조치는 앞선다. */
export function storedFirst(
  evidence: Pick<PassEvidence, 'reason' | 'verified' | 'passCriterion'>,
  forecast?: RoutingForecast,
) {
  if (
    (evidence.reason !== 'stored_evaluation_required' &&
      (typeof evidence.verified !== 'boolean' ||
        !['miss_bound_exceeded', 'no_independent_defect_check'].includes(evidence.reason ?? ''))) ||
    (evidence.passCriterion && evidence.passCriterion.rule !== 'held') ||
    !forecast?.held ||
    forecast.modelUse?.code === 'not_usable' ||
    forecast.modelUse?.wrongClasses.length ||
    forecast.holdReason ||
    forecast.regionHold ||
    forecast.stored?.met !== false
  )
    return null;
  return forecast.fastest?.some(
    (step) => step === 'add_defects_and_retrain' || step === 'retrain_without_misses',
  )
    ? forecast.stored
    : null;
}

/** 검출·분할 결과 판단 중 검사 금지를 정하는 부분 (DenseReading의 recall·next) */
export type ReadingGate =
  | (Pick<DenseReading, 'recall' | 'next'> &
      Partial<Pick<DenseReading, 'pretrained' | 'photoWeak' | 'incomplete'>>)
  | null
  | undefined;

/**
 * 이 모델로 검사하지 말아야 하는 이유. 결과 제목이 약하다고 말하는 경우와 같다.
 * - pretrainedFile: 승인된 사전 학습 파일 없이 처음부터 학습했다 (설치 뒤 다시 학습)
 * - recall: 위치를 충분히 찾지 못했다 (서버의 위치 부족 판단, 하나도 찾지 못함, 사진 단위로도 약함).
 *   사전 학습 설정이 다음 할 일이어도 위치가 약하면 검사 금지다.
 */
export function inspectionBlock(reading: ReadingGate): 'pretrainedFile' | 'recall' | null {
  if (!reading) return null;
  // 평가를 마치지 못했으면 다음 할 일이 사전 학습이어도 위치를 확인하지 못한 모델이다.
  if (reading.incomplete) return 'recall';
  if (reading.next === 'pretrainedFile') return 'pretrainedFile';
  if (
    reading.recall !== null ||
    reading.photoWeak ||
    reading.next === 'recall' ||
    reading.next === 'boxLimit'
  )
    return 'recall';
  return null;
}

/**
 * 운영 모델 지정은 사전 학습 기록으로 판단한다. 다음 할 일이 위치 확인이나 오검출 정리여도 마찬가지다.
 * 결과 화면의 "이 모델을 쓸 수 있는가"는 이 경우 불량을 잘 찾았더라도 "지정할 수 있다"고 하지 않는다.
 * 운영 모델 지정이 막혀도 비운영 검사 가능 여부는 위치 검증 결과에 따라 다르다.
 */
export const pretrainedForbids = (reading: ReadingGate): boolean =>
  (reading?.pretrained != null && reading.pretrained !== 'used') ||
  reading?.next === 'pretrainedFile' ||
  reading?.next === 'pretrainedServer';

/** 처음부터 학습했어도 위치 검증·파일 제한으로 검사 금지일 때는 비운영 검사를 권하지 않는다. */
export const serverTrialOnly = (reading: ReadingGate): boolean =>
  pretrainedForbids(reading) && inspectionBlock(reading) === null;

/**
 * 결과 화면의 첫 카드에 넘기는 검출·분할 결과의 조건. 개별 결과, 일반 결과, 조회자의 결과가 같은 값을 넘긴다.
 * 비운영 검사만 되는 모델은 언제나 사전 학습 조건에도 해당한다 (V16). 카드가 말하는 까닭은 다음 할 일과 같은 순서다 (R792).
 */
export const decisionLimits = (reading: ReadingGate) => ({
  boxLimit: reading?.next === 'boxLimit',
  trialOnly: serverTrialOnly(reading),
  pretraining: reading?.pretrained,
  pretrained:
    pretrainedForbids(reading) &&
    (inspectionBlock(reading) !== 'recall' || !!reading?.next?.startsWith('pretrained')),
});

/**
 * 검사 시작 화면 첫 카드의 한 줄 종류. 결과 화면과 같다.
 * 검사 금지(recall, pretrainedFile)가 가장 앞서고, 처음부터 학습한 모델의 보류(scratch), 그 밖의 보류(held) 순이다.
 * 검사 금지만 검사 시작을 막는다.
 */
export type ModelGate = 'recall' | 'pretrainedFile' | 'scratch' | 'held' | null;

export const gateForbids = (gate: ModelGate) => gate === 'recall' || gate === 'pretrainedFile';

export function modelGate(input: {
  reading?: ReadingGate;
  evidence?: PassEvidence | null;
}): ModelGate {
  const block = inspectionBlock(input.reading);
  if (block) return block;
  const e = input.evidence;
  if (!e) return null;
  const state = evidenceState(e);
  if (state !== 'held') return null;
  return e.reason === 'scratch_initialization' ? 'scratch' : 'held';
}

/**
 * 결과 화면 `운영 준비`에서 모델 개선(사진 추가 후 다시 학습)을 폴더 검사보다 먼저 권하는가.
 * 운영 모델을 지정하기 전에는 보류 중이어도 놓친 불량이 있으면 개선이 먼저다. 그러지 않으면 보이는 단추가
 * 지정과 검사뿐이라 불량을 놓친 모델을 그대로 쓰는 길만 남는다. 영역 상태를 읽는 동안에도 이미 아는 놓친 수를 쓴다.
 * 지정한 뒤에는 보류 이유에 맞는 단추가 자동 합격 블록에 있으므로 이 줄에서 되풀이하지 않는다.
 */
export function improveFirst(input: {
  designated: boolean;
  forbidden: boolean;
  /** 자동 합격 블록이 이미 할 일을 권한다 (보류, 불량 검증 없음) */
  quiet: boolean;
  /** 지금 기준에서 놓친 불량이 있다. 읽는 중이면 false */
  missed: boolean;
  /** 저장된 평가에서 놓친 불량이 있다. 읽는 중에도 안다 */
  recordedMissed: boolean;
  checking: boolean;
}): boolean {
  if (input.forbidden) return false;
  if (input.designated) return input.missed && !input.quiet;
  return input.checking ? input.recordedMissed : input.missed;
}

/**
 * 운영 모델을 지정하지 않은 프로젝트의 현황에 `폴더 검사 시작`을 둘 수 있는가.
 * 검사 시작 화면과 같은 금지 조건을 쓴다. 읽는 중이거나 읽지 못했으면 두지 않는다.
 * 사전 학습 파일이 없어 지정할 수 없는 모델은 결과 화면과 같이 검사를 권하지 않는다.
 */
export function offersFirstInspection(
  state: {
    blocked: boolean;
    hasModel: boolean;
    pending: boolean;
    failed: boolean;
    gate: ModelGate;
  },
  model: { operate: boolean; pretrainingBlocked: boolean },
): boolean {
  return (
    model.operate &&
    !model.pretrainingBlocked &&
    state.hasModel &&
    !state.blocked &&
    !state.pending &&
    !state.failed &&
    !gateForbids(state.gate)
  );
}

/** 자동 합격 기준 한 폼의 항목. 성공 문장이 바뀐 항목의 이름을 말한다. */
export type CriteriaField = 'miss' | 'share' | 'audit' | 'hours' | 'mode';

/** 폼의 지금 값과 저장된 값을 비교해 바뀐 항목만 순서대로 고른다. */
export function changedCriteria(
  now: Partial<Record<CriteriaField, string | number>>,
  saved: Partial<Record<CriteriaField, string | number>>,
): CriteriaField[] {
  return (['miss', 'share', 'audit', 'hours', 'mode'] as const).filter(
    (k) => now[k] !== undefined && saved[k] !== undefined && now[k] !== saved[k],
  );
}

/**
 * 담당자 오늘 맨 위의 자동 합격 줄: 관리하는 프로젝트 중 첫 화면 요약이 보류 여부를 준 것만.
 * 알림이 없어도 요약의 보류 여부로 한 줄을 만든다. 평가 중이라 아직 모르는 프로젝트(null)도 줄이 있고,
 * 근거가 없는 프로젝트(요약 값 없음)는 줄을 만들지 않는다.
 */
export function passLineProjects<P extends { id: string; access?: { actions: string[] } | null }>(
  projects: readonly P[],
  held: ReadonlyMap<string, boolean | null>,
): P[] {
  return projects.filter((p) => p.access?.actions.includes('manage') && held.has(p.id));
}
