import type { Press } from './useOnePress';
import type { DuplicateChoice, DuplicateReview } from '../domain/dataset';
import type { CalibrationApi } from './calibration';
import type { EvaluationSheetsApi } from './evaluationSheets';
import type { DenseReading } from '../domain/denseReading';
import type { fieldService } from './field';
import type { SmartTools } from './smart';
import type { LabelDraftsApi } from './labelDrafts';
import type {
  CurrentEvaluation,
  EvaluationCharts,
  EvaluationFilesNotice,
  EvaluationOrientation,
  EvaluationRequired,
  HeldOutOutlook,
  InputIssues,
  InputIssueSample,
  LabelQueue,
  UnseenPreview,
  UnseenRequest,
} from './generated';
import type { ProjectAccessApi } from './projectAccess';
import type { SmallestDefectApi } from './smallestDefect';
import type { LabelQualityApi } from './labelQuality';
import type { LabelChanges, LabelRequestsApi, RecordedMisses } from './labelRequests';
import type { LabelUndoApi } from './labelUndo';
import type { AccelerationApi } from './acceleration';
import type { EffectiveAccess, OperationsStatus, ShownNotice, ValidationFacts } from './generated';
import type { WatchLimit, WatchLimitChange } from './generated';
import type { PassEvidence } from './passEvidence';
import type { Release } from './release';
import type { RoutingForecast, RemovalSummary } from './generated';
import type { DesignationHistory, DesignationInput, DesignationPreview } from './designation';
import type { PassCopyAcknowledgement, PassCopyIssues, ReviewedCriterionChange } from './generated';
import type { MemberAllowances, FieldSettings, FieldSettingsChange } from './generated';
import type {
  LastTraining,
  TrainingDeviceState,
  TrainingFailure,
  TrainingRun,
  EvaluationSample,
  TrainingLabelChecks,
} from './generated';
export type { TrainingDeviceState, TrainingFailure, TrainingRun };
/** 학습이 실패한 까닭 (서버가 내부 오류 문장을 정해진 몇 가지로 줄인 것) */
export type TrainingFailureCode = TrainingFailure['code'];

export type { FieldSettings, FieldSettingsChange };
/**
 * 화면이 필요로 하는 모든 것의 계약. 화면과 훅은 이 파일의 타입만 안다.
 * 가짜 어댑터(api/fake)와 나중의 실제 백엔드 어댑터가 같은 `Api`를 구현한다.
 */

import type { AnomalyPrediction, AnomalyReadiness, AnomalyResults, OverrideInput } from './anomaly';
import type {
  DecisionGuard,
  InspectionArchiveFilter,
  InspectionChoice,
  InspectionCopy,
  InspectionFolders,
  InspectionMode,
  InspectionRow,
  InspectionRowPage,
  UnjudgedPhotos,
  InspectionRowQuery,
  InspectionRun,
  InspectionSource,
  InspectionVerdict,
  PatchCandidate,
} from './inspection';
import type { ModelPackage } from './modelPackage';
import type { InspectionPhotoView } from './photoView';
import type { Rotated } from '../domain/rotated';
import type { SynthesisCounts, SynthesisSettings } from '../domain/synthesis';
import type { AlignedCrop, OrientedJudgment, OrientedMetrics } from './oriented';
import type { PrelabelApi } from './prelabel';
import type { TrendsApi } from './trends';
import type { LineResponseApi } from './lineResponse';
import type { LineOriginalsApi } from './lineOriginals';
import type { OrganizeApi } from './organize';
import type { SiteApi } from './site';
import type { TrainingInsightApi } from './trainingInsight';
import type {
  AdvancedOptions,
  AutomaticEstimate,
  CandidateEstimate,
  ModelComparison,
  ModelDescription,
  ModelDescriptionPatch,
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
  inputIssue?: InputIssueSample['reason'];
  file: string;
  /** 브라우저가 그대로 그릴 수 있는 주소 (실제 백엔드에서는 썸네일/원본 URL). */
  url: string;
  /** 같은 사진으로 의심되는 다른 사진의 id */
  duplicateOf?: string;
  canDelete?: boolean;
  original?: { url: string; width: number; height: number };
  /** 크게 보기용 주소 (없으면 original, 그것도 없으면 url) */
  preview?: string;
  groupKey?: string;
  revision?: number;
  /** 이름표와 함께 가져왔지만 아직 아무도 확인하지 않은 이름표 (분류) */
  importedLabel?: string;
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

/** 목표와 표본 기준을 함께 바꿀 때도 한 요청으로 보내며, 수정 번호는 헤더에만 쓴다. */
export interface PassTargetsChange {
  missRateTarget?: number;
  targetReviewShare?: number;
  fieldSettings?: FieldSettingsChange;
  expectedRevision?: string;
}

export interface Project {
  unlinkedInspections?: number;
  /** 화면에 보이는 목표를 읽은 시점의 ETag. */
  settingsRevision?: string;
  /** 지금 폴더 검사가 쓸 모델의 이름표와 서버가 저장한 역할로 구분한다. */
  classificationMode?: InspectionMode | null;
  access?: EffectiveAccess;
  id: string;
  name: string;
  task: TaskKind;
  status: ProjectStatus;
  /** 등록된 사진 수. 확인한 수가 없으면 빈 프로젝트로 간주하지 않는다. */
  photoCount?: number;
  /** 양품/불량 프로젝트에서 정상(양품)을 뜻하는 이름표. 없으면 이름표를 색으로 구분하지 않는다. */
  normalLabel: string | null;
  /** 다른 담당자가 지정 안 함을 선택한 경우도 포함한다. 이전 서버에서는 생략된다. */
  normalLabelCleared?: boolean;
  /** 갱신 때 양품 이름표가 하나로 정해지지 않아 담당자의 선택이 필요하다. */
  normalLabelRequired?: boolean;
  /** 이전 프로젝트에서 이름으로 구분하는 양품. 빈 배열도 이름 기준이 적용되는 상태다. */
  legacyNormalLabels?: string[] | null;
  /** 지금까지 가 본 단계 (여정 머리글에서 눌러 돌아갈 수 있는 곳) */
  reached: Step[];
  jobId?: string;
  /** 결과·검사·패키지가 쓰는 모델. 지정하지 않았으면 null이고 가장 최근 학습 결과를 쓴다. */
  activeModelId?: string | null;
  /** 지정한 뒤에 운영 모델의 파일이 바뀐 것을 처음 확인한 때. 다시 지정할 때까지 판정하지 않는다. */
  modelFilesChangedAt?: string | null;
  /** 학습 당시 사진의 밝기 또는 장수가 보존되지 않아 사용을 중지한 모델. */
  blockedModelIds?: string[] | null;
  /** 가장 최근 학습 결과의 모델 */
  latestModelId?: string | null;
  latestAutoModelId?: string | null;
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
  /** 직접 정한 판정 기준을 지우면 적용될 값. 서버가 저장과 같은 계산으로 구한다. */
  defaultReviewThreshold?: number | null;
  /**
   * 이상 영역 찾기: 지금 기준에서의 자동 합격 보류 이유와 허용 기록 (프로젝트 상세의 validationPolicy).
   * 결과의 같은 값은 학습 때 기준의 것이라, 허용하고 끄는 자리는 이 값을 읽는다.
   */
  anomalyPolicy?: {
    releaseRevision?: string;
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
  /** 근거(passEvidence)가 없을 때만: unknown 평가 중이라 아직 모른다 · held 평가하지 못해 자동 합격을 보류한다 */
  passState?: 'unknown' | 'held';
  /** 놓친 불량 비율 목표 (0~1, 기본 0.05). 담당자가 바꾼다. */
  missRateTarget?: number;
  /** 이 프로젝트 상세와 함께 읽은 판정 기준 버전. HTTP 응답에 없으면 null. */
  policyRevision?: string | null;
  /** 이상 영역: 사람이 확인할 양품 비율 (0~1, 기본 0.1). 다음 학습부터 적용된다. */
  targetReviewShare?: number;
  /** 담당자에게만: 놓친 불량 비율 목표를 강화하기 전에 자동 합격으로 기록된 판정 번호 (서버 passesBeforeTightening) */
  passesBeforeTightening?: string[];
  /**
   * 학습 중인 모델과 운영 모델의 학습 자료에 견준 지금의 차이 (서버의 inputChanges).
   * 없으면 서버가 알려 주지 않은 것이다.
   */
  inputChanges?: InputChange[];
  /** 사람이 시작한 가장 최근 학습 (빠르게·고급 설정 학습, 자동 학습, 후보 시험). 실패·중지도 남는다 */
  lastTraining?: LastTraining | null;
}

/** 모델이 학습할 때 고정한 자료와 지금 사진·이름표의 차이 (사진 수) */
export interface InputChange {
  modelId: string;
  /** 학습 중인 모델 */
  running: boolean;
  /** 운영 모델 */
  active: boolean;
  added: number;
  removed: number;
  edited: number;
  /** edited 중 학습·평가 배정만 바뀐 장수. 해시만 남아 구별할 수 없으면 null. */
  splitOnlyCount?: number | null;
  count: number;
}

export interface ProjectSummary {
  photoCount?: number;
  normalLabelRequired?: boolean;
  unlinkedInspections?: number;
  createdBy?: string;
  latestTrainingBy?: string;
  access?: EffectiveAccess;
  id: string;
  name: string;
  task: TaskKind;
  statusText: string;
  badge: { tone: Tone; text: string };
  resumeAt: 'data' | 'train' | 'result';
  /** 마지막 학습 실패와 별개로 이전 모델의 보존과 운영 지정을 구분한다. */
  latestModelId?: string | null;
  activeModelId?: string | null;
  modelFilesChangedAt?: string | null;
  /** 대표 사진. 아직 사진이 없는 프로젝트는 null */
  cover: Photo | null;
  /** 서버가 기록한 샘플 프로젝트 표지 */
  sample?: boolean;
  /** 사람이 시작한 가장 최근 학습. 실패·중지했으면 오늘 화면이 알린다 */
  lastTraining?: TrainingRun | null;
  /** 이 내용을 읽은 시각. 검사가 파일을 쓰고 있어 지금 읽지 못한 때만 있다 */
  readAt?: string;
}

/** 서버에서 받은 파일과 서버가 정한 이름 */
export interface DownloadedFile {
  blob: Blob;
  filename: string;
}

export interface SampleInfo {
  /** 이번 버전이 제공하는가 (GET /capabilities의 line, automaticPass) */
  release: Release;
  unavailableTasks?: Partial<Record<TaskKind, string>>;
  /** 서버가 샘플 프로젝트를 만들 수 있다 (실제 서버는 GET /capabilities의 sampleProject) */
  available: boolean;
  name: string;
  photoCount: number;
  thumbs: Photo[];
}

export interface CreateProjectInput {
  task: TaskKind;
  name: string;
  teamDefaultRole?: EffectiveAccess['teamDefaultRole'];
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
  inputIssues?: InputIssues;
  kind: 'classification';
  anomaly?: AnomalyReadiness;
  photos: Record<string, Photo>;
  labels: Label[];
  /** 서버가 센 가져온 이름표(미확인)의 이름마다의 사진 수 (분류) */
  importedLabels?: Record<string, number>;
  unlabeled: string[];
  /** 서버가 센 이름표 없는 사진 수. 없으면 unlabeled가 전부다. */
  unlabeledCount?: number;
  /** 서버가 센 중복 사진 수. 없으면 사진의 duplicateOf로 센다. */
  duplicateCount?: number;
  /** 이름표와 사진 수를 센 때의 설정 번호. 양품 이름표를 정할 때 함께 보낸다. 모르면 null이고, 그때는 저장할 수 없다. */
  settingsRevision: string | null;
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

export interface EditorDuplicatePhoto {
  canExclude: boolean;
  id: string;
  file: string;
  duplicateOf?: string;
  reviewed: boolean;
  revision: number;
  annotation: { boxes: number } | { painted: boolean };
}

export interface DetectionDataset {
  duplicateCount?: number;
  inputIssues?: InputIssues;
  kind: 'detection';
  /** 보여 주는 순서대로 */
  photos: Photo[];
  classes: string[];
  annotations: Record<string, Annotation>;
  readiness?: {
    /** 전체 쪽에서 확인을 마친 사진에 있는 박스 수. */
    reviewedBoxesPerClass?: Record<string, number>;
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
  more?: PhotoProgress;
}

/** 영역 분할: 사진마다 결함 영역을 칠한 마스크가 있다. 마스크 좌표는 원본 픽셀이다. */
export interface SegmentationDataset {
  duplicateCount?: number;
  inputIssues?: InputIssues;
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
  more?: PhotoProgress;
}

export interface PhotoProgress {
  cursor: string;
  total: number;
  fresh: number;
  /** 번호로 먼저 받은 사진의 전체 목록 번호 (1부터). */
  ahead?: Record<string, number>;
  /** 사진 수가 바뀌어 다시 찾을 사진의 마지막 번호. 수신 장수에는 넣지 않는다. */
  previous?: Record<string, number>;
  /** 삭제된 기준 사진을 빼고 뒤쪽 목록까지 이미 합쳤다. */
  restarted?: boolean;
}

export type Dataset = (ClassificationDataset | DetectionDataset | SegmentationDataset) & {
  photoRevision?: string;
};

/** 검출·분할 사진 한 쪽과 그다음 쪽의 커서 (마지막 쪽이면 null) */
export interface DatasetPage {
  /** 이어 받던 기준 사진이 삭제되어 서버 첫 쪽부터 다시 읽었다. */
  restarted?: boolean;
  total?: number;
  dataset: DetectionDataset | SegmentationDataset;
  next: string | null;
}

/** 프로젝트를 지운 결과: 서버가 지운 양 (영구 삭제) */
export interface DeleteProjectResult {
  secondChecks?: number | null;
  undecided?: number | null;
  name: string;
  undeliveredCorrections?: number | null;
  correctionIds?: string[];
  unverifiedDecisionIds?: string[];
  correctionMessage?: string;
  photos: number;
  models: number;
}

/** 확인된 묶음의 저장 경로. 응답을 놓친 묶음은 전송 없이 접수 내역만 다시 읽는다. */
export type ImportReceipt = string[] | (() => Promise<string[] | null>);

export interface ImportInput {
  onReceipt?: (batch: number, receipt: ImportReceipt) => void;
  /** 접수 경로와 건너뛴 순번으로 어느 파일인지까지 확인됐다. */
  onStoredFiles?: (batch: number, files: File[]) => void;
  /** 이 파일들을 이제 보낸다 (묶음마다, 다시 보낼 때마다) */
  onSending?: (files: File[]) => void;
  expectedNormalLabel?: string;
  /** 이름표는 별도 미리보기에서 처리한다. 사진 올리기가 JSON을 자동으로 확인하지 않는다. */
  photosOnly?: boolean;
  /** 드롭 한 번마다 하나. 같은 요청을 다시 보낼 때 같은 키를 쓰면 사진이 두 번 들어가지 않는다. */
  idempotencyKey?: string;
  /** 끌어다 놓은 파일. 가짜 어댑터는 내용을 읽지 않는다. */
  files?: File[];
  /** 특정 이름표에 넣을 때 */
  labelId?: string;
  /**
   * 양품/불량 프로젝트: 지금 이름표 이름. 하위 폴더 없는 폴더 하나만 넣으면 이 중 하나와 이름이 같을 때만
   * 폴더 이름을 이름표로 쓰고, 아니면 이름표 없이 가져온다. 없으면 폴더 이름을 그대로 이름표로 쓴다.
   */
  loneFolderLabels?: string[];
  /** 사용자가 폴더 간 이름표 불일치를 확인한 사진만 이름표를 비워 둔다. */
  unlabeledPaths?: ReadonlySet<string>;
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
  /** 모델이 놓친 불량으로 기록된 사진과 같아 기록된 이름표나 표시로 받은 수 */
  recordedDefects?: number;
  /** 하위 폴더 없는 폴더 하나를 가져왔다 (ImportInput.loneFolderLabels를 준 경우) */
  loneFolder?: { name: string; asLabel: boolean };
  /** 보내지 못한 파일 (연결 오류 등). 다시 보낼 수 있다. */
  failed?: FailedFile[];
  interrupted?: boolean;
  receivedPaths?: string[];
  /** 보낸 것 가운데 저장되었는지 모르는 것이 있다. 다시 보낼 때에는 처음 것을 같은 번호로 보내야 한다. */
  retryOriginal?: boolean;
  /** 앞서 보낸 것의 결과는 모르고, 그 뒤에 이어서 보낸 것은 서버가 이 이유로 받지 않았다 */
  refused?: string;
  /** 사용자가 취소했다. added는 취소 전에 서버에 들어간 사진 수 */
  cancelled?: boolean;
  /** 취소했고, added 말고도 서버에 들어간 사진이 있는지 확인하지 못했다 */
  uncounted?: boolean;
}

export interface RemoveDuplicatesResult {
  removed: number;
  dataset: ClassificationDataset;
}

/* ---------- 만들기 ---------- */
export type Speed = '빠르게' | '보통' | '꼼꼼하게';

export interface TrainingOptions {
  speed: Speed;
  /** 시작 전 점검이 알린 내용 중 사람이 확인한 것 (designationBlocker.code) */
  confirmations?: 'pretrained_required'[];
  /** 고급을 열고 정한 설정. 없으면 기본 버튼과 같다. */
  advanced?: AdvancedOptions;
  imageSize: string;
  device: string;
}

/** 학습 시작 전 점검이 알리는 것 (서버 TrainingEstimateResponse) */
export interface DesignationBlocker {
  code: 'pretrained_required';
  message: string;
  howToRegister: string;
}
export interface LargePhotoEstimate {
  photos: number;
  medianWidth: number;
  medianHeight: number;
  tilesPerPhoto: number;
  trainingSecondsLow: number;
  trainingSecondsHigh: number;
  inspectionSecondsPerPhotoLow: number;
  inspectionSecondsPerPhotoHigh: number;
  warning?: string | null;
}
export interface DuplicateConflicts {
  count: number;
  groups: { photos: string[]; labels: string[] }[];
  reviewPath: string;
}

/** from_nothing: 처음부터 시작하는 학습은 설정이 하나다. others_from_nothing: 다른 후보만 처음부터 시작하게 되어 뺀다. */
export type SingleReason = 'from_nothing' | 'others_from_nothing';

export interface TrainingFromNothing {
  reason: 'file_missing' | 'environment_missing' | 'disabled' | 'server_disabled';
  /** 파일이 있으면 학습이 달라지는 모델 */
  model: string;
  photos: number;
  batchSize: number;
  rounds: number;
  steps: number;
  minimumSteps: number;
}

export interface TrainingPlan {
  /** 같은 사진이 서로 다른 이름표로 들어 있으면 학습을 시작할 수 없다 */
  conflictingDuplicates?: DuplicateConflicts;
  /** 운영에 지정할 수 없는 모델이 되는 시작 방식: 담당자가 확인한 뒤에만 시작한다 */
  designationBlocker?: DesignationBlocker;
  /** 분류 학습이 사전 학습 파일 없이 처음부터 시작할 때만: 까닭과 서버가 정한 길이 */
  fromNothing?: TrainingFromNothing;
  /** 자동 학습이 어느 강도에서도 모델 하나만 학습하는 까닭 (분류) */
  singleReason?: SingleReason;
  /** 큰 사진의 조각 수와 예상 시간 (이상 탐지) */
  largePhotos?: LargePhotoEstimate;
  /** 첫 학습 전에 시험 사진이 되는 불량 수와 필요한 수 */
  heldOutOutlook?: HeldOutOutlook;
  /** 기본 학습이 합격선을 정할 수 없는 모델을 만들 때의 한 문장 */
  passLineNotice?: string;
  /** 자동 비교의 다른 후보만 그런 모델일 때의 한 문장 */
  comparisonPassLineNotice?: string;
  labelChecks?: TrainingLabelChecks;
  evaluationSample?: EvaluationSample | null;
  initializationWarning?: string;
  /** 검출·영역 분할이 사전 학습 파일 없이 처음부터 학습하는 까닭 */
  initializationReason?: 'file_missing' | 'hash_mismatch' | 'disabled' | 'server_disabled';
  /** 서버가 설정된 GPU를 쓸 수 없어 학습을 시작할 수 없다 */
  deviceProblem?: TrainingDeviceState;
  photoCount: number;
  blockedReason?: string;
  anomaly?: AnomalyReadiness;
  classCount: number;
  /** 서버가 예상 시간을 모르면 null (화면은 예상 시간을 보여 주지 않는다) */
  estimatedMinutes: number | null;
  /** 반올림하기 전 서버가 잰 시간. 후보 전체 시간은 초 단위로 먼저 더합니다. */
  estimatedSeconds?: number;
  /** 예상 시간의 근거: 이 서버에서 같은 조건으로 끝난 학습 횟수 */
  estimateRuns?: number;
  estimateRange?: { shortest: number; longest: number };
}

/**
 * 서버가 잰 남은 시간 (backend/api/v2/progress_estimate.py). 화면은 이 값을 그대로 보이고 스스로 어림하지 않는다.
 * pace: 이 학습의 진행 속도, history: 이 서버에서 같은 조건으로 끝난 학습의 중앙값,
 * estimating: 아직 근거가 없음, unmeasured: 이 학습은 남은 시간을 추정하지 않음(지난 시간만 보임),
 * finishing: 모델 저장·마무리, stopping·done: 남은 시간 없음.
 */
export interface TimeLeft {
  seconds: number | null;
  basis: 'pace' | 'history' | 'estimating' | 'unmeasured' | 'finishing' | 'stopping' | 'done';
}

/** stopping: 멈춰 달라고 했지만 서버가 아직 멈춘 것을 확인하지 못함. cancelled는 확인된 뒤에만. */
export type JobStatus = 'running' | 'stopping' | 'done' | 'cancelled' | 'failed';

export interface TrainingJob {
  secondStart?: boolean;
  /** 서버의 학습 작업 번호입니다. 후보·곡선 기록과 연결할 때 씁니다. */
  sourceId?: string;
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
  /** 학습을 접수할 때 고정한 분할입니다. 준비 중이거나 이전 서버의 작업이면 아직 모릅니다. */
  splitCounts?: { train: number; val: number; test: number };
  validationOnly?: boolean;
  deviceNote: string;
  /** 서버가 시작 시각을 알려 주지 않으면 null (화면은 지난 시간을 보여 주지 않는다) */
  elapsedSeconds: number | null;
  /** 서버가 잰 남은 시간과 그 근거. 서버가 알려 주지 않으면 null (화면은 "계산 중"이라고만 말한다) */
  timeLeft: TimeLeft | null;
  /** 시험용 어댑터가 화면에 알려 줄 안내 (실제 백엔드는 비워 둔다) */
  note?: string;
  /** status가 failed일 때 서버가 알려 준 이유 (내부 문장일 수 있다. 화면은 failureCause를 쓴다) */
  error?: string;
  /** status가 failed일 때의 까닭과 관리자용 원문 */
  failureCause?: TrainingFailure;
  /** 서버가 장치를 배정하기 전에 기다리는 이유 (대기 중일 때만) */
  waitReason?: string;
  /** 차례를 기다리는 중 (서버는 장치를 배정받은 뒤 학습 자료를 준비하므로 첫 칸 "사진 정리"에 머문다) */
  queued?: boolean;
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
  /** 서버가 평가할 때의 양품 이름표로 정한 종류. 없으면 지금 양품 이름표와 비교한다 (domain/wrong.ts) */
  kind?: 'missed' | 'falseAlarm' | 'other';
  /** 모델이 답한 이름표가 지금 프로젝트에 없다 (이름을 바꾸거나 지웠다) */
  predictionGone?: boolean;
  suspectLabel?: boolean;
  actions: { action: WrongAction; label: string }[];
  /** 학습 당시 정답과 따로 확인한 현재 자료. 이 화면에서 읽은 판만 저장한다. */
  currentLabelNote?: string;
  correction?: { label: string; revision: number; expectedNormal?: boolean };
  /** 이미 처리했다면 그 안내 문장 */
  resolution?: string;
  /** 모델이 본 곳을 묻는 주소 (분류 모델이 지도를 만들 수 있을 때만) */
  explanationUrl?: string;
  /** 모델이 양품으로 답한 사진인지 (서버가 모델의 이름표로 확인한 값). 양품 이름표를 모르면 없다. */
  answeredGood?: boolean;
}

/** 모델이 본 곳 (분류). 판정을 돕는 표시일 뿐 판정·점수·재검 순서를 바꾸지 않는다. */
export interface Explanation {
  available: boolean;
  /** 사진 위에 겹칠 투명 PNG */
  mapUrl?: string | null;
  /** 지도를 만든 방법. 방법마다 불량 위치와 맞는 정도가 다르다. */
  method?: 'class_activation' | 'patch_similarity' | 'reciprocam' | null;
  /** 지도가 뒷받침하는 모델의 답. 다른 답 쪽으로 기여한 곳은 그려지지 않는다. */
  target?: string | null;
  reasonCode?:
    | 'unsupported_model'
    | 'model_missing'
    | 'no_prediction'
    | 'not_evaluated'
    | 'unreadable'
    | 'no_evidence'
    | 'time_limit'
    | 'busy'
    | 'failed'
    | 'second_check'
    | 'undecided'
    | 'blind_sample'
    | 'model_files_changed'
    | 'photo_changed'
    | 'unrecorded'
    | 'answer_changed'
    | null;
  /** 서버의 설명. 검사 사진과 평가 사진의 사유가 달라 화면은 이 문장을 먼저 쓴다. */
  reason?: string | null;
  /** 지도를 만든 사진 파일의 SHA-256. 화면의 사진이 다른 파일이면 겹치지 않는다. */
  photoContent?: string | null;
}

/** 실험용 패치 모델이 판정한 사진 한 장 (결과 화면). 저장된 위치 후보와 점수 분포는 당시의 사진 위에만 표시한다. */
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
  /** 저장한 평가의 사진. 이전 기록은 사진 번호나 원본 크기가 없을 수 있다. */
  photoId?: string | null;
  thumbnailUrl?: string;
  evidence?: Photo;
  heatmapUrl?: string;
  candidates?: PatchCandidate[];
}

/** 실험용 패치 모델의 결과: 같은 모델 경로에서 `family: 'patch'`로 온다. 기존 분류·검출·분할 결과와 모양이 다르다. */
export interface PatchResults {
  evaluationFacts?: ValidationFacts | null;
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

/** 삭제 당시 저장한 집계만 제공합니다. 현재 판정 기준이나 새 사진을 검사할 모델이 아닙니다. */
export interface DeletedModelSummary {
  modelId: string;
  cleanupPending?: boolean;
  deletedAt: string;
  modelDisplayName?: string | null;
  evaluationFacts?: ValidationFacts | null;
  correct?: number | null;
  total?: number | null;
  split?: string | null;
}

/** 평가한 불량·양품 사진에서 모델이 틀린 장수. 세지 않은 값은 null이다. */
export interface ResultOutcome {
  defects: number;
  /** 합격으로 볼 불량 사진 */
  missed: number;
  /** 양품으로 오분류한 불량 사진. 재검으로 보낸 사진도 센다 */
  errors: number | null;
  goods: number;
  overcalls: number | null;
}
export type { EvaluationFilesNotice, EvaluationOrientation };

export interface Results {
  /** 저장한 평가가 방향 정보가 있는 사진을 검사와 다르게 읽었을 때만 있다. 다시 평가하면 없어진다. */
  evaluationOrientation?: EvaluationOrientation | null;
  /** 저장한 평가가 지금의 모델 파일로 한 것인지 확인되지 않을 때만 있다. */
  evaluationFiles?: EvaluationFilesNotice | null;
  /** 저장된 평가의 수치가 검사 성능이 아니다. 다시 평가해 위 안내가 없어진 뒤에도 남는다. */
  trainingEvaluatedAt?: string | null;
  currentEvaluation?: CurrentEvaluation | null;
  evaluationRequired?: EvaluationRequired | null;
  /** 평가를 읽은 모델과 당시의 운영 여부. 별도로 읽은 목록과 일치해야 함께 표시한다. */
  selection?: InspectionChoice;
  inputFormatBlocked?: boolean;
  /** true: 후보를 비교하는 학습에서 검사 영역의 가림이 이 모델에 적용되지 않았다 */
  regionLostInTraining?: boolean;
  /** true: 현장 사진으로 학습한 운영 모델을 고정한 평가 사진 비교 없이 지정했다 */
  designatedUncompared?: boolean;
  modelDisplayName?: string | null;
  evaluationFacts?: ValidationFacts | null;
  /** 저장된 결과 가운데 읽을 수 없는 부분. 있으면 놓친 불량의 수를 알 수 없다. */
  unreadResults?: ('training' | 'reevaluation' | 'comparison')[] | null;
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
    totalPhotos?: number;
    split?: 'val' | 'test';
    currentLabels?: boolean;
    sortingSummary?: string;
    mistakes: {
      photo: Photo;
      marks: Mark[];
      truthUnavailable?: boolean;
      missed: number;
      false: number;
      /** 놓친 박스와 잘못 그린 박스의 불량 종류 (결과 화면의 거르기). 이전 자료에는 없다 */
      classes?: string[];
    }[];
    /** 회전 박스 모델: 위치 적중과 각도 오차의 평가 곡선 지표 */
    oriented?: OrientedMetrics;
  };
  /**
   * 정답 비율의 글(‘95%’). 보조 수치이며 큰 숫자로 쓰지 않는다. 모델을 고르는 데 쓴 사진이거나 평가 사진이 적으면
   * null이고, 이때는 `metrics`에도 비율이 없다 (domain/resultOutcome.ts).
   */
  score: string | null;
  /** 결과의 큰 숫자: 놓친 불량과 과검출. 양품과 불량을 가르지 않는 모델에는 없다. */
  outcome?: ResultOutcome;
  /** 서버가 알려 준 평가 사진 묶음 */
  cohort?: 'val' | 'test';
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
  expected?: InspectionChoice;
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
  /** 이 사진을 접수할 때 운영 모델이 아니었는지 여부 */
  trial?: boolean;
  /** 서버에서 잰 처리 시간. 이전 서버에서는 전송을 포함한 브라우저 왕복 시간 */
  seconds: number | null;
  roundTrip?: boolean;
}

/* ---------- 오류 ---------- */
export class ApiError extends Error {
  readonly code: string;
  readonly details: string[];
  /** 서버가 답한 HTTP 상태. 답이 오지 않았으면 없다. */
  status?: number;
  constructor(code: string, message: string, details: string[] = []) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.details = details;
  }
}

/** 허용 경로를 쓰는 곳이 있어 해제를 거절했다: 그 경로 안의 등록 폴더와 실행 중인 검사 */
export class AllowedFolderInUse extends ApiError {
  constructor(
    message: string,
    readonly folders: string[],
    readonly inspections: {
      project: string;
      watch: boolean;
      importing?: boolean;
      copying?: boolean;
      folders: string[];
    }[],
  ) {
    super('allowed_folder_in_use', message);
  }
}

/** 합격 폴더에 남아 있을 수 있는, 합격을 거둔 사진의 사본 한 장 */
export type WithdrawnCopy = {
  project: string;
  projectId: string;
  run: string;
  photoId: number;
  file: string;
  name: string | null;
  folder: string;
  at: string;
};

/**
 * 합격을 거둔 사진의 사본이 합격 폴더에 남아 있을 수 있어 등록 해제를 거절했다.
 * copies는 이 목록을 가리키는 값이다. 처리 내용을 적어 해제할 때 그대로 돌려보낸다.
 */
export class WithdrawnCopiesRemain extends ApiError {
  constructor(
    code: string,
    message: string,
    readonly items: WithdrawnCopy[],
    readonly copies: string,
  ) {
    super(code, message);
  }
}

/** 확인을 기다리는 사진이 있어 양품 이름표로 지정하지 않았다. 놓친 불량은 그 장수를 보내면 지정한다 */
export class GoodLabelWaiting extends ApiError {
  constructor(
    message: string,
    readonly openRequests: number,
    readonly unsettledMisses: number,
  ) {
    super('good_label_waiting', message);
  }
}

/** 운영에 지정할 수 없는 모델이 되는 시작을 확인 없이 요청해 거절했다: 확인하고 다시 시작할 수 있다 */
export class ConfirmationRequired extends ApiError {
  constructor(readonly blocker: DesignationBlocker) {
    super('confirmation_required', `${blocker.message} ${blocker.howToRegister}`);
  }
}

/* ---------- 학습 자료 기록과 다시 평가 ---------- */
/** 서버가 비교·다시 평가를 작업으로 넘겼을 때의 단계: 대기열에서 기다림 / 평가 중 */
export type EvaluationStage = 'waiting' | 'evaluating';

export type ExclusionReason = 'removed' | 'replaced' | 'unlabelled' | 'processing_failed' | string;

/** 현재 기준으로 다시 평가한 기록 한 건 (학습 당시 결과는 그대로 남는다) */
export interface Reevaluation {
  passThreshold?: number | null;
  failThreshold?: number | null;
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
  /** 앞선 결과와 달라진 이름표. 이 기록이 없는 이전 결과는 null (0장과 구분한다) */
  labelChanges?: LabelChanges | null;
  /** 놓친 불량으로 기록되어 지금 이름표와 관계없이 불량으로 채점한 사진 */
  recordedMisses?: RecordedMisses | null;
  /** 평가할 사진이 남지 않았으면 null */
  metrics: {
    missUnavailable?: 'normal_label_changed' | 'no_defects';
    total: number | null;
    failed?: number | null;
    correct?: number | null;
    wrong?: number | null;
    missed?: number | null;
    falseRejects?: number | null;
    /** 사람이 확인할 사진 전체. 부르는 말은 domain/reviewCount가 정한다 */
    review?: number | null;
    modelReview?: number | null;
    recordedReview?: number | null;
    heldPasses?: number | null;
  } | null;
}

export interface ReevaluatedMiss extends Photo {
  truth: string[];
  prediction?: string | null;
  modelVerdict?: 'OK' | 'NG' | 'REVIEW' | null;
  verdict?: 'OK' | 'NG' | 'REVIEW' | null;
}

export interface EvaluationApi {
  missedPhotos?(
    projectId: string,
    modelId: string,
    evaluationId: string,
    offset: number,
    limit: number,
    metric?: 'missed' | 'wrong',
  ): Promise<{ total: number; items: ReevaluatedMiss[] }>;
  list(projectId: string, modelId: string): Promise<Reevaluation[]>;
  /** 학습 당시 시험 사진 중 남아 있고 지금 이름표가 있는 사진으로 다시 평가한다. 오래 걸리면 onWait로 단계를 알린다. */
  run(
    projectId: string,
    modelId: string,
    onWait?: (stage: EvaluationStage) => void,
    expectedRegionRevision?: number,
    key?: string,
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
  /** 양품 이름표 지정 */
  normalLabel: boolean;
}

export interface Api {
  readonly field?: ReturnType<typeof fieldService>;
  /** 운영 추이와 결정 기록 검색. 서버가 제공할 때만 있다. */
  readonly trends?: TrendsApi;
  /** 라인 응답 시간과 과부하. 서버가 제공할 때만 있다. */
  readonly lineResponse?: LineResponseApi;
  /** 사람이 다시 봐야 하는 라인 사진의 원본 보관. 서버가 제공할 때만 있다. */
  readonly lineOriginals?: LineOriginalsApi;
  smart?: SmartTools;
  /** 라벨 초안 (비슷한 곳, 박스→영역, 확인한 사진으로 만든 초안, 한꺼번에 채택). 서버가 제공할 때만 있다. */
  drafts?: LabelDraftsApi;
  labelQueue?(projectId: string, modelId: string): Promise<LabelQueue>;
  /** 결과 화면 모델의 점수 분포·기준값 미리 보기·혼동 행렬 사진 (api/evaluationCharts.ts) */
  evaluationCharts?(projectId: string, modelId?: string): Promise<EvaluationCharts>;
  /** 모델이 본 곳 (분류). 주소는 결과 사진의 explanationUrl 또는 검사 사진의 explanationUrl. 서버가 제공할 때만 있다. */
  explanation?(url: string, signal?: AbortSignal): Promise<Explanation>;
  /** 지금 설정이 사람에게 보내는 양과 자동 합격에 남은 근거 (api/routingForecast.ts) */
  routingForecast?(projectId: string, modelId: string): Promise<RoutingForecast>;
  /** 첫날 기준 맞춤과 자동 불합격 중지 (api/calibration.ts). 서버가 제공할 때만 있다. */
  readonly calibration?: CalibrationApi;
  /** 품목 평가표와 교대당 재검 한도 (api/evaluationSheets.ts). 서버가 제공할 때만 있다. */
  readonly evaluationSheets?: EvaluationSheetsApi;
  projectAccess?: ProjectAccessApi;
  smallestDefect?: SmallestDefectApi;
  /** 두 사람 확인의 독립 표시·일치 점수, 사람별 작업량, 불량 정의서. 서버가 제공할 때만 있다. */
  labelQuality?: LabelQualityApi;
  /** 오판정 사진의 이름표를 다른 사람에게 확인받는 일. 서버가 제공할 때만 있다. */
  labelRequests?: LabelRequestsApi;
  /** 방금 붙인 이름표를 되돌리는 일. 서버가 제공할 때만 있다. */
  labelUndo?: LabelUndoApi;
  readonly capabilities: Capabilities;
  /** 사전 박스. 서버가 제공할 때만 있다. */
  readonly prelabel?: PrelabelApi;
  /** 이름표 교환·보관·보고서·현장 검사·문자 읽기·서버 상태. 서버가 제공할 때만 있다. */
  readonly site?: SiteApi;
  /** 자료 정리: 이름 검색·태그·촬영 정보·저장한 시점 (서버가 제공할 때만) */
  readonly organize?: OrganizeApi;
  /** 가속 실행과 동등성 확인. 서버가 제공할 때만 있다. */
  readonly acceleration?: AccelerationApi;
  /** 학습 곡선과 모델의 한 장 처리 시간. 서버가 제공할 때만 있다. */
  readonly trainingInsight?: TrainingInsightApi;
  /** 오늘 화면에서만 열람 가능한 첫 쪽을 먼저 표시한다. 반환값은 모든 쪽을 확인한 목록이다. */
  listProjects(preview?: {
    signal: AbortSignal;
    first: (projects: ProjectSummary[]) => void;
  }): Promise<ProjectSummary[]>;
  getSampleInfo(): Promise<SampleInfo>;
  createProject(input: CreateProjectInput, key?: string): Promise<Project>;
  createSampleProject(): Promise<Project>;
  getProject(id: string): Promise<Project>;
  /** 서버가 이 프로젝트를 찾는가. 파일을 잠시 읽지 못하는 프로젝트도 false일 수 있어, 한 번의 false로 지워졌다고 보지 않는다. */
  projectFound?(id: string): Promise<boolean>;
  markStep(id: string, step: Step): Promise<Project>;
  renameProject(id: string, name: string, expectedName?: string): Promise<Project>;
  /** 사진과 모델을 서버에서 영구히 지운다. 학습·가져오기 중이면 ApiError. */
  deleteProject(id: string, seen?: RemovalSummary): Promise<DeleteProjectResult>;
  /**
   * 양품 이름표를 정한다. null이면 지운다. 있는 이름표여야 한다.
   * revision은 사람이 본 이름표와 사진 수의 설정 번호(ClassificationDataset.settingsRevision)다.
   * 번호를 모르거나(null) 그 뒤에 이름표나 설정이 바뀌었으면 서버가 거절한다.
   */
  setNormalLabel(
    id: string,
    label: string | null,
    revision: string | null,
    unsettledMisses?: number,
  ): Promise<Project>;
  /** 검출: 회전 박스의 머리 방향 지정(방향 있음)을 켜거나 끈다. 끄면 이미 지정한 방향은 서버가 보관한다. */
  setDirectionEnabled(id: string, enabled: boolean): Promise<Project>;

  getPhotoRevision?(projectId: string): Promise<string | null>;
  getDataset(projectId: string, targetPhoto?: string): Promise<Dataset>;
  /** 읽기 전용 목록과 검사 영역에서는 사진 전체를 등록 순서로 넘긴다. */
  getPhotoPage?(
    projectId: string,
    offset: number,
    limit: number,
  ): Promise<{ dataset: Dataset; total: number }>;
  /**
   * 검출·분할 사진의 다음 쪽 (getDataset이 more를 준 경우에만). 돌려준 dataset에는 그 쪽의 사진만 있다.
   */
  getDatasetMore?(projectId: string, cursor: string, limit?: number): Promise<DatasetPage>;
  /** 실패하면 ApiError('import-failed', …, details) */
  importPhotos(projectId: string, input: ImportInput): Promise<ImportResult>;
  /**
   * 한 칸(이름표 id 또는 'unlabeled')의 사진을 count장까지(또는 모두) 받아 둔 데이터.
   * 서버가 칸을 쪽으로 나눠 줄 때만 있다. 없으면 getDataset이 모든 사진을 준다.
   */
  loadBin?(
    projectId: string,
    bin: string,
    count: number | 'all',
    target?: string,
  ): Promise<Dataset>;
  movePhotos(
    projectId: string,
    photoIds: string[],
    target: string | 'unlabeled',
    onProgress?: (done: number, total: number) => void,
    revisions?: Record<string, number>,
    expectedNormal?: boolean,
  ): Promise<Dataset>;
  removePhotos(
    projectId: string,
    photoIds: string[],
    revisions?: Record<string, number>,
  ): Promise<Dataset>;
  /** 검출·분할의 사본 전체 또는 대조할 원본 한 장. */
  editorDuplicates?(projectId: string, originalId?: string): Promise<EditorDuplicatePhoto[]>;
  listDuplicates(projectId: string): Promise<DuplicateReview[]>;
  removeDuplicates(projectId: string, choice: DuplicateChoice): Promise<RemoveDuplicatesResult>;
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
  /** 사람이 시작한 학습의 기록 (최근 것부터). 서버가 주지 않으면 없다 */
  getTrainingHistory?(projectId: string, limit?: number, before?: string): Promise<TrainingRun[]>;
  startTraining(projectId: string, options: TrainingOptions, key?: string): Promise<TrainingJob>;
  getTrainingJob(jobId: string): Promise<TrainingJob>;
  watchTrainingJob(
    jobId: string,
    onUpdate: (job: TrainingJob) => void,
    onError?: (error: ApiError) => void,
  ): Unsubscribe;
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
  /** 지금 시작할 자동 학습 전체(후보 runs개까지)의 시간 어림 */
  estimateAutomatic(projectId: string, runs: number): Promise<AutomaticEstimate>;
  /** 편집한 칸의 새 값과 편집 직전 값을 보낸다. 빈 칸은 null, 바꾸지 않은 칸은 생략한다. */
  describeModel(
    projectId: string,
    modelId: string,
    description: ModelDescriptionPatch,
  ): Promise<ModelDescription>;
  /** 완료한 모델을 최신 순으로, 운영 모델과 함께 */
  listModels(projectId: string): Promise<ModelList>;
  /** 운영 모델 지정 (되돌리기도 같은 동작). 경고가 있는 모델은 사유가 없으면 ApiError('reason_required') */
  setActiveModel(projectId: string, modelId: string, input?: DesignationInput): Promise<string>;
  /** 지정하면 무엇이 바뀌는지와 후보·현재 모델의 검증 결과 */
  getDesignationPreview(projectId: string, modelId: string): Promise<DesignationPreview>;
  /** 운영 현황이 처음 확인한 모델과 평가 기준이 일치해야만 변경한다. */
  changePassCriterion?(
    projectId: string,
    input: ReviewedCriterionChange,
    approvalRevision?: string,
  ): Promise<void>;
  operationsStatus(projectId: string, signal?: AbortSignal): Promise<OperationsStatus>;
  /** 폴더 감시를 지연으로 알리는 기준(초). expected가 지금 값과 다르면 서버가 거절한다 (watch_limit_changed). */
  saveWatchLimit(projectId: string, input: WatchLimitChange): Promise<WatchLimit>;
  retryOperationalAlert(projectId: string, deliveryId: number): Promise<void>;
  /** 합격 폴더에 없던 사본을 담당자가 확인했다는 기록을 남긴다. 기록하면 운영 현황의 알림에서 빠진다. */
  acknowledgePassCopies(projectId: string, input: PassCopyAcknowledgement): Promise<void>;
  /** 운영 현황의 사본 목록에서 offset부터 다음 쪽 */
  listPassCopies(projectId: string, offset: number): Promise<PassCopyIssues | null>;
  /** 업데이트가 끄거나 되돌린 자동 합격 설정의 알림을 담당자가 읽었다고 기록한다. 기록하면 운영 현황에서 빠진다. */
  acknowledgeLedgerLoss(
    projectId: string,
    loss: NonNullable<OperationsStatus['ledgerLoss']>,
  ): Promise<void>;
  acknowledgeUpgradeNotices(projectId: string, items: ShownNotice[]): Promise<void>;
  /** 운영 모델 지정 이력 (최근 것부터) */
  listDesignations(projectId: string): Promise<DesignationHistory>;
  /** 같은 요청을 다시 보낼 때는 같은 key를 쓴다. */
  startSearch(projectId: string, input: SearchInput, key: string): Promise<SearchJob>;
  getSearch(projectId: string, searchId: string): Promise<SearchJob>;
  cancelSearch(projectId: string, searchId: string): Promise<SearchJob>;
  /** 지금의 이름표를 기준으로 비교한 참고용 결과. 운영 모델의 평가 기록과 분리합니다. */
  readonly unseen?: {
    preview(
      projectId: string,
      models: string[],
      detail?: { photoId: string; revision: string },
    ): Promise<UnseenPreview>;
    compare(
      projectId: string,
      body: UnseenRequest,
      wait: (stage: EvaluationStage) => void,
    ): Promise<unknown>;
    stop(projectId: string, body: UnseenRequest): Promise<unknown>;
  };
  /**
   * 모델 비교. 큰 프로젝트는 서버가 작업으로 넘기므로(202) 기다리는 동안 onWait로 단계를 알린다.
   * 시험 사진 구성이 다르면 ApiError('different_split').
   */
  compareModels(
    projectId: string,
    modelIds: string[],
    onWait?: (stage: EvaluationStage) => void,
  ): Promise<ModelComparison>;
  /** 현재 기준으로 다시 평가한 기록과 새 평가. 서버가 제공할 때만 있다. */
  readonly evaluations?: EvaluationApi;
  /** 학습 자료와 지금 사진·이름표의 차이. 서버가 제공할 때만 있다. */
  getInputChanges?(projectId: string, latest?: boolean): Promise<InputChange[]>;

  /** 처음 여는 큰 모델은 서버가 사진을 확인하고 평가하는 동안 onWait로 알린다. */
  getResults(
    projectId: string,
    onWait?: (stage: EvaluationStage) => void,
    modelId?: string,
  ): Promise<Results>;
  getDeletedModelSummary?(projectId: string, modelId: string): Promise<DeletedModelSummary>;
  resolveWrongPhoto(
    projectId: string,
    wrongId: string,
    action: WrongAction,
    correction?: WrongPhoto['correction'],
  ): Promise<Results>;
  listTestSamples(projectId: string): Promise<Photo[]>;
  judgePhoto(projectId: string, input: JudgeInput): Promise<JudgeResult>;
  /**
   * 회전 박스 모델: 사진 한 장을 수평으로 정렬한 원본 해상도 PNG. 축 정렬이 안 되면 ApiError('alignment_review').
   * 머리·꼬리는 구별하지 않는다 (정방향이 아니다).
   */
  alignedCrop(projectId: string, input: JudgeInput): Promise<AlignedCrop>;

  setAnomalyGroup?(
    projectId: string,
    photoId: string,
    groupKey: string | null,
    expectedGroupKey: string | null,
  ): Promise<Dataset>;
  setAnomalyThreshold?(
    projectId: string,
    threshold: number | null,
    expectedRevision?: string,
  ): Promise<void | string>;
  setAnomalyOverride?(projectId: string, modelId: string, input: OverrideInput): Promise<void>;
  /**
   * 담당자: 놓친 불량 비율 목표(0.001~0.5)과 이상 영역의 확인할 양품 비율(0~1)을 바꾼다. 목표를 바꾸면 서버가
   * 자동 합격의 허용 여부만 다시 판단하고 먼저 허용한 기록을 지운다. 확인할 양품 비율은 다음 학습부터 쓴다.
   */
  setPassTargets?(
    projectId: string,
    targets: PassTargetsChange,
    revision: Project['policyRevision'],
  ): Promise<Project>;
  /**
   * 로그인한 계정의 남은 허용량 (사진 올리기·작업). 제한이 없는 계정(관리자)은 둘 다 null.
   * 서버가 제공할 때만 있다.
   */
  getAllowances?(): Promise<MemberAllowances>;
  /**
   * 현장 근거 설정: 자동 합격을 연 뒤의 표본 비율 하한(1~100 %, 기본 5)과 양품만으로 학습한 모델의 시작
   * (pass_while_unverified, hold_until_verified 기본). 읽기는 누구나, 바꾸기는 담당자만. 서버가 제공할 때만 있다.
   */
  getFieldSettings?(projectId: string): Promise<FieldSettings>;
  setFieldSettings?(projectId: string, settings: FieldSettingsChange): Promise<FieldSettings>;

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
  exportMask(
    projectId: string,
    photoId: string,
    format: MaskExportFormat,
    expectedRevision?: number,
  ): Promise<MaskExport>;

  /** 서버에 등록된 검사 입력·보관 폴더의 이름 */
  getInspectionFolders(projectId: string): Promise<InspectionFolders>;
  /** 학습이 끝난 모델로 폴더(또는 올린 사진)를 검사한다. 시작하면 바로 돌려준다. */
  startInspection(
    projectId: string,
    source: InspectionSource,
    expected?: InspectionChoice,
    act?: Press,
  ): Promise<InspectionRun>;
  /** 사진을 직접 올린 검사는 접수 번호로 조회할 수 있다. */
  receivedInspection?(projectId: string, key: string): Promise<InspectionRun | null>;
  listInspections(
    projectId: string,
    archive?: InspectionArchiveFilter,
    unreadable?: (ids: string[]) => void,
  ): Promise<InspectionRun[]>;
  getInspection(projectId: string, runId: string): Promise<InspectionRun>;
  /** 진행 중인 한 장까지 기록하고 멈춘다. */
  cancelInspection(projectId: string, runId: string): Promise<InspectionRun>;
  listInspectionRows(
    projectId: string,
    runId: string,
    query?: InspectionRowQuery,
  ): Promise<InspectionRowPage>;
  /** 접수했으나 판정하지 않은 사진의 번호와 이름. 전체 수는 첫 쪽에만 있다. */
  listUnjudgedPhotos(projectId: string, runId: string, after?: number): Promise<UnjudgedPhotos>;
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
  /** 사진 없이 남은 기록을 부품 처리 내용과 함께 닫는다. 판정이 아니며 되돌릴 확정도 생기지 않는다. */
  closeInspectionRecord(
    projectId: string,
    runId: string,
    rowId: number,
    note: string,
  ): Promise<InspectionRow>;
  /**
   * 담당자의 이견 정리: 이견이 있는 사진에 남길 판정과 그 사유를 기록한다. 판정과 사유는 판정 이력에 남는다.
   * 정리할 이견이 없으면 ApiError('nothing_to_settle').
   */
  settleInspection(
    projectId: string,
    runId: string,
    rowId: number,
    decision: string,
    reason: string,
    guard: DecisionGuard,
  ): Promise<InspectionRow>;
  /** 기록한 확정을 되돌린다 (자동 판정은 재검으로 돌아간다). 되돌리기도 감사 기록이다. */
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
  /**
   * 한 장씩 확인의 사진 보기 정보 (원본 픽셀 크기와 원본 해상도 조각 단계). 조각을 주지 않는 이전 서버는 null.
   */
  inspectionPhotoView(
    projectId: string,
    runId: string,
    rowId: number,
  ): Promise<InspectionPhotoView | null>;
  /**
   * 사진 보기의 그림 주소. 'base'는 긴 변 2048 px 이하의 바탕, 조각은 원본을 2^level로 줄인 1024 px 조각이다.
   * overlay이면 서버가 그리는 래스터 표시(분할 마스크·이상 영역 분포)만 겹친다. 박스 테두리는 화면이 그린다.
   */
  inspectionViewUrl(
    projectId: string,
    runId: string,
    rowId: number,
    part: 'base' | { level: number; col: number; row: number },
    overlay: boolean,
    /** 사진 파일의 SHA-256 (사진 보기 정보). 그 사이 파일이 바뀌었으면 서버가 거절한다. */
    content?: string | null,
  ): string;
  /** 결과 CSV 주소 (Excel용 UTF-8) */
  inspectionCsvUrl(projectId: string, runId: string): string;
  /** 결과 CSV의 내용. 서버가 거절하면 이유를 담은 ApiError */
  downloadInspectionCsv(projectId: string, runId: string): Promise<DownloadedFile>;
  /** 완료·중지된 검사를 판정별 폴더로 복사한다. */
  copyInspection(
    projectId: string,
    runId: string,
    folder: string,
    folderMark?: string,
  ): Promise<InspectionCopy>;

  /** 학습이 끝난 모델의 독립 실행 ONNX 패키지(zip)를 서버에서 만들어 받는다. */
  buildModelPackage(
    projectId: string,
    signal?: AbortSignal,
    restorationId?: string,
    expected?: InspectionChoice,
  ): Promise<ModelPackage>;
}
