import type { DenseReading } from '../domain/denseReading';
import type { fieldService } from './field';
import type { SmartTools } from './smart';
import type { LabelQueue } from './generated';
import type { ProjectAccessApi } from './projectAccess';
import type { EffectiveAccess } from './generated';
import type { PassEvidence } from './passEvidence';
import type { MemberAllowances, FieldSettings } from './generated';

export type { FieldSettings };
/**
 * 화면이 필요로 하는 모든 것의 계약. 화면과 훅은 이 파일의 타입만 안다.
 * 가짜 어댑터(api/fake)와 나중의 실제 백엔드 어댑터가 같은 `Api`를 구현한다.
 */

import type { AnomalyPrediction, AnomalyReadiness, AnomalyResults, OverrideInput } from './anomaly';
import type {
  DecisionGuard,
  InspectionArchiveFilter,
  InspectionCopy,
  InspectionFolders,
  InspectionRow,
  InspectionRowPage,
  InspectionRowQuery,
  InspectionRun,
  InspectionSource,
  InspectionVerdict,
  PatchCandidate,
} from './inspection';
import type { ModelPackage } from './modelPackage';
import type { Rotated } from '../domain/rotated';
import type { SynthesisCounts, SynthesisSettings } from '../domain/synthesis';
import type { AlignedCrop, OrientedJudgment, OrientedMetrics } from './oriented';
import type { PrelabelApi } from './prelabel';
import type { SiteApi } from './site';
import type {
  AdvancedOptions,
  CandidateEstimate,
  ModelComparison,
  ModelDescription,
  ModelList,
  SearchInput,
  SearchJob,
  TrainingCatalogue,
  TrainingPreflight,
} from './training';
import type {
  MaskEdit,
  MaskExport,
  MaskExportFormat,
  MaskInfo,
  SegmentationPrediction,
  SegmentationReadiness,
  SegmentationResults,
} from './segmentation';

export type TaskKind =
  'goodbad' | 'kinds' | 'location' | 'anomaly' | 'segmentation' | 'reading' | 'enhancement';
export type Tone = 'ok' | 'bad' | 'warn' | 'info' | 'plain';
export type Step = 'start' | 'data' | 'train' | 'result';

/* ---------- 사진 ---------- */
export interface Photo {
  id: string;
  file: string;
  /** 브라우저가 그대로 그릴 수 있는 주소 (실제 백엔드에서는 썸네일/원본 URL). */
  url: string;
  /** 같은 사진으로 의심되는 다른 사진의 id */
  duplicateOf?: string;
  original?: { url: string; width: number; height: number };
  /** 크게 보기용 주소 (없으면 original, 그것도 없으면 url) */
  preview?: string;
  groupKey?: string;
}

/** 사진 위에 덧그리는 표시. 좌표는 사진 크기에 대한 0~100 퍼센트. */
export interface Mark {
  shape: 'ellipse' | 'rect' | 'polygon';
  x: number;
  y: number;
  w: number;
  h: number;
  /** shape가 polygon일 때: 회전 박스의 꼭짓점 (퍼센트) */
  points?: { x: number; y: number }[];
  /** 회전 박스의 머리 쪽을 가리키는 화살표 (퍼센트): 중심 → 머리 쪽 끝 */
  head?: { from: { x: number; y: number }; to: { x: number; y: number } };
  tone: 'bad' | 'warn' | 'accent';
  dashed?: boolean;
  pattern?: 'dotted';
  label?: string;
}

/* ---------- 프로젝트 ---------- */
export type ProjectStatus = 'draft' | 'training' | 'cancelled' | 'trained';

export interface Project {
  access?: EffectiveAccess;
  id: string;
  name: string;
  task: TaskKind;
  status: ProjectStatus;
  /** 양품/불량 프로젝트에서 정상(양품)을 뜻하는 이름표. 없으면 이름표를 색으로 구분하지 않는다. */
  normalLabel: string | null;
  /** 지금까지 가 본 단계 (여정 머리글에서 눌러 돌아갈 수 있는 곳) */
  reached: Step[];
  jobId?: string;
  /** 결과·검사·패키지가 쓰는 모델. 지정하지 않았으면 null이고 가장 최근 학습 결과를 쓴다. */
  activeModelId?: string | null;
  /** 가장 최근 학습 결과의 모델 */
  latestModelId?: string | null;
  /** 가장 최근 후보 시험 (새로 열었을 때 진행을 되살린다) */
  latestSearchId?: string | null;
  /** 가장 최근 사전 박스 작업 (검출 프로젝트) */
  latestPrelabelJobId?: string | null;
  /** 검출: 회전 박스에 머리 방향(화살표)을 지정하는 프로젝트 설정. 기본은 끔. */
  directionEnabled?: boolean;
  /**
   * 지금의 판정 기준 (0~1). 새 판정·검사·패키지가 쓴다. 모델 결과의 기준은 학습 때 값으로 고정되므로
   * 기준을 고치는 화면은 이 값을 읽는다. 없으면(서버가 주지 않거나 기본값) 결과의 기준을 쓴다.
   */
  reviewThreshold?: number | null;
  /**
   * 이상 영역 찾기: 지금 기준에서의 자동 합격 보류 이유와 허용 기록 (프로젝트 상세의 validationPolicy).
   * 결과의 같은 값은 학습 때 기준의 것이라, 허용하고 끄는 자리는 이 값을 읽는다.
   */
  anomalyPolicy?: {
    reason: string | null;
    autoOkOverride: { actor: string; at: number; enabled?: boolean } | null;
  };
  /** 샘플로 시작한 프로젝트 (학습 시작까지 안내한다) */
  sample?: boolean;
  /**
   * 양품/불량 분류·이상 영역: 지금 목표로 다시 판단한 자동 합격의 근거 (프로젝트 상세의 validationPolicy).
   * 서버가 위험 상한을 계산하지 않는 이전 모델이면 null.
   */
  passEvidence?: PassEvidence | null;
  /** 목표 미검률 (0~1, 기본 0.05). 담당자가 바꾼다. */
  missRateTarget?: number;
  /** 이상 영역: 사람이 확인할 양품 비율 (0~1, 기본 0.1). 다음 학습부터 적용된다. */
  targetReviewShare?: number;
  /**
   * 학습 중인 모델과 사용 중인 모델의 학습 자료에 견준 지금의 차이 (서버의 inputChanges).
   * 없으면 서버가 알려 주지 않은 것이다.
   */
  inputChanges?: InputChange[];
}

/** 모델이 학습할 때 고정한 자료와 지금 사진·이름표의 차이 (사진 수) */
export interface InputChange {
  modelId: string;
  /** 학습 중인 모델 */
  running: boolean;
  /** 사용 중인 모델 */
  active: boolean;
  added: number;
  removed: number;
  edited: number;
  count: number;
}

export interface ProjectSummary {
  createdBy?: string;
  latestTrainingBy?: string;
  access?: EffectiveAccess;
  id: string;
  name: string;
  task: TaskKind;
  statusText: string;
  badge: { tone: Tone; text: string };
  resumeAt: 'data' | 'train' | 'result';
  /** 대표 사진. 아직 사진이 없는 프로젝트는 null */
  cover: Photo | null;
  /** 서버가 기록한 샘플 프로젝트 표지 */
  sample?: boolean;
}

export interface SampleInfo {
  /** 서버가 샘플 프로젝트를 만들 수 있다 (실제 서버는 GET /capabilities의 sampleProject) */
  available: boolean;
  name: string;
  photoCount: number;
  thumbs: Photo[];
}

export interface CreateProjectInput {
  task: TaskKind;
  name: string;
}

/* ---------- 사진과 이름표 ---------- */
export interface Label {
  id: string;
  name: string;
  tone?: 'ok' | 'bad';
  /** 지금 받아 둔 사진 (서버가 쪽으로 나눠 주면 앞쪽 일부일 수 있다) */
  photoIds: string[];
  /** 서버가 센 이 이름표의 전체 사진 수. 없으면 photoIds가 전부다. */
  count?: number;
}

export interface ClassificationDataset {
  kind: 'classification';
  anomaly?: AnomalyReadiness;
  photos: Record<string, Photo>;
  labels: Label[];
  unlabeled: string[];
  /** 서버가 센 이름표 없는 사진 수. 없으면 unlabeled가 전부다. */
  unlabeledCount?: number;
  /** 서버가 센 중복 사진 수. 없으면 사진의 duplicateOf로 센다. */
  duplicateCount?: number;
}

/**
 * 박스 좌표(x, y, w, h)는 사진 크기에 대한 0~100 퍼센트.
 * rotated가 있으면 회전 박스이고 그 좌표는 원본 픽셀이다 (x, y, w, h는 그 외접 사각형).
 */
export interface Box {
  id: string;
  cls: string;
  x: number;
  y: number;
  w: number;
  h: number;
  rotated?: Rotated;
}

export interface Annotation {
  reviewed: boolean;
  revision?: number;
  boxes: Box[];
}

export interface DetectionDataset {
  kind: 'detection';
  /** 보여 주는 순서대로 */
  photos: Photo[];
  classes: string[];
  annotations: Record<string, Annotation>;
  readiness?: {
    ready: boolean;
    reason: string | null;
    warnings: { cls: string; count: number }[];
    reviewed: number;
  };
  /**
   * 서버가 사진을 쪽으로 나눠 주는 동안의 이어 받기 상태. 편집기는 첫 쪽(과 첫 미확인 사진)을 받으면 바로 열리고
   * 나머지는 배경에서 받는다. fresh는 이번에 받은 앞쪽 사진 수이고 그 뒤는 직전에 받아 둔 사진이다(다시 읽는 동안
   * 목록이 줄었다 늘지 않게). total은 서버가 센 전체 사진 수.
   */
  more?: { cursor: string; total: number; fresh: number };
}

/** 영역 분할: 사진마다 결함 영역을 칠한 마스크가 있다. 마스크 좌표는 원본 픽셀이다. */
export interface SegmentationDataset {
  kind: 'segmentation';
  /** 보여 주는 순서대로. photo.original에 원본 주소와 크기가 있다. */
  photos: Photo[];
  /** 결함 종류 */
  classes: string[];
  masks: Record<string, MaskInfo>;
  readiness: SegmentationReadiness;
  /**
   * 서버가 사진을 쪽으로 나눠 주는 동안의 이어 받기 상태. 편집기는 첫 쪽(과 첫 미확인 사진)을 받으면 바로 열리고
   * 나머지는 배경에서 받는다. fresh는 이번에 받은 앞쪽 사진 수이고 그 뒤는 직전에 받아 둔 사진이다(다시 읽는 동안
   * 목록이 줄었다 늘지 않게). total은 서버가 센 전체 사진 수.
   */
  more?: { cursor: string; total: number; fresh: number };
}

export type Dataset = ClassificationDataset | DetectionDataset | SegmentationDataset;

/** 검출·분할 사진 한 쪽과 그다음 쪽의 커서 (마지막 쪽이면 null) */
export interface DatasetPage {
  dataset: DetectionDataset | SegmentationDataset;
  next: string | null;
}

/** 프로젝트를 지운 결과: 서버가 지운 양 (영구 삭제) */
export interface DeleteProjectResult {
  name: string;
  photos: number;
  models: number;
}

export interface ImportInput {
  /** 드롭 한 번마다 하나. 같은 요청을 다시 보낼 때 같은 키를 쓰면 사진이 두 번 들어가지 않는다. */
  idempotencyKey?: string;
  /** 끌어다 놓은 파일. 가짜 어댑터는 내용을 읽지 않는다. */
  files?: File[];
  /** 특정 이름표에 넣을 때 */
  labelId?: string;
  onProgress?: (progress: ImportProgress) => void;
  /** 업로드 취소. 취소하면 예외 대신 `cancelled: true`인 결과를 돌려준다. */
  signal?: AbortSignal;
}

export interface ImportProgress {
  /** 서버가 받아 들인 파일 수 (지금 묶음은 보낸 바이트만큼 더한다) */
  done: number;
  total: number;
  bytesDone?: number;
  bytesTotal?: number;
  /** 지금 올라가는 파일 */
  current?: string;
  /** 지금까지 실패한 파일 수 */
  failed?: number;
  /** sending: 보내는 중, checking: 보낸 묶음을 서버가 확인(색인)하는 중 */
  phase?: 'sending' | 'checking';
}

export interface FailedFile {
  /** 다시 보낼 때 쓰는 파일 (처음 정한 이름표 경로가 붙어 있다) */
  file: File;
  name: string;
  reason: string;
}

export interface ImportResult {
  added: number;
  /** 이름표 없는 칸으로 들어간 사진 수 */
  unlabeled: number;
  /** 사진이 아니거나 읽지 못해 건너뛴 파일 수 */
  skipped?: number;
  /** 건너뛴 파일과 이유 (화면에 보이는 문장) */
  skippedLines?: string[];
  /** 보내지 못한 파일 (연결 오류 등). 다시 보낼 수 있다. */
  failed?: FailedFile[];
  /** 사용자가 취소했다. added는 취소 전에 서버에 들어간 사진 수 */
  cancelled?: boolean;
}

export interface RemoveDuplicatesResult {
  removed: number;
  dataset: ClassificationDataset;
}

/* ---------- 만들기 ---------- */
export type Speed = '빠르게' | '보통' | '꼼꼼하게';

export interface TrainingOptions {
  speed: Speed;
  /** 고급을 열고 정한 설정. 없으면 기본 버튼과 같다. */
  advanced?: AdvancedOptions;
  imageSize: string;
  device: string;
}

export interface TrainingPlan {
  initializationWarning?: string;
  photoCount: number;
  blockedReason?: string;
  anomaly?: AnomalyReadiness;
  classCount: number;
  /** 서버가 예상 시간을 모르면 null (화면은 예상 시간을 보여 주지 않는다) */
  estimatedMinutes: number | null;
  /** 예상 시간의 근거: 이 서버에서 같은 조건으로 끝난 학습 횟수 */
  estimateRuns?: number;
}

/** stopping: 멈춰 달라고 했지만 서버가 아직 멈춘 것을 확인하지 못함. cancelled는 확인된 뒤에만. */
export type JobStatus = 'running' | 'stopping' | 'done' | 'cancelled' | 'failed';

export interface TrainingJob {
  createdBy?: string;
  id: string;
  projectId: string;
  status: JobStatus;
  /** 0~3: 진행 중인 단계, 4: 모두 끝남 */
  stage: number;
  /** 지금 단계 안에서의 진행 (0~1) */
  stageFraction: number;
  round: number;
  totalRounds: number;
  trainCount: number;
  validationCount: number;
  deviceNote: string;
  /** 서버가 시작 시각을 알려 주지 않으면 null (화면은 지난 시간을 보여 주지 않는다) */
  elapsedSeconds: number | null;
  minutesLeft: number | null;
  /** 시험용 어댑터가 화면에 알려 줄 안내 (실제 백엔드는 비워 둔다) */
  note?: string;
  /** status가 failed일 때 서버가 알려 준 이유 */
  error?: string;
  /** 서버가 장치를 배정하기 전에 기다리는 이유 (대기 중일 때만) */
  waitReason?: string;
  /**
   * 학습 접수 뒤 서버가 학습 자료를 준비하는 단계 (기존 사진 원본 보관 → 원본 확인 → 학습 자료 만들기).
   * 접수는 바로 끝나고 이 준비가 작업 안의 진행으로 보인다.
   */
  preparation?: {
    kind: 'transferring' | 'verifying' | 'preparing';
    checked: number | null;
    total: number | null;
    /** 남은 시간 어림(초). 모르면 null */
    seconds: number | null;
  };
  /** 실패의 서버 code와, 원본 확인에 실패한 사진 (photo_integrity) */
  failure?: { code: string; photoIds: string[] };
}

/* ---------- 결과 ---------- */
export interface Headline {
  before: string;
  highlight: string;
  after: string;
}

export interface NamedTone {
  label: string;
  tone?: Tone;
}

export type WrongAction = 'similar' | 'relabel' | 'keep';

export interface WrongPhoto {
  id: string;
  photo: Photo;
  marks: Mark[];
  truth: NamedTone;
  ai: NamedTone;
  /** 0이면 확신도를 보여 주지 않는다 */
  confidence: number;
  reason: string;
  suspectLabel?: boolean;
  actions: { action: WrongAction; label: string }[];
  /** 이미 처리했다면 그 안내 문장 */
  resolution?: string;
}

/** 실험용 패치 모델이 판정한 사진 한 장 (결과 화면). 위치 후보와 점수 분포는 새 사진 판정과 검사에서 본다. */
export interface PatchResultPhoto {
  name: string;
  split: 'val' | 'test';
  /** 정답에 결함이 있다 */
  defective: boolean;
  /** 사진 점수 (0~1). 처리하지 못했으면 null */
  score: number | null;
  verdict: 'OK' | 'NG' | 'REVIEW';
  /** 종류 분류에서는 학습 사진 이름표를 기준으로 한 정답과 예측 */
  truth?: string;
  prediction?: string;
  /** 프로젝트의 사진 (검출·분할). 종류 분류의 틀린 사진에만 있다. */
  photoId?: string | null;
  thumbnailUrl?: string;
}

/** 실험용 패치 모델의 결과: 같은 모델 경로에서 `family: 'patch'`로 온다. 기존 분류·검출·분할 결과와 모양이 다르다. */
export interface PatchResults {
  modelId: string;
  task: 'classification' | 'detection' | 'segmentation';
  split: 'val' | 'test';
  /** true이면 이 숫자는 모델을 고르는 데 쓰인 검증 사진 기준이다 */
  usedForSelection: boolean;
  stale: boolean;
  /** 판정 기준 (0~1): 사진 점수가 이 값 이상이면 불합격 */
  threshold: number;
  total: number;
  /** 불량 사진 중 합격으로 판정한 수 (자동 합격을 보류하므로 보통 0) */
  missed: number;
  /** 양품 사진 중 불합격으로 판정한 수 */
  falseRejects: number;
  review: number;
  photos: PatchResultPhoto[];
  /** 결함 생성으로 학습했다면 그 설정과 서버가 센 사진 수 */
  synthesis?: SynthesisSettings | null;
  synthesisCounts?: SynthesisCounts | null;
}

export interface Results {
  /** 분류: 결과 응답의 validationPolicy에서 읽은 자동 합격의 근거 (지금 목표 기준) */
  passEvidence?: PassEvidence | null;
  anomaly?: AnomalyResults;
  patch?: PatchResults;
  segmentation?: SegmentationResults;
  /** true: AI를 만든 뒤에 사진이나 이름표가 바뀌었다. 숫자는 만들 때의 사진 기준 (문장에도 적혀 있다). */
  stale?: boolean;
  /** true: 검출이 결함을 거의 찾지 못했거나 사전 학습 없이 학습했다 (제목과 조언이 그렇게 말한다) */
  weak?: boolean;
  /** 검출: 믿을 수 있는 것·믿기 어려운 것·다음 할 일 하나 (domain/denseReading.ts) */
  dense?: DenseReading;
  detection?: {
    mistakes: { photo: Photo; marks: Mark[]; missed: number; false: number }[];
    /** 회전 박스 모델: 위치 적중과 각도 오차의 시험 곡선 지표 */
    oriented?: OrientedMetrics;
  };
  /**
   * 100점 만점 점수. 확인용 사진이 모델을 고르는 데도 쓰였다면 시험 점수처럼 보이면 안 되므로 null이다.
   * null이면 화면은 점수 대신 `tally`(맞힌 수 / 전체)를 보여 준다.
   */
  score: number | null;
  tally?: { correct: number; total: number };
  headline: Headline;
  facts: { tone: 'ok' | 'bad'; text: string }[];
  advice: string;
  wrong: WrongPhoto[];
  metrics: { value: string; description: string; term: string }[];
  confusion?: { labels: string[]; cells: number[][] };
  /** 자세한 숫자 아래에 confusion이 없을 때 보여 줄 설명 */
  metricsNote?: string;
}

export type Verdict = 'ok' | 'bad' | 'recheck' | 'kind';

export interface JudgeInput {
  sampleId?: string;
  file?: File;
}

/** 실험용 패치 모델이 새 사진 한 장을 판정한 결과: 위치 후보와 점수 분포 */
export interface PatchPrediction {
  score: number | null;
  threshold: number | null;
  verdict: 'OK' | 'NG' | 'REVIEW';
  verdictAtThreshold?: 'OK' | 'NG' | 'REVIEW';
  reason: string | null;
  /** 원본 사진의 크기. 후보 좌표의 기준이다 */
  width: number | null;
  height: number | null;
  /** 검사할 위치 후보 (원본 픽셀). 후보 안에 정상 배경이 들어갈 수 있다. */
  candidates: PatchCandidate[];
  /** 점수 분포를 사진 위에 색칠한 JPEG (긴 변 768 px, data 주소). 없으면 null */
  heatmapOverlay: string | null;
}

export interface JudgeResult {
  /** 회전 박스 모델: 축 정렬·정방향 판정과 회전 후보 */
  oriented?: OrientedJudgment;
  patch?: PatchPrediction;
  anomaly?: AnomalyPrediction;
  segmentation?: SegmentationPrediction;
  photo: Photo;
  marks: Mark[];
  verdict: string;
  tone: Verdict;
  /** 0~100. 서버가 확신도를 주지 않으면 null */
  confidence: number | null;
  reason: string;
  /** 서버가 걸린 시간을 알려 주지 않으면 null */
  seconds: number | null;
}

/* ---------- 오류 ---------- */
export class ApiError extends Error {
  readonly code: string;
  readonly details: string[];
  constructor(code: string, message: string, details: string[] = []) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.details = details;
  }
}

/* ---------- 학습 자료 기록과 다시 평가 ---------- */
/** 서버가 비교·다시 평가를 작업으로 넘겼을 때의 단계: 대기열에서 기다림 / 평가 중 */
export type EvaluationStage = 'waiting' | 'evaluating';

export type ExclusionReason = 'removed' | 'replaced' | 'unlabelled' | string;

/** 현재 이름표로 다시 평가한 기록 한 건 (학습 당시 결과는 그대로 남는다) */
export interface Reevaluation {
  id: string;
  modelId: string;
  /** Unix 초 */
  evaluatedAt: number;
  evaluatedBy: string;
  /** 학습 당시 시험 사진 수 */
  originalTotal: number;
  /** 이번에 쓴 사진 수 */
  evaluated: number;
  excluded: number;
  /** 사진 id → 뺀 이유 */
  exclusions: Record<string, ExclusionReason>;
  /** 0~1. 0.9 미만이면 일부 사진으로만 평가했고 순위에 쓰지 않는다 */
  coverage: number;
  partial: boolean;
  /** 평가할 사진이 남지 않았으면 null */
  metrics: {
    total: number | null;
    correct?: number | null;
    wrong?: number | null;
    missed?: number | null;
    falseRejects?: number | null;
    review?: number | null;
  } | null;
}

export interface EvaluationApi {
  list(projectId: string, modelId: string): Promise<Reevaluation[]>;
  /** 학습 당시 시험 사진 중 남아 있고 지금 이름표가 있는 사진으로 다시 평가한다. 오래 걸리면 onWait로 단계를 알린다. */
  run(
    projectId: string,
    modelId: string,
    onWait?: (stage: EvaluationStage) => void,
  ): Promise<Reevaluation>;
}

/* ---------- 계약 ---------- */
export type Unsubscribe = () => void;

/**
 * 어댑터가 실제로 해 주는 일. 서버에 없는 기능은 화면이 숨기거나 "준비 중"으로 비활성화한다.
 * 가짜 어댑터는 모두 true(세 단계 속도)다.
 */
export interface Capabilities {
  /** 끌어놓은·고른 실제 파일을 읽어 서버로 보낸다 (false면 파일을 읽지 않고 예시로 대신한다) */
  readFiles: boolean;
  removePhotos: boolean;
  removeDuplicates: boolean;
  /** 사진 없는 빈 이름표 만들기 */
  emptyLabels: boolean;
  /** 불량 위치 찾기(검출) 작업 */
  locationTask: boolean;
  anomalyTask?: boolean;
  sampleProject: boolean;
  /** 만들기 예상 시간 */
  trainingEstimate: boolean;
  /** 사진 크기·장치를 사용자가 고르는 설정 */
  trainingOptions: boolean;
  /** 고를 수 있는 만들기 속도 */
  speeds: readonly Speed[];
  /** 폴더 검사(현장 적용) */
  inspection: boolean;
  /** 독립 실행 ONNX 모델 패키지 내려받기 */
  modelPackage: boolean;
  /** 영역 분할 작업 */
  segmentationTask?: boolean;
  /** 프로젝트 이름 바꾸기·지우기 */
  projectManagement: boolean;
  teamSettings?: boolean;
  simulatedAdministrator?: boolean;
  /** 정상 이름표 지정 */
  normalLabel: boolean;
}

export interface Api {
  readonly field?: ReturnType<typeof fieldService>;
  smart?: SmartTools;
  labelQueue?(projectId: string, modelId: string): Promise<LabelQueue>;
  projectAccess?: ProjectAccessApi;
  readonly capabilities: Capabilities;
  /** 사전 박스. 서버가 제공할 때만 있다. */
  readonly prelabel?: PrelabelApi;
  /** 이름표 교환·보관·보고서·현장 검사·문자 읽기·서버 상태. 서버가 제공할 때만 있다. */
  readonly site?: SiteApi;
  listProjects(): Promise<ProjectSummary[]>;
  getSampleInfo(): Promise<SampleInfo>;
  createProject(input: CreateProjectInput): Promise<Project>;
  createSampleProject(): Promise<Project>;
  getProject(id: string): Promise<Project>;
  markStep(id: string, step: Step): Promise<Project>;
  renameProject(id: string, name: string): Promise<Project>;
  /** 사진과 모델을 서버에서 영구히 지운다. 학습·가져오기 중이면 ApiError. */
  deleteProject(id: string): Promise<DeleteProjectResult>;
  /** 정상 이름표를 정한다. null이면 지운다. 있는 이름표여야 한다. */
  setNormalLabel(id: string, label: string | null): Promise<Project>;
  /** 검출: 회전 박스의 머리 방향 지정(방향 있음)을 켜거나 끈다. 끄면 이미 지정한 방향은 서버가 보관한다. */
  setDirectionEnabled(id: string, enabled: boolean): Promise<Project>;

  getDataset(projectId: string, targetPhoto?: string): Promise<Dataset>;
  /**
   * 검출·분할 사진의 다음 쪽 (getDataset이 more를 준 경우에만). 돌려준 dataset에는 그 쪽의 사진만 있다.
   */
  getDatasetMore?(projectId: string, cursor: string): Promise<DatasetPage>;
  /** 실패하면 ApiError('import-failed', …, details) */
  importPhotos(projectId: string, input: ImportInput): Promise<ImportResult>;
  /**
   * 한 칸(이름표 id 또는 'unlabeled')의 사진을 count장까지(또는 모두) 받아 둔 데이터.
   * 서버가 칸을 쪽으로 나눠 줄 때만 있다. 없으면 getDataset이 모든 사진을 준다.
   */
  loadBin?(projectId: string, bin: string, count: number | 'all'): Promise<Dataset>;
  movePhotos(
    projectId: string,
    photoIds: string[],
    target: string | 'unlabeled',
    onProgress?: (done: number, total: number) => void,
  ): Promise<Dataset>;
  removePhotos(projectId: string, photoIds: string[]): Promise<Dataset>;
  removeDuplicates(projectId: string): Promise<RemoveDuplicatesResult>;
  /** 같은 이름이 있으면 ApiError('duplicate-label') */
  addLabel(projectId: string, name: string): Promise<Dataset>;
  /** 같은 이름이 있으면 ApiError('duplicate-label') */
  renameLabel(projectId: string, labelId: string, name: string): Promise<Dataset>;
  /** 사진이 없는 이름표만 지울 수 있다 (남아 있으면 ApiError) */
  deleteLabel(projectId: string, labelId: string): Promise<Dataset>;
  saveAnnotation(
    projectId: string,
    photo: Photo,
    annotation: Annotation,
  ): Promise<{ annotation: Annotation; readiness?: DetectionDataset['readiness'] }>;

  getTrainingPlan(projectId: string, speed: Speed): Promise<TrainingPlan>;
  startTraining(projectId: string, options: TrainingOptions): Promise<TrainingJob>;
  getTrainingJob(jobId: string): Promise<TrainingJob>;
  watchTrainingJob(jobId: string, onUpdate: (job: TrainingJob) => void): Unsubscribe;
  cancelTrainingJob(jobId: string): Promise<TrainingJob>;

  getTrainingCatalogue(projectId: string): Promise<TrainingCatalogue>;
  /**
   * 학습을 시작하기 전의 GPU 메모리 점검 (dry run). 학습을 접수하지 않는다.
   * 옵션이 범위를 벗어나면 ApiError('invalid_training_option'), 남은 메모리를 확인하지 못하면 'memory_unknown'.
   */
  preflightTraining(
    projectId: string,
    speed: Speed,
    advanced?: AdvancedOptions,
  ): Promise<TrainingPreflight>;
  /** 후보 하나(설정 그대로, 검증 전용)의 학습 시간 어림. 같은 조건의 실측이 없으면 null 값 */
  estimateCandidate(projectId: string, advanced: AdvancedOptions): Promise<CandidateEstimate>;
  /** 모델에 이름·메모를 붙인다 (비우려면 null). 모델 삭제는 서버가 제공하지 않는다. */
  describeModel(
    projectId: string,
    modelId: string,
    description: { name?: string | null; note?: string | null },
  ): Promise<ModelDescription>;
  /** 완료한 모델을 최신 순으로, 사용 중인 모델과 함께 */
  listModels(projectId: string): Promise<ModelList>;
  setActiveModel(projectId: string, modelId: string): Promise<string>;
  /** 같은 요청을 다시 보낼 때는 같은 key를 쓴다. */
  startSearch(projectId: string, input: SearchInput, key: string): Promise<SearchJob>;
  getSearch(projectId: string, searchId: string): Promise<SearchJob>;
  cancelSearch(projectId: string, searchId: string): Promise<SearchJob>;
  /**
   * 모델 비교. 큰 프로젝트는 서버가 작업으로 넘기므로(202) 기다리는 동안 onWait로 단계를 알린다.
   * 시험 사진 구성이 다르면 ApiError('different_split').
   */
  compareModels(
    projectId: string,
    modelIds: string[],
    onWait?: (stage: EvaluationStage) => void,
  ): Promise<ModelComparison>;
  /** 현재 이름표로 다시 평가한 기록과 새 평가. 서버가 제공할 때만 있다. */
  readonly evaluations?: EvaluationApi;
  /** 학습 자료와 지금 사진·이름표의 차이. 서버가 제공할 때만 있다. */
  getInputChanges?(projectId: string): Promise<InputChange[]>;

  getResults(projectId: string): Promise<Results>;
  resolveWrongPhoto(projectId: string, wrongId: string, action: WrongAction): Promise<Results>;
  listTestSamples(projectId: string): Promise<Photo[]>;
  judgePhoto(projectId: string, input: JudgeInput): Promise<JudgeResult>;
  /**
   * 회전 박스 모델: 사진 한 장을 수평으로 정렬한 원본 해상도 PNG. 축 정렬이 안 되면 ApiError('alignment_review').
   * 머리·꼬리는 구별하지 않는다 (정방향이 아니다).
   */
  alignedCrop(projectId: string, input: JudgeInput): Promise<AlignedCrop>;

  setAnomalyGroup?(projectId: string, photoId: string, groupKey: string | null): Promise<Dataset>;
  setAnomalyThreshold?(projectId: string, threshold: number | null): Promise<void>;
  setAnomalyOverride?(projectId: string, modelId: string, input: OverrideInput): Promise<void>;
  /**
   * 담당자: 목표 미검률(0.001~0.5)과 이상 영역의 확인할 양품 비율(0~1)을 바꾼다. 목표를 바꾸면 서버가
   * 자동 합격의 허용 여부만 다시 판단하고 먼저 허용한 기록을 지운다. 확인할 양품 비율은 다음 학습부터 쓴다.
   */
  setPassTargets?(
    projectId: string,
    targets: { missRateTarget?: number; targetReviewShare?: number },
  ): Promise<Project>;
  /**
   * 로그인한 계정의 남은 허용량 (사진 올리기·작업). 제한이 없는 계정(관리자)은 둘 다 null.
   * 서버가 제공할 때만 있다.
   */
  getAllowances?(): Promise<MemberAllowances>;
  /**
   * 현장 근거 설정: 자동 합격을 연 뒤의 표본 비율 하한(1~100 %, 기본 5)과 양품만으로 학습한 모델의 시작
   * (pass_while_unverified 기본, hold_until_verified). 읽기는 누구나, 바꾸기는 담당자만. 서버가 제공할 때만 있다.
   */
  getFieldSettings?(projectId: string): Promise<FieldSettings>;
  setFieldSettings?(projectId: string, settings: FieldSettings): Promise<FieldSettings>;

  /** 영역 분할: 마스크를 저장한다. 충돌(다른 곳에서 바뀜)이면 ApiError('revision_conflict'). */
  saveMask(
    projectId: string,
    photoId: string,
    edit: MaskEdit,
  ): Promise<{ mask: MaskInfo; readiness: SegmentationReadiness }>;

  /**
   * 사진 한 장의 라벨을 내려받는다 (원본 좌표의 인덱스 PNG 또는 LabelMe JSON).
   * 확인하지 않은 사진은 ApiError('mask_unreviewed'), 도형이 너무 많으면 'labelme_too_complex'.
   */
  exportMask(projectId: string, photoId: string, format: MaskExportFormat): Promise<MaskExport>;

  /** 서버에 등록된 검사 입력·보관 폴더의 이름 */
  getInspectionFolders(projectId: string): Promise<InspectionFolders>;
  /** 학습이 끝난 모델로 폴더(또는 올린 사진)를 검사한다. 시작하면 바로 돌려준다. */
  startInspection(projectId: string, source: InspectionSource): Promise<InspectionRun>;
  listInspections(projectId: string, archive?: InspectionArchiveFilter): Promise<InspectionRun[]>;
  getInspection(projectId: string, runId: string): Promise<InspectionRun>;
  /** 진행 중인 한 장까지 기록하고 멈춘다. */
  cancelInspection(projectId: string, runId: string): Promise<InspectionRun>;
  listInspectionRows(
    projectId: string,
    runId: string,
    query?: InspectionRowQuery,
  ): Promise<InspectionRowPage>;
  /**
   * 재검 대기 사진을 확정한다. 이미 확정했으면 ApiError('already_decided'), 행·검사 기준이 오래되면
   * ApiError('revision_conflict' | 'policy_changed'). 확정은 서버에 감사 기록으로 남는다.
   */
  decideInspection(
    projectId: string,
    runId: string,
    rowId: number,
    decision: Exclude<InspectionVerdict, 'REVIEW'> | string,
    guard: DecisionGuard,
  ): Promise<InspectionRow>;
  /** 기록한 확정을 되돌린다 (기계 판정은 재검으로 돌아간다). 되돌리기도 감사 기록이다. */
  undoInspection(
    projectId: string,
    runId: string,
    rowId: number,
    guard: DecisionGuard,
  ): Promise<InspectionRow>;
  /**
   * 검사한 사진의 JPEG 주소 (EXIF 방향 적용). overlay가 참이면 찾은 상자·영역·점수 분포를 그려 준다.
   * size는 긴 변의 최대 픽셀 수 (기본 2048). 원본은 overlay가 거짓일 때 그대로다.
   */
  inspectionImageUrl(
    projectId: string,
    runId: string,
    rowId: number,
    overlay: boolean,
    size?: number,
  ): string;
  /** 결과 CSV 주소 (Excel용 UTF-8) */
  inspectionCsvUrl(projectId: string, runId: string): string;
  /** 완료·중지된 검사를 판정별 폴더로 복사한다. */
  copyInspection(projectId: string, runId: string, folder: string): Promise<InspectionCopy>;

  /** 학습이 끝난 모델의 독립 실행 ONNX 패키지(zip)를 서버에서 만들어 받는다. */
  buildModelPackage(projectId: string, signal?: AbortSignal): Promise<ModelPackage>;
}
