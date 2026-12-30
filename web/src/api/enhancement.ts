import type {
  EnhancementRecipe,
  EnhancementAuditResponse,
  EnhancementVerdictCounts,
  EnhancementVerdictChange,
  RestorationSource,
} from './generated';
import type { TrainingCatalogue } from './training';

/**
 * 화질 개선. 서버 계약: docs/rebuild/image-enhancement.md, backend/api/v2/enhancement*.py.
 * 보정한 사진은 언제나 파생 사진이며 원본은 그대로 있다. 서버가 응답 스키마를 선언한 곳은 생성 타입을 쓴다.
 */
export type { EnhancementRecipe } from './generated';
export type EnhancementMethod = EnhancementRecipe['method'];

export interface EnhancementPhoto {
  id: string;
  name: string;
  thumbnailUrl: string;
  originalUrl: string;
  width: number;
  height: number;
  split?: string | null;
  restorationSource?: RestorationSource | null;
}

/** 서버가 확정해 프로젝트에 고정한 설정. 학습형이면 ONNX 해시가 함께 있다. */
export interface ResolvedRecipe {
  name: string;
  method: EnhancementMethod;
  scale?: number;
  strength?: number;
  sigma?: number;
  regularization?: number;
  clipLimit?: number;
  gamma?: number;
  referenceGrid?: number[];
  modelId?: string;
  graphSha256?: string;
  version?: number;
}

export interface EnhancementPreview {
  sourcePhotoId: string;
  /** 원본 사진 주소 (보정하지 않은 가져온 그대로) */
  originalUrl: string;
  /** 파생 미리보기. 서버가 눈에 보이는 표시와 PNG 표지를 붙였다. */
  enhancedUrl: string;
  /** 서버의 파생 표시 문구 */
  label: string;
  recipe: ResolvedRecipe;
}

export interface RestorationPairInput {
  highPhotoId: string;
  lowPhotoId?: string;
  scene: string;
}

export interface RestorationSettings {
  pairs: RestorationPairInput[];
  /** 기준 사진만 있을 때의 합성 열화. 실제 입력 사진이 있으면 생략한다. */
  degradation?: { blurSigma: number; noiseSigma: number; light: number; downscale: number };
  epochs: number;
  seed: number;
  learningRate: number;
}

export type RestorationJobState = 'queued' | 'running' | 'stopping' | 'stopped' | 'done' | 'failed';

export interface RestorationJob {
  id: string;
  state: RestorationJobState;
  error: string | null;
}

export interface RestorationScores {
  psnrDb: number;
  ssim: number;
  laplacianVariance: number;
}

export interface RestorationSplit {
  total: number;
  before: RestorationScores;
  after: RestorationScores;
}

export interface RestorationPhotoRow {
  split: 'val' | 'test';
  highPhotoId: string;
  lowPhotoId: string | null;
  before: RestorationScores;
  after: RestorationScores;
}

export interface RestorationModel {
  id: string;
  /** 만든 시각 (Unix 초) */
  createdAt: number;
  splitCounts: { train: number; val: number; test: number } | null;
}

export interface RestorationResults {
  modelId: string;
  val: RestorationSplit | null;
  test: RestorationSplit | null;
  photos: RestorationPhotoRow[];
  /** 서버가 학습에 쓴 합성 열화 조건 (실제 입력 사진으로 학습했으면 null) */
  degradation: RestorationSettings['degradation'] | null;
  epochs: number | null;
}

export type VerdictCounts = EnhancementVerdictCounts;

export interface EnhancementAudit extends Pick<
  EnhancementAuditResponse,
  'warmupPerMethod' | 'device' | 'photoSize' | 'photoSizesVary'
> {
  modelId: string;
  recipe: ResolvedRecipe;
  validation: EnhancementComparison;
  test: EnhancementComparison;
  /** 서버의 추천. 화면은 미검이 늘어 있으면 이 값이 참이어도 추천으로 보이지 않는다. */
  recommended: boolean;
  reason: string;
}

export interface EnhancementComparison {
  before: VerdictCounts;
  after: VerdictCounts;
  changed: number;
  newMisses: number;
  recoveredMisses: number;
  /** 예전 서버는 집계만 제공할 수 있다. */
  changes?: EnhancementVerdictChange[];
}

export interface EnhancementApi {
  /** 방법·설치 상태·매개변수 범위. 사진 복원 프로젝트는 만들기 카탈로그와 같다. */
  getEnhancementCatalogue(projectId: string): Promise<TrainingCatalogue>;
  listEnhancementPhotos(projectId: string): Promise<EnhancementPhoto[]>;
  /** 프로젝트에 설정한 검사 전처리. 꺼져 있으면 null */
  getEnhancementRecipe(projectId: string): Promise<ResolvedRecipe | null>;
  setEnhancementRecipe(
    projectId: string,
    recipe: EnhancementRecipe | null,
    expectedRecipe?: ResolvedRecipe | null,
  ): Promise<ResolvedRecipe | null>;
  previewEnhancement(
    projectId: string,
    photoId: string,
    recipe: EnhancementRecipe,
  ): Promise<EnhancementPreview>;
  startRestoration(projectId: string, settings: RestorationSettings): Promise<RestorationJob>;
  getRestorationJob(projectId: string, jobId: string): Promise<RestorationJob>;
  cancelRestorationJob(projectId: string, jobId: string): Promise<RestorationJob>;
  listRestorationModels(projectId: string): Promise<RestorationModel[]>;
  getRestorationResults(projectId: string, modelId: string): Promise<RestorationResults>;
  /** 검사 모델의 검증·시험 사진을 보정 없이와 보정 있이로 판정해 센다 */
  auditEnhancement(
    projectId: string,
    modelId: string,
    recipe: EnhancementRecipe,
  ): Promise<EnhancementAudit>;
}
