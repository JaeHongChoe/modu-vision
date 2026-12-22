import type { Rotated } from '../domain/rotated';
import type { Operations, PrelabelReview } from './generated';

/** 사전 박스(검출 프로젝트의 자동 제안). 서버 계약: docs/rebuild/api-v2.md "확인하고 쓰기 · 사전 박스". */

export type PrelabelBudget = 1 | 3 | 5 | 10;
export const PRELABEL_BUDGETS: readonly PrelabelBudget[] = [1, 3, 5, 10];

export type PrelabelStartBody =
  Operations['POST /api/v2/projects/{project_id}/prelabel-jobs']['body'];
export type PrelabelReviewBody = PrelabelReview;
export type PrelabelAction = PrelabelReview['action'];

/** 예산 한 줄. 서버가 검증 사진으로 잰 값이며 새 사진의 값은 달라질 수 있다. */
export interface PrelabelBudgetRow {
  budget: PrelabelBudget;
  /** null이면 이 예산에서는 표시할 제안이 없다 */
  threshold: number | null;
  falsePerPhoto: number;
  pointingRecall: number;
  iou50Recall: number;
  medianProposals: number;
  p90Proposals: number;
  truncatedPhotos: number;
}

export type PrelabelCalibrationStatus = 'not_calibrated' | 'insufficient_validation' | 'ready';

export interface PrelabelCalibration {
  modelId: string;
  status: PrelabelCalibrationStatus;
  budgets: PrelabelBudgetRow[];
  validationPhotos?: number;
  /** 검증 사진의 정답 박스 수. 한 장에 여러 개가 있을 수 있다. */
  truthBoxes?: number;
  defectivePhotos?: number;
  minimumPhotos?: number;
  minimumDefectivePhotos?: number;
  /** 지금 분할 비율에서 검증 사진이 최소 장수가 되는 데 필요한 확인한 사진 수 */
  photosNeeded?: number;
  calibratedAt?: string;
  excludedTrainDuplicates?: number;
}

export type PrelabelJobState = 'queued' | 'running' | 'done' | 'failed' | 'stopped';

export interface PrelabelJob {
  id: string;
  state: PrelabelJobState;
  /** calibrating | proposing | queued | done … */
  stage: string;
  modelId: string;
  /** null이면 예산 보정 작업이다 */
  budget: PrelabelBudget | null;
  completedPhotos: number;
  totalPhotos: number;
  error: string | null;
  cancellation: { requested: boolean; exitConfirmed: boolean };
}

export const isActivePrelabel = (s: PrelabelJobState): boolean => s === 'queued' || s === 'running';

export type ProposalStatus = 'pending' | 'accepted' | 'edited' | 'rejected';
export type Certainty = 'certain' | 'ambiguous';

/** 원본 픽셀 좌표 */
export interface Proposal {
  id: string;
  cls: string;
  /** 원본 픽셀. 회전 제안이면 회전 박스의 외접 사각형 */
  x: number;
  y: number;
  w: number;
  h: number;
  /** 회전 제안(회전 박스 모델)이면 원본 픽셀 회전 박스. 채택하기 전에는 이름표가 아니다. */
  rotated?: Rotated;
  score: number;
  certainty: Certainty;
  status: ProposalStatus;
  decidedBy?: string;
  decidedAt?: string;
  labelId?: string;
}

export interface PrelabelCounters {
  shown: number;
  accepted: number;
  edited: number;
  rejected: number;
  added: number;
  activeMs: number;
}

export interface PrelabelWarning {
  code: string;
  box?: unknown;
  id?: string;
  ratio?: number;
  [key: string]: unknown;
}

export interface PrelabelBatch {
  jobId: string;
  photoId: string;
  photoVersion: string;
  modelId: string;
  budget: PrelabelBudget;
  threshold: number | null;
  createdAt: string;
  confirmedAt: string | null;
  confirmedBy: string | null;
  truncated: boolean;
  proposals: Proposal[];
  warnings: PrelabelWarning[];
  counters: PrelabelCounters;
}

/** 사진 한 장의 사전 박스 검수 상태 (`GET …/prelabel`, 검수 응답) */
/** 서버로 보내고 받는 원본 픽셀 박스. 회전 박스면 rotated가 있고 x, y, w, h는 그 외접 사각형이다. */
export interface PixelBox {
  id: string;
  cls: string;
  x: number;
  y: number;
  w: number;
  h: number;
  rotated?: Rotated;
}

export interface PhotoPrelabel {
  photo: {
    id: string;
    revision: number;
    photoVersion: string;
    width: number;
    height: number;
    reviewed: boolean;
    boxes: PixelBox[];
    boxAuthors?: Record<string, { createdBy: string; createdAt: string }>;
  };
  batch: PrelabelBatch | null;
  warnings: PrelabelWarning[];
  history?: { jobId: string; modelId: string; createdAt: string; confirmedAt: string | null }[];
}

export interface ReviewInput {
  action: PrelabelAction;
  operationId: string;
  proposalId?: string;
  box?: PixelBox;
  activeMs?: number;
  /** 최신 사진을 읽은 값 */
  photoVersion: string;
  revision: number;
}

export interface PrelabelApi {
  getCalibration(projectId: string, modelId: string): Promise<PrelabelCalibration>;
  /** budget 없이 보내면 예산 보정 작업. 있으면 사진마다 사전 박스를 만든다. */
  startPrelabel(
    projectId: string,
    input: { modelId: string; budget?: PrelabelBudget },
  ): Promise<PrelabelJob>;
  getPrelabelJob(projectId: string, jobId: string): Promise<PrelabelJob>;
  cancelPrelabelJob(projectId: string, jobId: string): Promise<PrelabelJob>;
  getPhotoPrelabel(projectId: string, photoId: string): Promise<PhotoPrelabel>;
  reviewPrelabel(
    projectId: string,
    photoId: string,
    jobId: string,
    input: ReviewInput,
  ): Promise<PhotoPrelabel>;
}
