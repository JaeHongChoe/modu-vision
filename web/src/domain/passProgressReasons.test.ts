import { expect, it } from 'vitest';
import type { SuspensionReason } from '../api/anomaly';
import type { PassCondition, RoutingForecast } from '../api/generated';
import { progress } from '../messages.counts';
import { conditionNote } from './passProgress';

/**
 * 서버가 보낼 수 있는 보류 사유. 생성된 형식에 사유가 늘면 이 표가 형식 검사에서 걸리고,
 * 문장이 없으면 아래 시험이 걸린다.
 */
const holds: Record<NonNullable<RoutingForecast['holdReason']> | SuspensionReason, true> = {
  evidence_check_running: true,
  confirmed_pass_miss: true,
  unmeasured_pass_miss: true,
  overdue_audit: true,
  unverifiable_inputs: true,
  normal_label_required: true,
  normal_label_changed: true,
  redesignation_confirmation_required: true,
  trained_from_nothing: true,
  model_without_pass_cutoff: true,
  more_than_two_labels: true,
  rotated_pass_not_offered: true,
  label_added_after_training: true,
  insufficient_good_score_variation: true,
  calibration_processing_failed: true,
  miss_bound_exceeded: true,
  independent_defect_missed: true,
  no_independent_defect_check: true,
  calibration_defect_missed: true,
};

/** 조건 표에만 오는 사유 (backend/api/v2/pass_progress.py, field_evidence.py, drift_watch.py) */
const conditions: [PassCondition['key'], string][] = [
  ['designated', 'model_not_designated'],
  ['training_basis', 'patch_model'],
  ['training_basis', 'learned_enhancement'],
  ['training_basis', 'pretrained_required'],
  ['training_basis', 'no_field_gate'],
  ['training_basis', 'no_training_pass_cutoff'],
  ['training_basis', 'scratch_initialization'],
  ['training_basis', 'insufficient_localization'],
  ['training_basis', 'model_evidence_unavailable'],
  ['field_defects', 'deleted_review'],
  ['field_defects', 'earlier_review'],
  ['drift', 'drift_hold'],
  ['drift', 'drift_no_reference'],
  ['drift', 'drift_calculation_failed'],
  ['drift', 'drift_collecting'],
  ['other', 'stored_evaluation_required'],
  ['other', 'learning_check_failed'],
];

it.each([
  ...Object.keys(holds).map((reason) => ['training_basis', reason] as const),
  ...conditions,
])('%s 조건의 사유 %s에는 자기 문장이 있다', (key, reason) => {
  const note = conditionNote({ key, state: 'blocked', reason });
  expect(note).toBeTruthy();
  expect(note).not.toBe(progress.reason.unknown);
  expect(note).not.toContain('_');
});

it('서버가 문장으로 준 사유는 그대로 보이고, 모르는 사유만 모른다고 한다', () => {
  const sentence = '모델을 고를 때 쓴 검증 사진에서 불량을 놓쳤습니다.';
  expect(conditionNote({ key: 'other', state: 'blocked', reason: sentence })).toBe(sentence);
  expect(conditionNote({ key: 'other', state: 'blocked', reason: 'not_a_reason' })).toBe(
    progress.reason.unknown,
  );
});
