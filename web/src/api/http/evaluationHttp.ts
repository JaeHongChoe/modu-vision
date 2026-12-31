import type {
  EvaluationPending,
  InputChanges,
  ManifestEvaluation,
  MissedEvaluationPage,
} from '../generated';
import type { EvaluationApi, EvaluationStage, InputChange, Reevaluation } from '../types';
import { finished, type Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;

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
  key?: string,
): Promise<T> {
  if (!key)
    return http.admission('모델 비교가', path, body, (number) =>
      settleEvaluation<T>(http, projectId, path, body, pollMs, onWait, number),
    );
  const first = await http.postWithStatus<T | EvaluationPending>(path, body, key);
  if (first.status !== 202) return first.data as T;
  const job = await finished(http.jobs, projectId, first.data as EvaluationPending, pollMs, onWait);
  return job.result as T;
}

/** 학습 결과 조회. 서버가 평가를 작업으로 넘기면(202) 끝날 때까지 기다리며 단계를 알린다. */
export function settledResults<T>(
  http: Http,
  projectId: string,
  path: string,
  pollMs: number,
  onWait?: (stage: EvaluationStage) => void,
): Promise<T> {
  return http.settled<T>(path, { projectId, pollMs, ...(onWait ? { onWait } : {}) });
}

export function reevaluationFromServer(e: ManifestEvaluation): Reevaluation {
  const m = e.metrics;
  // 다시 평가 때의 사진별 놓침 기록을 쓴다. 이후 바뀔 수 있는 프로젝트의 양품 이름표로 판단하지 않는다.
  const calls = m?.photos;
  const inspection = m?.missed == null && m?.falseRejects != null && calls?.length === m.total;
  const missUnavailable =
    inspection && calls?.length && m.wrong != null && calls.every((row) => row.missed === null)
      ? 'normal_label_changed'
      : inspection && m.defects === 0 && calls?.every((row) => row.missed === false)
        ? 'no_defects'
        : null;
  return {
    id: e.id,
    modelId: e.modelId,
    evaluatedAt: e.evaluatedAt,
    passThreshold: e.passThreshold,
    failThreshold: e.failThreshold,
    evaluatedBy: e.evaluatedBy,
    originalTotal: e.originalTotal,
    evaluated: e.evaluated,
    excluded: e.excluded,
    exclusions: e.exclusions,
    coverage: e.coverage,
    partial: e.partial,
    labelChanges: e.labelChanges ?? null,
    recordedMisses: e.recordedMisses ?? null,
    metrics: e.metrics
      ? {
          ...(missUnavailable ? { missUnavailable } : {}),
          total: e.metrics.total ?? null,
          ...(e.metrics.failed != null ? { failed: e.metrics.failed } : {}),
          correct: e.metrics.correct ?? null,
          wrong: e.metrics.wrong ?? null,
          missed: e.metrics.missed ?? null,
          falseRejects: e.metrics.falseRejects ?? null,
          review: e.metrics.review ?? null,
          ...(e.metrics.modelReview != null ? { modelReview: e.metrics.modelReview } : {}),
          ...(e.metrics.recordedReview != null ? { recordedReview: e.metrics.recordedReview } : {}),
          ...(e.metrics.heldPasses != null ? { heldPasses: e.metrics.heldPasses } : {}),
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
    async run(projectId, modelId, onWait, expectedRegionRevision, key) {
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
        key,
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
