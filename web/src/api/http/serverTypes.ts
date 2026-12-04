import type { InputChanges, PretrainedWeights, ValidationRecall } from '../generated';
import type { EffectiveAccess } from '../generated';
import type { AnomalyReadiness } from '../anomaly';
import type { Box } from '../types';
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
  reviewThreshold?: number;
  activeModelId?: string | null;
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
  /** 목표 미검률·확인할 양품 비율 (분류·이상 영역) */
  missRateTarget?: number | null;
  targetReviewShare?: number | null;
  /** 서버가 기록한 샘플 표지 (이름을 바꿔도 유지된다) */
  sample?: boolean;
}

export interface ServerPhoto {
  id: string;
  name: string;
  thumbnailUrl: string;
  label: string | null;
  split: ServerSplit | null;
  duplicateOf?: string;
  originalUrl?: string;
  groupKey?: string | null;
  /** 크게 보기용 JPEG (긴 변 2048px, EXIF 회전 적용). 오래된 서버는 주지 않는다. */
  previewUrl?: string;
  width?: number | null;
  height?: number | null;
}

export interface ServerCountsOnly {
  counts: ServerCounts | DetectionCounts | AnomalyReadiness | SegmentationCounts;
  duplicateCount: number;
}

export interface ServerEstimate {
  initializationWarning?: string;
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
}

export interface ServerPhotoPage {
  items: ServerPhoto[];
  nextCursor: string | null;
  counts: ServerCounts | DetectionCounts | AnomalyReadiness | SegmentationCounts;
  duplicateCount: number;
}

export interface ServerJob {
  createdBy?: string | null;
  id: string;
  projectId: string;
  kind: 'import' | 'training';
  state: ServerJobState;
  stage: 'waiting' | 'preparing' | 'training' | 'indexing' | 'finishing' | string;
  elapsedSeconds?: number | null;
  epoch?: number | null;
  epochs?: number | null;
  step?: number | null;
  steps?: number | null;
  device?: string | null;
  /** 대기 중일 때 이유: no_free_gpu, insufficient_gpu_memory, gpu_concurrency_limit, gpu_inventory_unavailable */
  waitReason?: string | null;
  modelId?: string;
  cancel?: { requested: boolean; exitConfirmed: boolean; reservationReleased: boolean };
  import?: { added: number; skipped: { name: string; reason: string }[] };
  /** 가져오기: 이 요청으로 추가된 사진 */
  keptPhotoIds?: string[];
  error?: string;
  /** 실패 code (photo_integrity 등)와 원본 확인에 실패한 사진 */
  code?: string | null;
  photoIds?: string[] | null;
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
}

export interface ServerEvaluation {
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
}

export interface ServerJudgment {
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
  originalUrl: string;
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
  defectivePhotos?: number;
  photosWithMatchedDefect?: number;
  split: 'val' | 'test';
  usedForSelection: boolean;
  totalPhotos: number;
  stale?: boolean;
  perClass: Record<string, { found: number; missed: number; false: number }>;
  family?: string;
  orientedMetrics?: OrientedMetrics;
  /** 학습에 실제로 쓴 설정 (model_meta). pretrained가 false이면 사전 학습 파일 없이 학습했다 */
  trainingOptions?: Record<string, unknown> | null;
  /** 검증 재현율: 사진 단위(정답 위치를 하나 이상 찾은 불량 사진)와 정답 박스 단위. 이전 서버는 없다 */
  validationRecall?: ValidationRecall | null;
  /** 사전 학습 파일을 썼는지와 쓰지 못한 이유. 이전 서버는 없다 */
  pretrainedWeights?: PretrainedWeights | null;
  mistakes: {
    photoId: string;
    name: string;
    width: number;
    height: number;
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
  originalUrl: string;
  maskUrl: string;
  labelMeUrl?: string;
  maskClasses: string[];
  revision: number;
  reviewed: boolean;
}
