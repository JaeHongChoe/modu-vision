/** 고급 학습 · 모델 목록 · 후보 시험 · 비교 화면 계약. 서버 계약은 docs/rebuild/training-options.md. */
import type { SynthesisSettings } from '../domain/synthesis';
import type {
  CurrentEvaluation,
  HeldOutOutlook,
  EvaluationRequired,
  InspectionRefusal,
  ModelTiming,
  ModelUse,
  TrainingFailure,
} from './generated';
import type { SingleReason, TrainingFromNothing } from './types';

export type LicenceStatus = 'approved' | 'unresolved' | string;

export interface Licence {
  status: LicenceStatus;
  name: string | null;
  source: string | null;
}

/** 서버가 알려 주는 설정 범위: [최소, 최대] 숫자 범위이거나 허용값 목록이다. 모르는 항목도 그대로 둔다. */
export type OptionRange = number[] | string[];

export type DefaultValue = number | string | boolean | number[] | null;

/** 회전 박스를 학습하는 검출 모델 두 가지 (카탈로그의 oriented_yolox_tiny, rfdetr_nano_obb) */
export const isOrientedModel = (model: string | null | undefined): boolean =>
  model === 'oriented_yolox_tiny' || model === 'rfdetr_nano_obb';

/** 이름이 patch_로 시작하는 모델은 위치 후보를 찾는 실험용 패치 모델이고, 회전 박스 모델도 실험용이다. */
export const isPatchModel = (model: string | null | undefined): boolean =>
  Boolean(model?.startsWith('patch_'));
export const isExperimentalModel = (model: string | null | undefined): boolean =>
  isPatchModel(model) || isOrientedModel(model);

export interface CatalogueModel {
  model: string;
  /** 결함 생성을 지원하는 모델(패치·분할)만: 생성 방법과 범위를 설명하는 JSON Schema */
  synthesis?: unknown;
  /** 서버가 주는 사람이 읽는 이름. 없으면 화면이 한국어 이름을 붙인다. */
  displayName?: string | null;
  /**
   * 설정 이름 → 서버의 기본값. 사진의 모양이나 데이터로 정해져 미리 확정할 수 없는 값은 null이고,
   * 그때만 화면이 "서버가 정함"이라고 한다. 분할 비율은 [학습, 검증, 시험] 배열이다.
   */
  defaults?: Record<string, DefaultValue> | null;
  /** 검출 모델만: 파일이나 이전 모델에서 시작할 때 개선 없이 기다릴 회차. 처음부터 학습하면 최대 회차와 같다 */
  patienceWithWeights?: number | null;
  /** 분류 모델만: 사전 학습 없이 시작할 때 서버가 정하는 길이 (backend/api/v2/scratch_recipe.py) */
  fromNothing?: {
    photos: number;
    labels: number;
    rounds: number;
    batchSize: number;
    minimumSteps: number;
  } | null;
  typicalUse: string;
  /** 합격선을 정할 수 없는 분류 모델: 학습 전에 보일 한 문장 */
  passLineNotice?: string | null;
  engineAvailable: boolean;
  trainable: boolean;
  ranges: Record<string, OptionRange>;
  codeLicence: Licence;
  weightLicence: Licence;
  pretrainedAvailable: boolean;
  pretrainedChoices: boolean[];
  warmStart: boolean;
  /** 증강 단계 이름 → 설명. 정상 참조에는 없다. */
  augmentationLevels: Record<string, string> | null;
  /** 생성한 사진으로 잰 CPU 추론 */
  measurement: {
    inputSize: number;
    msPerPhoto: number;
    sizeBytes: number;
    device: string;
    photoSize: [number, number];
    warmup: number;
    repeats: number;
  } | null;
}

export interface TrainingCatalogue {
  task: string;
  default: string;
  models: CatalogueModel[];
  /** 후보를 정하지 않은 후보 시험을 서버가 받지 않을 때 그 까닭과 할 일 */
  searchRefusal?: string | null;
}

/** 고급 설정. 보내는 값만 서버가 바꾸고 나머지는 기본값이다. */
export interface AdvancedOptions {
  model?: string;
  splitRatios?: [number, number, number];
  inputSize?: number;
  /** 검출·분할: 사진을 겹치는 조각으로 나눠 학습·판정한다 (원본 픽셀). 0이면 사진 전체 */
  tileSize?: number;
  /** 조각끼리 겹치는 폭 (원본 픽셀). 타일보다 작아야 한다 */
  tileOverlap?: number;
  epochs?: number;
  patience?: number;
  batchSize?: number;
  learningRate?: number;
  seed?: number;
  augmentation?: string;
  featureBudget?: 1 | 2;
  classWeights?: Record<string, number>;
  pretrained?: boolean;
  warmStart?: string;
  /** 이상 영역: 사진 전체·타일·함께 중 무엇으로 학습·판정할지. auto는 서버가 사진 크기로 고른다 */
  inputMode?: 'auto' | 'whole' | 'tile' | 'combined';
  /** 실험용 패치 모델: 타일 한 변(픽셀) */
  patchSize?: number;
  /** 실험용 패치 모델: 타일을 옮기는 간격(픽셀) */
  stride?: number;
  /** 실험용 패치 모델: 끝에서부터 함께 조정할 블록 수 */
  unfreezeBlocks?: number;
  /** 결함 생성 학습(패치 모델·영역 분할). 생략하면 기존 학습이다. 빈 객체는 패치 모델의 합성 전용 학습이다. */
  synthesis?: SynthesisSettings;
}

/** 저장된 평가 기록의 요약. 시험을 새로 하지 않고 읽은 값이라 없는 항목은 null이다. */
export interface MetricSummary {
  earlierMissed?: number | null;
  earlierMissedLocations?: number | null;
  total: number | null;
  correct?: number | null;
  failed?: number | null;
  wrong?: number | null;
  /** 불량을 양품으로 오분류한 사진. 재검으로 보낸 사진도 포함한다. */
  misclassifiedDefects?: number | null;
  /** 놓친 불량: 모델이 합격으로 볼 불량 사진 */
  missed?: number | null;
  /** 검출·분할만: 불량 위치를 찾지 못한 불량 사진 (놓친 불량과 따로 센다) */
  missedLocations?: number | null;
  falseRejects?: number | null;
  review?: number | null;
  /** 시험 사진 기록을 다시 계산하지 못한 경우 대조하지 못한 사진 수. 이때 숫자는 저장된 기록이다. */
  notRecomputed?: number | null;
}

export interface ModelListItem {
  modelUse?: ModelUse | null;
  filesUnreadable?: boolean | null;
  inputFormatBlocked?: boolean;
  id: string;
  /** 서버가 지은 표시 이름(사용자가 붙인 이름 우선, 기본은 레시피 이름과 학습 시각). 이전 서버는 없다. */
  displayName?: string | null;
  /** 모델 종류(레시피 또는 백본). 이전 모델은 비어 있을 수 있다. */
  model: string | null;
  speed: string | null;
  /** 만든 시각 (Unix 초) */
  createdAt: number;
  /** 같은 사진·이름표·분할로 학습했는지 가리는 값. 같은 값끼리만 비교할 수 있다. */
  splitDigest: string | null;
  /** 이어 학습에 쓸 수 있는 가중치가 있다 */
  warmStart: boolean;
  /** 사용자가 붙인 이름과 메모 */
  name: string | null;
  note: string | null;
  /** 학습 때 기록한 설정과 사진 분할 장수. 이전 모델은 null이다. */
  trainingOptions: Record<string, unknown> | null;
  splitCounts: { train: number; val: number; test: number } | null;
  /** 후보 시험이 만든 모델이면 그 시험의 번호. validationOnly이면 검증 사진으로만 평가한 후보다. */
  searchId: string | null;
  validationOnly: boolean;
  /** 놓친 불량으로 기록되었으나 학습 때 프로젝트에 없던 사진 수. 첫 결과에는 없고 비교와 다시 평가에는 들어간다. null: 세지 않았다 */
  recordedMissesLeftOut?: number | null;
  learningCheckFailed?: boolean;
  /** 읽을 수 없는 부분이 있는 저장된 평가. 결과 화면의 unreadResults와 같다 */
  unreadResults?: ('training' | 'reevaluation' | 'comparison')[] | null;
  /** 학습 당시 저장한 양품 역할입니다. 현재 프로젝트 설정만으로 추정하지 않습니다. */
  recordedClassificationMode?: 'sorting' | 'inspection' | null;
  /** 현재 양품 역할을 이 모델에 적용한 결과입니다. 시험 사진은 채점하지 않습니다. */
  currentClassificationMode?: 'sorting' | 'inspection' | null;
  /** 목록에 남긴 시험 성적과 별개로 확인된 시험 사진 사용 기록입니다. */
  testPhotoUses?: ('comparison' | 'enhancement')[] | null;
  metrics: { val: MetricSummary | null; test: MetricSummary | null };
  /** 저장된 평가가 검사와 같은 방향으로 읽었다는 근거가 없다. 이때 metrics에는 장수만 있다. */
  currentEvaluation?: CurrentEvaluation | null;
  evaluationRequired?: EvaluationRequired | null;
  /** 학습할 때 고정한 사진·이름표·분할 기록. 없거나 legacyModel이면 기록 없는 이전 모델이다. */
  manifestDigest?: string | null;
  legacyModel?: boolean;
  /** 사전 학습 사용 여부와 별개로 운영 승인 기록을 확인하지 못한 경우입니다. */
  pretrainedRequired?: boolean;
  /** 검출·분할: 이 모델로 검사할 수 없는 이유 (서버 localization_gate.inspection_refusal). null이면 검사할 수 있다 */
  inspectionRefusal?: InspectionRefusal | null;
  /** 검출·영역 분할: 사전 학습 파일을 썼는지와 쓰지 못한 이유. 이전 서버·다른 작업은 없다 */
  pretrainedWeights?: {
    used: boolean;
    reason: 'file_missing' | 'hash_mismatch' | 'disabled' | 'server_disabled' | null;
  } | null;
  /** 이 서버에서 잰 한 장 처리 시간(장치·사진 크기 포함). 잰 적이 없거나 이전 서버면 없다 */
  timing?: ModelTiming | null;
}

export interface ModelList {
  items: ModelListItem[];
  /** 파일 정리가 남은 모델 번호별로 서버가 삭제를 기록한 시각 */
  pendingCleanup?: Record<string, string>;
  activeModelId: string | null;
}

export type SearchState = 'queued' | 'running' | 'stopping' | 'stopped' | 'done' | 'failed';
export type CandidateState = 'queued' | 'training' | 'done' | 'failed' | 'cancelled';

export interface CandidateValidation {
  modelId: string;
  /** 서버가 비교에 쓴 사진 수. 옛 기록에는 없을 수 있습니다. */
  total?: number;
  /** 자동 학습에서 실제로 비교한 검증 기록. 이전 서버에는 없을 수 있다. */
  flaggedGood?: number | null;
  locationHits?: number | null;
  sufficientLocalization?: boolean | null;
  /** 검출 박스 한도 초과로 점수를 매길 수 없던 사진 */
  failed?: number | null;
  /** 양불 모델 비교에 쓴 학습 당시 정답에 따른 불량 사진 수 */
  defects?: number | null;
  /** 양품으로 오분류한 불량 사진 수. 확신도가 낮아 재검한 사진도 포함한다. */
  misclassifiedDefects?: number | null;
  missed: number | null;
  falseRejects: number | null;
  review: number;
  /** review의 두 부분: 모델이 확신하지 못한 사진과 보류한 합격 후보. 더해서 review가 될 때만 서버가 준다 */
  modelReview?: number | null;
  heldPasses?: number | null;
  /** 보류를 넣지 않은 재검. review와 다를 때만 서버가 준다 */
  recordedReview?: number | null;
  wrong: number | null;
  msPerPhoto: number | null;
  /** msPerPhoto를 잰 조건(장치·사진 크기·장수). 이전 서버나 사진을 판정하지 않은 비교는 없다 */
  timing?: ModelTiming | null;
  sizeBytes: number;
  /** 비교(모델 나란히 보기)에서만: 사진마다 이 모델의 판정. 이전 서버와 검증 전용 후보는 없다 */
  photos?: ComparedCall[] | null;
}

/** 비교한 사진 하나에 대한 모델 하나의 판정 */
export interface ComparedCall {
  photoId: string;
  /** 운영에서의 판정 (자동 합격 보류 적용) */
  verdict: 'OK' | 'NG' | 'REVIEW' | null;
  /** 자동 합격 보류 전 판정 */
  modelVerdict: 'OK' | 'NG' | 'REVIEW' | null;
  /** 0~1: 분류의 확신도, 검출·분할의 가장 높은 박스·영역 점수 */
  score: number | null;
  /** 이상 점수는 확률로 변환하지 않는다. */
  anomalyScore?: number | null;
  /** 원본 패치 모델은 후보 안의 최고 점수와 별도로 사진 점수를 기준과 비교한다. */
  patchScore?: number | null;
  patchThreshold?: number | null;
  /** 저장한 판정 기준에서 자동 합격 보류 전에 합격 후보가 된 불량 */
  missed?: boolean | null;
  /** 판정 기준과 관계없이 양품으로 오분류한 불량 */
  misclassifiedDefect?: boolean | null;
  prediction?: string | null;
  boxes?:
    | {
        x: number;
        y: number;
        w: number;
        h: number;
        cls?: string | null;
        confidence?: number | null;
      }[]
    | null;
  regions?: number | null;
}

/** 비교한 사진: 정답은 첫 모델이 학습할 때의 이름표 */
export interface ComparedPhoto {
  id: string;
  name: string;
  defective: boolean | null;
  truth: string[];
  width?: number | null;
  height?: number | null;
  thumbnailUrl?: string | null;
  previewUrl?: string | null;
}

export interface SearchCandidate {
  options: AdvancedOptions;
  jobId: string | null;
  state: CandidateState;
  error?: string;
  /** 실패한 후보의 까닭 (서버가 정해진 몇 가지로 줄인 것, 원문은 관리자에게만) */
  failure?: TrainingFailure | null;
  /** 학습 중인 후보의 진행 (기존 학습 작업의 단계·회차) */
  progress?: {
    engineStage?: string | null;
    state: string;
    stage: string;
    waitReason?: string | null;
    epoch: number | null;
    epochs: number | null;
    step: number | null;
    steps: number | null;
    device: string | null;
    cancel?: { requested: boolean; exitConfirmed: boolean; reservationReleased: boolean };
    /** 이 후보 학습의 지난 시간과 서버가 잰 남은 시간 */
    elapsedSeconds?: number | null;
    timeEstimate?: SearchTimeEstimate | null;
  };
  validation?: CandidateValidation;
  /** 서버가 다시 시작되어 이 후보를 처음부터 다시 학습할 때의 안내 */
  note?: string;
  restarts?: number;
}

/** 후보 시험·자동 학습 전체의 지난 시간과 남은 시간 (서버가 잰 값, backend/api/v2/progress_estimate.py) */
export interface SearchTimeEstimate {
  elapsedSeconds?: number | null;
  remainingSeconds?: number | null;
  basis: 'pace' | 'history' | 'estimating' | 'unmeasured' | 'finishing' | 'stopping' | 'done';
  finishedCandidates?: number | null;
  totalCandidates?: number | null;
}

export interface SearchJob {
  automatic?: boolean;
  id: string;
  state: SearchState;
  /** 시작을 시도한 후보 수 */
  runs: number;
  /** 실행 예산 */
  maxRuns: number;
  candidates: SearchCandidate[];
  selectedModelId: string | null;
  error: string | null;
  /** 실패한 탐색의 까닭 (서버가 정해진 몇 가지로 줄인 것, 원문은 관리자에게만) */
  failure?: TrainingFailure | null;
  /** 순위는 항상 검증 사진으로만 정한다 */
  usedForSelection: boolean;
  /** 자동 학습의 후보가 하나뿐인 까닭 (분류). 이전 기록과 다른 까닭에는 없다. */
  singleReason?: SingleReason | null;
  /** 시작부터 지금(끝났으면 끝날 때)까지 */
  elapsedSeconds?: number | null;
  timeEstimate?: SearchTimeEstimate | null;
}

export interface SearchInput {
  automatic?: boolean;
  maxRuns: number;
  candidates?: AdvancedOptions[];
  confirmations?: 'pretrained_required'[];
}

/** 학습 시작 전 점검 (POST /training/preflight). 메모리를 예약하거나 학습 작업을 만들지 않는다. */
export interface TrainingPreflight {
  fromNothing?: TrainingFromNothing | null;
  /** 입력한 비율로 계산한 시험 불량 수 (첫 학습 전에만 쓴다) */
  heldOutOutlook?: HeldOutOutlook | null;
  /** 이 설정으로 학습할 모델에 합격선을 정할 수 없을 때의 한 문장 */
  passLineNotice?: string | null;
  initializationWarning?: string | null;
  device: string;
  /**
   * cpu: GPU를 쓰지 않아 점검할 것이 없다, not_estimated: 이 모델에는 추정식이 없다,
   * fits: 남은 메모리에 들어간다, insufficient: 들어가지 않는다 (시작하면 서버가 거절한다)
   */
  status: 'cpu' | 'not_estimated' | 'fits' | 'insufficient';
  serverMemory?: TrainingPreflight['memory'];
  memory: {
    estimatedBytes: number;
    availableBytes: number;
    limitBytes: number;
    fits: boolean;
  } | null;
}

/** 후보 한 개의 학습 시간 어림 (POST /training/estimate?validationOnly=true) */
export interface CandidateEstimate {
  estimatedSeconds: number | null;
  /** samples: 이 서버에서 같은 조건으로 끝난 학습. 다른 프로젝트의 학습이면 jobId가 null이다 */
  basis: { samples: readonly { jobId?: string | null; seconds?: number }[] } | null;
  /** 이 후보가 사전 학습 파일 없이 처음부터 학습할 때만: 단일 학습의 시작 전 안내와 같은 사실 */
  fromNothing?: TrainingFromNothing | null;
}

/**
 * 자동 학습 전체의 시간 어림 (POST /training/estimate?automaticRuns=N). 서버가 이번에 돌릴 후보를 정하고,
 * 모든 후보에 같은 조건의 기록이 있을 때만 더한다. 하나라도 없으면 null이다.
 */
export interface AutomaticEstimate {
  estimatedSeconds: number | null;
  /** automaticRuns: 더한 후보의 수 */
  basis: { automaticRuns: number; shortest: number; longest: number } | null;
}

export type { ModelDescription as ModelDescriptionPatch } from './generated';

export interface ModelDescription {
  id: string;
  name: string | null;
  note: string | null;
}

export interface ModelComparison {
  /** 비교에 쓴 사진: val(검증)이면 모델을 고르는 데 쓰인 숫자다 */
  split: 'val' | 'test';
  splitDigest: string;
  usedForSelection: boolean;
  /** 시험 사진이 자동 합격 보류 판단에도 쓰였다 (분할·이상 영역) */
  usedForPassPolicy: boolean;
  total: number;
  /** 비교한 사진 ID들의 해시. 같은 사진 집합으로 비교했는지 확인할 때 쓴다. */
  photoIdsHash?: string;
  models: (CandidateValidation & { photoIdsHash?: string })[];
  /**
   * same_manifest: 같은 학습 자료와 설정. same_photos: 같은 시험 사진을 각 모델이 학습할 때의 이름표로 평가.
   * 이전 서버는 주지 않는다.
   */
  comparability?: 'same_manifest' | 'same_photos' | string | null;
  /** 모델마다 정답 이름표가 다른 시험 사진 수 */
  differentLabelPhotos?: number | null;
  /** false면 정답이 서로 달라 우열을 매기지 않는다 */
  rankingAllowed?: boolean | null;
  /** 사진별 비교에 쓰는 비교 사진 (이전 서버는 없다) */
  photos?: ComparedPhoto[] | null;
}

/** 서버는 실행을 요청한 후보를 training으로 분류하며 실제 장치 배정 여부는 자식 작업에 있습니다. */
export const waitingCandidate = (candidate: SearchCandidate) =>
  candidate.state === 'training' && candidate.progress?.state === 'queued';

export const isActiveSearch = (s: SearchState): boolean =>
  s === 'queued' || s === 'running' || s === 'stopping';
