import type {
  EvaluationPending,
  InputChanges,
  JobResponse,
  ManifestEvaluation,
} from '../generated';
import { friendlyMessage } from '../errors';
import { record as M } from '../../messages.record';
import {
  ApiError,
  type EvaluationApi,
  type EvaluationStage,
  type InputChange,
  type Reevaluation,
} from '../types';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

const stageOf = (stage: string | null | undefined): EvaluationStage =>
  stage === 'evaluating' ? 'evaluating' : 'waiting';

/**
 * 비교·다시 평가 요청. 서버는 20초 안에 끝나면 바로 결과를, 넘기면 202와 작업 번호를 준다.
 * 202이면 작업을 조회해 끝난 결과를 돌려주고, 실패하면 서버가 말한 이유로 ApiError를 던진다.
 */
export async function settleEvaluation<T>(
  http: Http,
  projectId: string,
  path: string,
  body: unknown,
  pollMs: number,
  onWait?: (stage: EvaluationStage) => void,
): Promise<T> {
  const first = await http.postWithStatus<T | EvaluationPending>(path, body);
  if (first.status !== 202) return first.data as T;
  const pending = first.data as EvaluationPending;
  onWait?.(stageOf(pending.stage));
  for (;;) {
    await sleep(pollMs);
    const job = await http.get<JobResponse>(
      `${base(projectId)}/jobs/${encodeURIComponent(pending.id)}`,
    );
    if (job.state === 'done' && job.result) return job.result as T;
    if (job.state === 'failed' || job.state === 'stopped') {
      const code = job.code ?? 'evaluation_failed';
      throw new ApiError(code, friendlyMessage(code, job.error ?? M.evaluationFailed));
    }
    onWait?.(stageOf(job.stage));
  }
}

export function reevaluationFromServer(e: ManifestEvaluation): Reevaluation {
  return {
    id: e.id,
    modelId: e.modelId,
    evaluatedAt: e.evaluatedAt,
    evaluatedBy: e.evaluatedBy,
    originalTotal: e.originalTotal,
    evaluated: e.evaluated,
    excluded: e.excluded,
    exclusions: e.exclusions,
    coverage: e.coverage,
    partial: e.partial,
    metrics: e.metrics
      ? {
          total: e.metrics.total ?? null,
          correct: e.metrics.correct ?? null,
          wrong: e.metrics.wrong ?? null,
          missed: e.metrics.missed ?? null,
          falseRejects: e.metrics.falseRejects ?? null,
          review: e.metrics.review ?? null,
        }
      : null,
  };
}

export function createHttpEvaluations(http: Http, pollMs: number): EvaluationApi {
  return {
    async list(projectId, modelId) {
      const items = await http.get<ManifestEvaluation[]>(
        `${base(projectId)}/models/${encodeURIComponent(modelId)}/evaluations`,
      );
      return items.map(reevaluationFromServer).sort((a, b) => b.evaluatedAt - a.evaluatedAt);
    },
    async run(projectId, modelId, onWait) {
      const raw = await settleEvaluation<ManifestEvaluation>(
        http,
        projectId,
        `${base(projectId)}/models/${encodeURIComponent(modelId)}/evaluations`,
        undefined,
        pollMs,
        onWait,
      );
      return reevaluationFromServer(raw);
    },
  };
}

/** 서버의 inputChanges(사진 id 목록) → 화면의 장수 */
export function inputChangesFromServer(
  items: readonly InputChanges[] | null | undefined,
): InputChange[] | undefined {
  if (!items) return undefined;
  return items.map((c) => ({
    modelId: c.modelId,
    running: c.running,
    active: c.active,
    added: c.added.length,
    removed: c.removed.length,
    edited: c.edited.length,
    count: c.count,
  }));
}
