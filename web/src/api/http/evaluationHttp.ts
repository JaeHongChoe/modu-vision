import type {
  EvaluationPending,
  InputChanges,
  JobResponse,
  ManifestEvaluation,
  MissedEvaluationPage,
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

/** 202로 넘겨받은 작업이 끝날 때까지 조회한다. 실패하면 서버가 말한 이유로 ApiError를 던진다. */
async function finished(
  http: Http,
  projectId: string,
  pending: EvaluationPending,
  pollMs: number,
  onWait?: (stage: EvaluationStage) => void,
): Promise<JobResponse> {
  onWait?.(stageOf(pending.stage));
  for (;;) {
    await sleep(pollMs);
    const job = await http.get<JobResponse>(
      `${base(projectId)}/jobs/${encodeURIComponent(pending.id)}`,
    );
    if (job.state === 'done' && job.result) return job;
    if (job.state === 'failed' || job.state === 'stopped') {
      const code = job.code ?? 'evaluation_failed';
      throw new ApiError(code, friendlyMessage(code, job.error ?? M.evaluationFailed));
    }
    onWait?.(stageOf(job.stage));
  }
}

/**
 * 비교·다시 평가 요청. 서버는 20초 안에 끝나면 바로 결과를, 넘기면 202와 작업 번호를 준다.
 * 202이면 작업을 조회해 끝난 결과를 돌려준다.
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
  const job = await finished(http, projectId, first.data as EvaluationPending, pollMs, onWait);
  return job.result as T;
}

/**
 * 학습 결과 조회. 사진이 많은 모델을 처음 열면 서버가 사진을 학습 당시 기록과 비교하고 평가하는 일을
 * 작업으로 넘긴다(202). 작업이 끝나면 저장된 결과를 다시 읽는다. 작업이 실패했을 때도 한 번 다시 읽는다:
 * 어느 사진이 달라졌는지는 그 응답에 있고, 서버는 이미 비교한 사진을 다시 비교하지 않는다.
 */
export async function settledResults<T>(
  http: Http,
  projectId: string,
  path: string,
  pollMs: number,
  onWait?: (stage: EvaluationStage) => void,
): Promise<T> {
  let failure: ApiError | null = null;
  for (;;) {
    const answer = await http.getWithStatus<T | EvaluationPending>(path);
    if (answer.status !== 202) return answer.data as T;
    if (failure) throw failure;
    try {
      await finished(http, projectId, answer.data as EvaluationPending, pollMs, onWait);
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      failure = e;
    }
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
          ...(e.metrics.failed != null ? { failed: e.metrics.failed } : {}),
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
    async missedPhotos(projectId, modelId, evaluationId, offset, limit, metric = 'missed') {
      const root = `${base(projectId)}/models/${encodeURIComponent(modelId)}`;
      const page = await http.get<MissedEvaluationPage>(
        `${root}/evaluations/${encodeURIComponent(evaluationId)}/missed?offset=${offset}&limit=${limit}${metric === 'wrong' ? '&metric=wrong' : ''}`,
      );
      return {
        total: page.total,
        items: page.items.map((row) => {
          const path = `${root}/evidence/photos/${encodeURIComponent(row.id)}`;
          const preview = http.url(`${path}/preview`);
          return {
            id: row.id,
            file: row.name,
            url: http.url(`${path}/thumbnail`),
            preview,
            ...(row.width && row.height
              ? {
                  original: {
                    width: row.width,
                    height: row.height,
                    url: page.canExport ? http.url(`${path}/original`) : preview,
                  },
                }
              : {}),
            truth: row.truth ?? [],
            prediction: row.prediction,
            modelVerdict: row.modelVerdict,
            verdict: row.verdict,
          };
        }),
      };
    },
    async list(projectId, modelId) {
      const items = await http.get<ManifestEvaluation[]>(
        `${base(projectId)}/models/${encodeURIComponent(modelId)}/evaluations`,
      );
      return items.map(reevaluationFromServer).sort((a, b) => b.evaluatedAt - a.evaluatedAt);
    },
    async run(projectId, modelId, onWait, expectedRegionRevision) {
      const revision =
        expectedRegionRevision === undefined
          ? ''
          : `?expectedRegionRevision=${expectedRegionRevision}`;
      const raw = await settleEvaluation<ManifestEvaluation>(
        http,
        projectId,
        `${base(projectId)}/models/${encodeURIComponent(modelId)}/evaluations${revision}`,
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
    ...(c.splitOnlyCount !== undefined ? { splitOnlyCount: c.splitOnlyCount } : {}),
    count: c.count,
  }));
}
