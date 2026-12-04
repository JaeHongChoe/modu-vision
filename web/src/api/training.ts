/** 고급 학습 · 모델 목록 · 후보 시험 · 비교 화면 계약. 서버 계약은 docs/rebuild/training-options.md. */
import type { SynthesisSettings } from '../domain/synthesis';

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
export const isExperimentalModel = (model: string | null | undefined): boolean =>
  Boolean(model?.startsWith('patch_')) || isOrientedModel(model);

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
  typicalUse: string;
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
  total: number | null;
  correct?: number | null;
  failed?: number | null;
  wrong?: number | null;
  missed?: number | null;
  falseRejects?: number | null;
  review?: number | null;
}

export interface ModelListItem {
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
  metrics: { val: MetricSummary | null; test: MetricSummary | null };
  /** 학습할 때 고정한 사진·이름표·분할 기록. 없거나 legacyModel이면 기록 없는 이전 모델이다. */
  manifestDigest?: string | null;
  legacyModel?: boolean;
  /** 검출·영역 분할: 사전 학습 파일을 썼는지와 쓰지 못한 이유. 이전 서버·다른 작업은 없다 */
  pretrainedWeights?: {
    used: boolean;
    reason: 'file_missing' | 'hash_mismatch' | 'disabled' | null;
  } | null;
}

export interface ModelList {
  items: ModelListItem[];
  activeModelId: string | null;
}

export type SearchState = 'queued' | 'running' | 'stopping' | 'stopped' | 'done' | 'failed';
export type CandidateState = 'queued' | 'training' | 'done' | 'failed' | 'cancelled';

export interface CandidateValidation {
  modelId: string;
  missed: number | null;
  falseRejects: number | null;
  review: number;
  wrong: number | null;
  msPerPhoto: number | null;
  sizeBytes: number;
}

export interface SearchCandidate {
  options: AdvancedOptions;
  jobId: string | null;
  state: CandidateState;
  error?: string;
  /** 학습 중인 후보의 진행 (기존 학습 작업의 단계·회차) */
  progress?: {
    state: string;
    stage: string;
    epoch: number | null;
    epochs: number | null;
    step: number | null;
    steps: number | null;
    device: string | null;
    cancel?: { requested: boolean; exitConfirmed: boolean; reservationReleased: boolean };
  };
  validation?: CandidateValidation;
}

export interface SearchJob {
  id: string;
  state: SearchState;
  /** 시작을 시도한 후보 수 */
  runs: number;
  /** 실행 예산 */
  maxRuns: number;
  candidates: SearchCandidate[];
  selectedModelId: string | null;
  error: string | null;
  /** 순위는 항상 검증 사진으로만 정한다 */
  usedForSelection: boolean;
}

export interface SearchInput {
  maxRuns: number;
  candidates?: AdvancedOptions[];
}

/** 학습 시작 전 점검 (POST /training/preflight). 메모리를 예약하거나 학습 작업을 만들지 않는다. */
export interface TrainingPreflight {
  initializationWarning?: string | null;
  device: string;
  /**
   * cpu: GPU를 쓰지 않아 점검할 것이 없다, not_estimated: 이 모델에는 추정식이 없다,
   * fits: 남은 메모리에 들어간다, insufficient: 들어가지 않는다 (시작하면 서버가 거절한다)
   */
  status: 'cpu' | 'not_estimated' | 'fits' | 'insufficient';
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
  basis: object | null;
}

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
  models: (CandidateValidation & { total?: number; photoIdsHash?: string })[];
  /**
   * same_manifest: 같은 학습 자료와 설정. same_photos: 같은 시험 사진을 각 모델이 학습할 때의 이름표로 평가.
   * 이전 서버는 주지 않는다.
   */
  comparability?: 'same_manifest' | 'same_photos' | string | null;
  /** 모델마다 정답 이름표가 다른 시험 사진 수 */
  differentLabelPhotos?: number | null;
  /** false면 정답이 서로 달라 우열을 매기지 않는다 */
  rankingAllowed?: boolean | null;
}

export const isActiveSearch = (s: SearchState): boolean =>
  s === 'queued' || s === 'running' || s === 'stopping';
