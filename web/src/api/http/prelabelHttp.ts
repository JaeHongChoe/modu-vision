import type {
  PhotoPrelabel,
  PrelabelApi,
  PrelabelCalibration,
  PrelabelJob,
  PrelabelReviewBody,
  PrelabelStartBody,
} from '../prelabel';
import type { Http } from './client';

interface ServerPrelabelJob {
  id: string;
  state: string;
  stage: string;
  modelId: string;
  budget: number | null;
  completedPhotos: number;
  totalPhotos: number;
  error?: string | null;
  cancellation?: { requested?: boolean; exitConfirmed?: boolean };
}

const STATES = new Set(['queued', 'running', 'done', 'failed', 'stopped']);

export function prelabelJob(raw: ServerPrelabelJob): PrelabelJob {
  return {
    id: raw.id,
    // 서버가 진행 단계 이름을 state로 줄 수도 있다. 끝난 상태가 아니면 진행 중이다.
    state: STATES.has(raw.state) ? (raw.state as PrelabelJob['state']) : 'running',
    stage: raw.stage,
    modelId: raw.modelId,
    budget: (raw.budget ?? null) as PrelabelJob['budget'],
    completedPhotos: raw.completedPhotos,
    totalPhotos: raw.totalPhotos,
    error: raw.error ?? null,
    cancellation: {
      requested: raw.cancellation?.requested ?? false,
      exitConfirmed: raw.cancellation?.exitConfirmed ?? false,
    },
  };
}

export function createHttpPrelabel(http: Http): PrelabelApi {
  const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
  return {
    getCalibration(projectId, modelId) {
      return http.get<PrelabelCalibration>(
        `${base(projectId)}/models/${encodeURIComponent(modelId)}/prelabel-calibration`,
      );
    },
    async startPrelabel(projectId, input) {
      const body: PrelabelStartBody = {
        modelId: input.modelId,
        ...(input.budget === undefined ? {} : { budget: input.budget }),
      };
      return prelabelJob(
        await http.create<ServerPrelabelJob>(
          '사전 박스 작업이',
          `${base(projectId)}/prelabel-jobs`,
          body,
        ),
      );
    },
    async getPrelabelJob(projectId, jobId) {
      return prelabelJob(
        await http.get<ServerPrelabelJob>(`${base(projectId)}/jobs/${encodeURIComponent(jobId)}`),
      );
    },
    async cancelPrelabelJob(projectId, jobId) {
      return prelabelJob(
        await http.post<ServerPrelabelJob>(
          `${base(projectId)}/jobs/${encodeURIComponent(jobId)}/cancel`,
        ),
      );
    },
    getPhotoPrelabel(projectId, photoId) {
      return http.get<PhotoPrelabel>(
        `${base(projectId)}/photos/${encodeURIComponent(photoId)}/prelabel`,
      );
    },
    reviewPrelabel(projectId, photoId, jobId, input) {
      const body: PrelabelReviewBody = {
        action: input.action,
        operationId: input.operationId,
        photoVersion: input.photoVersion,
        revision: input.revision,
        ...(input.proposalId ? { proposalId: input.proposalId } : {}),
        ...(input.box ? { box: input.box } : {}),
        activeMs: Math.max(0, Math.round(input.activeMs ?? 0)),
      };
      return http.post<PhotoPrelabel>(
        `${base(projectId)}/photos/${encodeURIComponent(photoId)}/prelabel/${encodeURIComponent(jobId)}/review`,
        body,
      );
    },
  };
}
