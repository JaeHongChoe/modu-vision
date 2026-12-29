import { readableCharacters } from '../domain/readableText';
import type { InspectionMode } from './inspection';
import type {
  CalibrationEntry,
  ClassificationTraining,
  FieldAssessment,
  Designation as ServerDesignation,
  DesignationPreview as ServerPreview,
  InspectionRefusal,
  PassCriterion,
  RegionEvaluation,
} from './generated';

/**
 * 운영 모델: 사람이 지정한 모델 하나와 그 지정의 기록.
 * 서버 계약: backend/api/v2/designation.py. 지정하지 않은 모델은 운영 모델이 되지 않으며,
 * 실시간 검사와 라인 판정은 현재 운영 모델로만 시작한다.
 */

/** 모델이 학습 때 기록한 평가 사진에서의 판정 (사진 수) */
export interface ValidationFacts {
  split: string | null;
  total: number | null;
  /** 평가 사진 중 불량 */
  defects: number;
  /** 놓친 불량: 모델이 합격으로 볼 불량 사진 (자동 합격 보류 전 판정). 모든 화면의 놓친 불량이 이 수다 */
  missed: number;
  /** 검출·분할만: 불량 위치를 찾지 못한 불량 사진 (사진은 불합격·재검이었을 수 있다). 놓친 불량과 따로 센다 */
  missedLocations?: number | null;
  /** 불량을 양품으로 분류한 사진. 확신도가 낮아 재검으로 가는 사진도 포함한다. */
  misclassifiedDefects?: number | null;
  /** 양품을 불량으로 본 사진 (모르면 null) */
  overcalls: number | null;
}

/**
 * missed_defects: 평가에서 놓친 불량이 있음. missed_locations: 놓친 불량은 없지만 위치를 찾지 못한 불량 사진이 있음(검출·분할).
 * no_defect_comparison: 비교할 검증 불량이 없거나 알 수 없음.
 * held_out_not_recomputed: 시험 사진 기록을 다시 계산하지 못해 저장된 결과로 판단함
 * model_files_changed: 지정한 뒤에 모델 파일이 바뀜. 평가가 바뀌기 전 파일의 결과인지는 evaluationBeforeChange가 말한다
 * results_unreadable: 저장된 평가 결과에 읽을 수 없는 부분이 있어 놓친 불량을 셀 수 없음
 * evaluation_not_upright: 저장된 평가가 검사와 같은 방향으로 읽었다는 근거가 없어 수치를 주지 않음. 다시 평가가 필요함
 * evaluation_other_files: 저장된 평가가 지금과 다른 모델 파일의 결과임
 * classification_not_usable: 결과 확인에서 검사 부적합으로 표시한 분류 모델
 * evaluation_files_unrecorded: 저장된 평가가 어느 모델 파일의 결과인지 기록이 없음
 */
export type DesignationWarning =
  | 'missed_defects'
  | 'missed_locations'
  | 'no_defect_comparison'
  | 'held_out_not_recomputed'
  | 'model_files_changed'
  | 'results_unreadable'
  | 'evaluation_not_upright'
  | 'evaluation_other_files'
  | 'evaluation_files_unrecorded'
  | 'classification_not_usable';

export type DesignationOrigin = 'designation' | 'rollback' | 'migration' | 'reader';

export interface DesignationEntry {
  viaAssistant?: boolean | null;
  candidateField?: FieldAssessment | null;
  training?: ClassificationTraining | null;
  /** 지정 당시의 분류 방식. 예전 기록은 현재 양품 역할로 추정하지 않는다. */
  classificationMode?: InspectionMode | null;
  passCriterion?: PassCriterion | null;
  id: string;
  at: string;
  actor: string;
  origin: DesignationOrigin;
  modelId: string;
  modelDisplayName?: string | null;
  previousModelId?: string | null;
  previousModelDisplayName?: string | null;
  reason?: string | null;
  validation?: ValidationFacts | null;
  warning?: DesignationWarning | null;
}

export interface DesignationHistory {
  activeModelId: string | null;
  /** 지금 모델 바로 전에 지정했던 모델 (되돌릴 대상) */
  previousModelId: string | null;
  /** 최근 것부터 */
  items: DesignationEntry[];
  passCriterionHistory?: PassCriterionRecord[] | null;
  /** 첫날 기준 맞춤과 되돌림, 최근 것부터 (api/calibration.ts) */
  calibrationHistory?: CalibrationEntry[] | null;
}

export interface DesignationPreview extends Pick<
  ServerPreview,
  | 'candidateField'
  | 'candidateMisses'
  | 'candidatePhotos'
  | 'currentPhotos'
  | 'holdReason'
  | 'normalRevision'
  | 'regionRevision'
  | 'candidateTraining'
  | 'currentTraining'
  | 'candidateHeldOut'
  | 'evaluationBeforeChange'
  | 'candidateUnread'
  | 'currentUnread'
  | 'candidateLaterResults'
  | 'candidateReevaluation'
  | 'candidateEvaluationFiles'
  | 'currentReevaluation'
  | 'candidateTrainingOrientation'
  | 'currentTrainingOrientation'
> {
  classificationMode?: InspectionMode | null;
  passCriterion?: PassCriterion | null;
  modelId: string;
  modelDisplayName: string | null;
  currentModelId: string | null;
  currentModelDisplayName: string | null;
  rollback: boolean;
  alreadyDesignated: boolean;
  candidate: ValidationFacts | null;
  current: ValidationFacts | null;
  candidateTest?: ValidationFacts | null;
  currentTest?: ValidationFacts | null;
  warning: DesignationWarning | null;
  reasonRequired: boolean;
  fieldComparisonRequired: boolean;
  pretrainedRequired?: boolean;
  /** 검출·분할: 이 모델로 검사할 수 없는 이유 (서버 localization_gate.inspection_refusal). null이면 검사할 수 있다 */
  inspectionRefusal?: InspectionRefusal | null;
}

/** 확인 창을 열 때의 운영 모델·양품 이름표·검사 영역. 그 사이에 바뀌었으면 서버가 거절한다. */
export type DesignationInput = ServerDesignation;

/** 서버와 같은 규칙: 놓친 불량이 있거나 비교할 불량이 없으면 경고하고 사유를 받는다 */
export function designationWarning(facts: ValidationFacts | null): DesignationWarning | null {
  if (!facts || !facts.defects) return 'no_defect_comparison';
  if (facts.missed || facts.misclassifiedDefects) return 'missed_defects';
  if (facts.missedLocations) return 'missed_locations';
  return null;
}

/** 경고가 다른 사실을 먼저 알릴 때도 파일이 바뀐 운영 모델인지 말한다. 서버는 이때만 운영 모델을 다시 지정하게 둔다. */
export function changedFilesBesideWarning(
  preview: Pick<DesignationPreview, 'modelId' | 'currentModelId' | 'alreadyDesignated' | 'warning'>,
): boolean {
  return (
    preview.modelId === preview.currentModelId &&
    !preview.alreadyDesignated &&
    preview.warning !== 'model_files_changed'
  );
}

/** 필수 사유는 읽을 수 있는 글자 두 자부터다. 서버도 같은 규칙으로 거절한다. */
export function reasonGiven(reason: string): boolean {
  return readableCharacters(reason) >= 2;
}

/** 학습 당시와 지정 때 같은 모델의 어떤 종류가 정상인지 견준다. 이름만 바꾼 경우는 제외한다. */
export function differentNormalRole(record?: ClassificationTraining | null) {
  const trained = record?.normal;
  const now = record?.designationNormal;
  return !!(
    trained &&
    now &&
    (trained.length !== now.length || trained.some((name) => !now.includes(name)))
  );
}

export interface ApprovalBasis {
  minimumDefects: number;
  reviewThreshold: number | null;
  regionRevision: number;
  regionEvaluation?: RegionEvaluation;
  facts: Pick<
    ValidationFacts,
    'defects' | 'missed' | 'split' | 'missedLocations' | 'misclassifiedDefects'
  > | null;
  missRateTarget: number;
  fieldDefects?: number | null;
  fieldMissed?: number | null;
}

export interface PassCriterionRecord {
  viaAssistant?: boolean;
  origin?: 'upgrade';
  scope?: 'stored_evaluation';
  approvalBasis?: ApprovalBasis;
  at: string;
  actor: string;
  modelId: string | null;
  reason: string;
  minimumDefects?: number | null;
  previousMinimumDefects?: number | null;
  allowException?: boolean | null;
}

export type { PassCriterionChange } from './generated';

/** 표의 줄에 쓰는 평가의 수. 지정 미리 보기의 평가와 학습 당시의 평가(생성 타입)가 모두 갖는 칸만 읽는다. */
export type EvaluationFacts = Pick<ValidationFacts, 'defects' | 'missed'> &
  Partial<
    Pick<
      ValidationFacts,
      'split' | 'total' | 'overcalls' | 'missedLocations' | 'misclassifiedDefects'
    >
  >;

/** 검증·시험을 따로 표시한다. 양품으로 확인한 과검출은 놓친 불량이나 위치를 측정한 근거로 쓸 수 없다. */
export function designationRows(
  metric: 'defects' | 'overcalls' | 'missedLocations',
  facts: EvaluationFacts | null,
  test?: EvaluationFacts | null,
  photos?: DesignationPreview['candidatePhotos'],
) {
  const recorded =
    test && facts && test.split === facts.split
      ? [facts[metric] == null ? test : facts]
      : [test, facts].filter((f) => f != null);
  const rows = recorded.map((f) => ({ split: f.split ?? null, value: f[metric] }));
  if (metric === 'missedLocations') return rows;
  for (const counts of photos ?? []) {
    const existing = recorded.find((f) => f.split === counts.split);
    if (
      existing &&
      (existing.defects !== counts.defects ||
        (existing.total != null && existing.total !== counts.total))
    )
      continue;
    const row = rows.find((r) => r.split === counts.split);
    if (!row) rows.push({ split: counts.split, value: counts[metric] });
    else row.value ??= counts[metric];
  }
  return rows.sort((a, b) => Number(b.split === 'test') - Number(a.split === 'test'));
}
