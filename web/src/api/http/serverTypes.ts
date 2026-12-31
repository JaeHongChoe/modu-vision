import type { InspectionMode } from '../inspection';
import type {
  DuplicateOriginal,
  ModelResultsResponse,
  InputChanges,
  PretrainedWeights,
  ValidationRecall,
} from '../generated';
import type {
  LastTraining,
  TrainingDeviceState,
  TrainingFailure,
  EvaluationSample,
  TrainingLabelChecks,
} from '../generated';
import type {
  HeldOutOutlook,
  EffectiveAccess,
  InputIssueSample,
  InputIssues,
  InspectionRefusal,
} from '../generated';
import type { AnomalyReadiness } from '../anomaly';
import type {
  Box,
  DesignationBlocker,
  DuplicateConflicts,
  LargePhotoEstimate,
  SingleReason,
  TrainingFromNothing,
} from '../types';
import type { AlignmentVerdict, OrientedMetrics } from '../oriented';

/** /api/v2 의 응답 모양 (docs/rebuild/api-v2.md "계약"과 같다). 화면은 이 타입을 모른다. */

export type ServerTask =
  | 'classification'
  | 'detection'
  | 'segmentation'
  | 'anomaly'
  | 'text_reading'
  | 'image_enhancement';
export type ServerScreen = 'photos' | 'train' | 'results';
export type ServerSplit = 'train' | 'val' | 'test';
export type ServerJobState = 'queued' | 'running' | 'stopping' | 'stopped' | 'done' | 'failed';

export interface ServerProject {
  unlinkedInspections?: number | null;
  /** 프로젝트 상세의 응답 헤더에서 읽어 함께 보관한다. */
  settingsRevision?: string;
  classificationMode?: InspectionMode | null;
  latestAutoModelId?: string | null;
  /** 완료한 모델 수. 삭제한 모델과 검증 전용 후보를 포함한다. */
  modelCount?: number | null;
  access?: EffectiveAccess;
  id: string;
  name: string;
  task: ServerTask;
  createdBy?: string | null;
  createdAt: string | null;
  variant: string | null;
  resume: ServerScreen;
  photoCount: number;
  labels: string[];
  latestJob: {
    createdBy?: string | null;
    id: string;
    kind: 'training';
    state: ServerJobState | null;
    /** 후보 시험이 만든 학습이면 그 시험의 번호 */
    searchId?: string | null;
    /** 검증 사진으로만 평가한 후보 */
    validationOnly?: boolean;
  } | null;
  latestModelId: string | null;
  coverUrl: string | null;
  normalLabel?: string | null;
  normalLabelCleared?: boolean | null;
  normalLabelRequired?: boolean | null;
  legacyNormalLabels?: string[] | null;
  reviewThreshold?: number;
  defaultReviewThreshold?: number | null;
  inspectionRefusal?: InspectionRefusal | null;
  activeModelId?: string | null;
  modelFilesChangedAt?: string | null;
  /** 검사가 파일을 쓰고 있어 조금 전에 읽은 내용이면 그 시각 */
  readAt?: string | null;
  blockedModelIds?: string[] | null;
  latestSearchId?: string | null;
  latestPrelabelJobId?: string | null;
  directionEnabled?: boolean | null;
  /** 학습 중·사용 중 모델의 학습 자료와 지금의 차이 (사진 id 목록) */
  inputChanges?: InputChanges[] | null;
  /** 비교·다시 평가가 202와 작업 번호로 답할 수 있다 */
  supportsEvaluationPolling?: boolean;
  /** 분류·이상 영역: 지금 기준과 목표로 다시 판단한 판정 근거 (보류 이유, 허용 기록, 위험 상한) */
  validationPolicy?:
    ({ reason?: string | null; autoOkOverride?: unknown } & Record<string, unknown>) | null;
  /** validationPolicy가 없을 때만: 평가 중(unknown) 또는 평가하지 못해 보류(held) */
  automaticPassState?: 'unknown' | 'held' | null;
  /** 놓친 불량 비율 목표·확인할 양품 비율 (분류·이상 영역) */
  missRateTarget?: number | null;
  targetReviewShare?: number | null;
  passesBeforeTightening?: string[] | null;
  /** 서버가 기록한 샘플 표지 (이름을 바꿔도 유지된다) */
  sample?: boolean;
  /** 사람이 시작한 가장 최근 학습 (실패·중지도 남는다) */
  lastTraining?: LastTraining | null;
}

export interface ServerPhoto {
  inputIssue?: InputIssueSample['reason'] | null;
  canDelete?: boolean | null;
  revision?: number | null;
  id: string;
  name: string;
  thumbnailUrl: string;
  label: string | null;
  split: ServerSplit | null;
  duplicateOf?: string;
  duplicateOriginal?: DuplicateOriginal | null;
  originalUrl?: string | null;
  groupKey?: string | null;
  labelSource?: string | null;
  pendingLabel?: string | null;
  /** 크게 보기용 JPEG (긴 변 2048px, EXIF 회전 적용). 오래된 서버는 주지 않는다. */
  previewUrl?: string;
  width?: number | null;
  height?: number | null;
}

export interface ServerCountsOnly {
  inputIssues?: InputIssues | null;
  counts: ServerCounts | DetectionCounts | AnomalyReadiness | SegmentationCounts;
  duplicateCount: number;
}

export interface ServerEstimate {
  conflictingDuplicates?: DuplicateConflicts | null;
  designationBlocker?: DesignationBlocker | null;
  fromNothing?: TrainingFromNothing | null;
  singleReason?: SingleReason | null;
  largePhotos?: LargePhotoEstimate | null;
  evaluationSample?: EvaluationSample | null;
  heldOutOutlook?: HeldOutOutlook | null;
  passLineNotice?: string | null;
  comparisonPassLineNotice?: string | null;
  labelChecks?: TrainingLabelChecks | null;
  initializationWarning?: string;
  initializationReason?: 'file_missing' | 'hash_mismatch' | 'disabled' | 'server_disabled' | null;
  /** 설정된 GPU를 쓸 수 없을 때만 */
  trainingDevice?: TrainingDeviceState | null;
  estimatedSeconds: number | null;
  basis: { photoCount: number; samples: { jobId: string | null; seconds: number }[] } | null;
}

export interface ServerCounts {
  total: number;
  train: number;
  val: number;
  test: number;
  unlabeled: number;
  labels: Record<string, number>;
  /** 만든 순서의 이름표. labels는 숫자로 된 이름이 앞으로 오므로 순서로 쓰지 않는다. /photos/counts만 준다 */
  labelOrder?: string[] | null;
  /** 아직 확인하지 않은 가져온 이름표마다의 사진 수. /photos/counts만 준다 */
  importedLabels?: Record<string, number> | null;
}

export interface ServerPhotoPage {
  items: ServerPhoto[];
  nextCursor: string | null;
  counts: ServerCounts | DetectionCounts | AnomalyReadiness | SegmentationCounts;
  duplicateCount: number;
}

export interface ServerTimeEstimate {
  elapsedSeconds?: number | null;
  remainingSeconds?: number | null;
  basis: 'pace' | 'history' | 'estimating' | 'unmeasured' | 'finishing' | 'stopping' | 'done';
  finishedCandidates?: number | null;
  totalCandidates?: number | null;
}

export interface ServerJob {
  engineStage?: string | null;
  splitCounts?: { train: number; val: number; test: number } | null;
  validationOnly?: boolean | null;
  createdBy?: string | null;
  id: string;
  projectId: string;
  kind: 'import' | 'training';
  state: ServerJobState;
  stage: 'waiting' | 'preparing' | 'training' | 'indexing' | 'finishing' | string;
  elapsedSeconds?: number | null;
  /** 학습: 서버가 잰 남은 시간 (backend/api/v2/progress_estimate.py) */
  timeEstimate?: ServerTimeEstimate | null;
  epoch?: number | null;
  epochs?: number | null;
  step?: number | null;
  steps?: number | null;
  device?: string | null;
  /** 대기 중일 때: 이 서버 전체 프로젝트의 앞선 학습 수와, 서버가 잰 기록이 있을 때만 그 학습들의 남은 시간(초) */
  trainingsAhead?: number | null;
  trainingsAheadSeconds?: number | null;
  /** 대기 중일 때 이유: no_free_gpu, insufficient_gpu_memory, gpu_concurrency_limit, gpu_inventory_unavailable */
  waitReason?: string | null;
  modelId?: string;
  cancel?: { requested: boolean; exitConfirmed: boolean; reservationReleased: boolean };
  import?: {
    added: number;
    skipped: { name: string; reason: string; sourceIndex?: number }[];
    /** 놓친 불량으로 기록된 사진과 같아 기록된 이름표나 표시로 받은 수 */
    recordedDefects?: number;
  };
  /** 가져오기: 이 요청으로 추가된 사진 */
  keptPhotoIds?: string[];
  receivedPaths?: string[] | null;
  error?: string;
  /** 실패 code (photo_integrity 등)와 원본 확인에 실패한 사진 */
  code?: string | null;
  photoIds?: string[] | null;
  /** 실패한 학습의 까닭 (서버가 내부 오류를 정해진 몇 가지로 줄인 것)과 관리자용 원문 */
  failure?: TrainingFailure | null;
  /** 학습 자료 준비의 진행: transferring은 {checked,total,estimatedSeconds}, verifying은 {checked,total} */
  progress?: { checked?: number; total?: number; estimatedSeconds?: number | null } | null;
}

export interface ServerMistake {
  photo: ServerPhoto | null;
  name: string;
  truth: string;
  prediction: string;
  confidence: number | null;
  summary: string;
  /** 평가할 때의 양품 이름표로 정한 오판정의 종류. 양품을 정하지 않은 모델과 이전 서버에는 없다 */
  kind?: 'missed' | 'falseAlarm' | 'other';
}

export interface ServerEvaluation {
  currentLabels?: ModelResultsResponse['currentLabels'];
  modelId: string;
  split: 'val' | 'test';
  usedForSelection: boolean;
  correct: number;
  total: number;
  mistakes: ServerMistake[];
  confusion: { labels: string[]; cells: number[][] } | null;
  evaluatedAt?: string | null;
  stale?: boolean;
  /** 양품/불량 분류: 지금 목표로 판단한 자동 합격의 근거 (이전 서버) */
  validationPolicy?: Record<string, unknown> | null;
  /** 요청한 모델의 운영 근거 (지금 프로젝트 목표 적용). 있으면 validationPolicy보다 먼저 쓴다 */
  operatingEvidence?: Record<string, unknown> | null;
  /** 분류 모델이 본 곳을 물을 수 있는 검증·시험 사진 (그 모델이 지도를 만들 수 있을 때만) */
  explanationPhotos?: ModelResultsResponse['explanationPhotos'];
  /** 저장한 평가가 검사와 다른 방향으로 읽은 사진 (이전에 평가한 분류 모델에만) */
  evaluationOrientation?: ModelResultsResponse['evaluationOrientation'];
  evaluationRequired?: ModelResultsResponse['evaluationRequired'];
}

export interface ServerJudgment {
  /** 모델은 합격으로 보았으나 자동 합격이 보류된 사진 */
  heldModelGood?: boolean;
  reason?: string | null;
  modelId: string;
  name: string;
  prediction: string;
  confidence: number | null;
  verdict: 'OK' | 'NG' | 'REVIEW' | null;
}

export interface ServerProjectDeleted {
  deleted: string;
  name: string;
  recoverable: false;
  complete: boolean;
  removed: {
    photos: number;
    models: number;
    trainingRuns: number;
    imports: number;
    bytes: number;
  };
}

export interface DetectionCounts {
  total: number;
  reviewed: number;
  boxesPerClass: Record<string, number>;
  reviewedBoxesPerClass?: Record<string, number>;
  train: number;
  val: number;
  ready: boolean;
  code: string | null;
  reason: string | null;
  warnings: { cls: string; count: number }[];
}

export interface DetectionPhoto extends ServerPhoto {
  width: number;
  height: number;
  originalUrl: string | null;
  reviewed: boolean;
  revision: number;
  boxes: Box[];
}

interface EvaluationBox extends Omit<Box, 'id'> {
  confidence: number | null;
  /** 회전 박스 모델: 후보의 축 확신도(보정된 확률이 아니다)와 부호 있는 머리 점수 */
  axisConfidence?: number;
  headScore?: number;
}

export interface DetectionEvaluation {
  /** 박스 수 한도 때문에 결과가 잘린 경우 위치 성적에 사용할 수 없다. */
  countsComplete?: boolean;
  truncatedPhotos?: number;
  legacyModel?: boolean;
  manifestDigest?: string | null;
  defectivePhotos?: number;
  photosWithMatchedDefect?: number;
  split: 'val' | 'test';
  usedForSelection: boolean;
  totalPhotos: number;
  stale?: boolean;
  /** 읽을 수 없는 평가에서는 서버가 이 항목을 뺀다 */
  perClass?: Record<string, { found: number; missed: number; false: number }>;
  family?: string;
  orientedMetrics?: OrientedMetrics;
  /** 학습에 실제로 쓴 설정 (model_meta). pretrained가 false이면 사전 학습 파일 없이 학습했다 */
  trainingOptions?: Record<string, unknown> | null;
  /** 검증 재현율: 사진 단위(정답 위치를 하나 이상 찾은 불량 사진)와 정답 박스 단위. 이전 서버는 없다 */
  validationRecall?: ValidationRecall | null;
  recallFirstSorting?: {
    defects: number;
    good: number;
    goodSaved: number;
    threshold: number;
  } | null;
  /** 사전 학습 파일을 썼는지와 쓰지 못한 이유. 이전 서버는 없다 */
  pretrainedRequired?: boolean;
  /** 검출·분할: 이 모델로 검사할 수 없는 이유 (서버 localization_gate.inspection_refusal). null이면 검사할 수 있다 */
  inspectionRefusal?: InspectionRefusal | null;
  pretrainedWeights?: PretrainedWeights | null;
  mistakes: {
    photoId: string;
    name: string;
    width: number;
    height: number;
    truthBoxes?: Box[] | null;
    missed: EvaluationBox[];
    false: EvaluationBox[];
  }[];
}

export interface DetectionJudgment {
  name: string;
  width: number;
  height: number;
  boxes: EvaluationBox[];
  verdict: 'OK' | 'NG' | 'REVIEW';
  heldModelGood?: boolean;
  reason?: string | null;
  truncated?: boolean;
  /** 회전 박스 모델만 */
  alignment?: AlignmentVerdict;
  /** 방향 있음 프로젝트의 회전 박스 모델만. 360° 정방향은 승인되지 않아 항상 REVIEW다. */
  upright?: AlignmentVerdict;
}

/** 영역 분할 */
export interface SegmentationCounts {
  total: number;
  reviewed: number;
  photosPerClass: Record<string, number>;
  train: number;
  val: number;
  test: number;
  ready: boolean;
  code: string | null;
  reason: string | null;
  warnings: { cls: string; count: number }[];
}

export interface SegmentationServerPhoto extends ServerPhoto {
  width: number;
  height: number;
  originalUrl: string | null;
  maskUrl: string;
  labelMeUrl?: string;
  maskClasses: string[];
  defectPixels?: Record<string, number> | null;
  revision: number;
  reviewed: boolean;
}
