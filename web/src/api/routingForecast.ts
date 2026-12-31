import { useEffect, useRef } from 'react';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { periodicRead, useRefreshAtMidnight } from './siteRefresh';
import { useApi } from './context';
import { routing } from '../messages.routing';
import { beginRequest, storeRead, useQuery } from './cacheWrite';
import { ApiError } from './types';
import type { RoutingForecast } from './generated';
import type { Api, Project, Reevaluation } from './types';

/**
 * 지금 설정이 사람에게 보내는 양과 자동 합격에 아직 없는 근거.
 * 서버 계약: GET /projects/{id}/models/{modelId}/routing-forecast (backend/api/v2/routing_forecast.py).
 * 평가 사진을 모델 보고서·검사와 같은 판정 규칙으로 나누고, 하루 검사량(최근 기록, 없으면 예시 1,000장)에 곱한다.
 */
export type { DailyLoad, RoutedCounts, RoutingForecast } from './generated';

/** 결과 키 아래에 둔다: 기준 저장·재학습이 결과를 다시 읽을 때 함께 다시 읽는다. */
export const routingForecastKey = (projectId: string, modelId: string) =>
  ['results', projectId, 'routing-forecast', modelId] as const;

/**
 * 예상량은 그 답이 기대는 모든 것으로 이름을 붙인다: 설정 번호(판정 기준, 목표, 검사 영역, 양품 이름표)와 그 모델의 가장 새 평가.
 * 서버의 답이 두 값을 스스로 말하고(settingsRevision, evaluationId), 화면은 그 값이 지금의 값일 때만 지금의 답으로 쓴다
 * (V4, V17, V18, V19, V29).
 */
const evaluationsKey = (projectId: string, modelId: string) => [
  'reevaluations',
  projectId,
  modelId,
];
const projectKey = (projectId: string) => ['project', projectId];

interface Present {
  settings: string | null | undefined;
  evaluation: string | null | undefined;
}
/** 화면이 지금 아는 설정 번호와 그 모델의 가장 새 평가. 읽지 못한 값은 undefined다. */
const presentOf = (qc: QueryClient, projectId: string, modelId: string): Present => {
  const history = qc.getQueryData<Reevaluation[]>(evaluationsKey(projectId, modelId));
  return {
    settings: qc.getQueryData<Project>(projectKey(projectId))?.settingsRevision ?? undefined,
    evaluation: history && (history[0]?.id ?? null),
  };
};

/** 화면이 모르는 값은 다르다고 하지 않는다. 답이 한 값이라도 다르게 말하면 지난 답이다. */
const sameBasis = (answer: RoutingForecast, now: Present) =>
  (now.settings === undefined || answer.settingsRevision === now.settings) &&
  (now.evaluation === undefined || answer.evaluationId === now.evaluation);

/** 지금부터 읽어 넣는다. 읽지 못하면 확인하지 못한 것이므로 실패한다 (V34). */
async function readNow<T>(qc: QueryClient, queryKey: readonly unknown[], read: () => Promise<T>) {
  const since = beginRequest();
  const value = await read();
  storeRead(qc, queryKey, since, value);
  return value;
}

const ASKS = 3;
/**
 * 예상량을 묻고, 답이 온 뒤에 설정과 평가 이력을 새로 읽어 견준다. 답이 오는 동안 다른 창에서 설정을 저장하거나 다시
 * 평가했으면 이 창은 그 일을 모르므로 자기가 알던 것과 견주는 것으로는 모자란다 (V29, V33). 다르면 다시 묻고, 거듭 달라지면
 * 읽지 못한 것으로 한다. 둘 가운데 하나라도 읽지 못하면 그 실패가 예상량의 실패다 (V34).
 */
export async function askRoutingForecast(
  api: Api,
  qc: QueryClient,
  projectId: string,
  modelId: string,
) {
  for (let n = 0; n < ASKS; n++) {
    const answer = await api.routingForecast!(projectId, modelId);
    const [project, history] = await Promise.all([
      readNow(qc, projectKey(projectId), async () => api.getProject(projectId)),
      api.evaluations &&
        readNow(qc, evaluationsKey(projectId, modelId), async () =>
          api.evaluations!.list(projectId, modelId),
        ),
    ]);
    const read: Present = {
      settings: project.settingsRevision ?? null,
      evaluation: history && (history[0]?.id ?? null),
    };
    if (
      answer.settingsRevision != null &&
      answer.evaluationId !== undefined &&
      sameBasis(answer, read) &&
      sameBasis(answer, presentOf(qc, projectId, modelId))
    )
      return answer;
  }
  throw new ApiError('settings_changing', routing.changing);
}

/**
 * 결과 화면이 보이는 동안 설정 번호와 평가 이력을 읽는 간격. 다른 창에서 저장하거나 다시 평가한 것은 늦어도 이 간격과 답을 받는
 * 시간 뒤에 보인다. 창으로 돌아오면 간격을 기다리지 않는다.
 */
export const BASIS_READ_MS = 30_000;
const basisRead = {
  refetchInterval: BASIS_READ_MS,
  // 자리마다 따로 읽지 않게 한다: 간격 안에 읽은 답은 새로 연 자리도 함께 쓴다.
  staleTime: BASIS_READ_MS,
  refetchOnWindowFocus: 'always',
  // 값은 presentOf가 읽으므로 조회 도구는 이 화면이 답을 쓰는지 모른다. 답이 바뀌면 다시 그리라고 적어 둔다.
  notifyOnChangeProps: ['data', 'isError', 'error'] as ('data' | 'isError' | 'error')[],
} as const;

/** 이 창이 마지막으로 결과를 읽은 근거. 다른 창이 바꾼 것을 알게 되면 그 결과와 모델 목록도 다시 읽는다. */
const resultsRead = new WeakMap<QueryClient, Map<string, string>>();
function rereadResults(qc: QueryClient, projectId: string, modelId: string, present: Present) {
  if (present.settings === undefined || present.evaluation === undefined) return;
  const seen = resultsRead.get(qc) ?? new Map<string, string>();
  resultsRead.set(qc, seen);
  const id = JSON.stringify([projectId, modelId]);
  const now = JSON.stringify(present);
  const last = seen.get(id);
  seen.set(id, now);
  if (last === undefined || last === now) return;
  for (const queryKey of [
    ['results', projectId],
    ['models', projectId],
  ])
    void qc.invalidateQueries(
      { queryKey, predicate: (query) => query.queryKey[2] !== 'routing-forecast' },
      { cancelRefetch: false },
    );
}

/**
 * 기준을 저장한 뒤: 앞의 답은 이미 다른 물음의 답이므로 버리고 새로 묻는다. 새 답이 올 때까지 화면은 확인 중이다.
 * 저장의 답이 새 설정 번호를 바로 주지 않는 곳에서만 부른다.
 */
export const dropRoutingForecast = (qc: QueryClient, projectId: string) =>
  void qc.resetQueries({ queryKey: ['results', projectId, 'routing-forecast'] });

export function useRoutingForecast(projectId: string, modelId: string | null | undefined) {
  const api = useApi();
  const cache = useQueryClient();
  const id = modelId ?? 'none';
  const queryKey = routingForecastKey(projectId, id);
  const {
    data,
    isFetching: asking,
    isError: unanswered,
    error: failure,
    refetch,
  } = useQuery<RoutingForecast>({
    queryKey,
    queryFn: () => askRoutingForecast(api, cache, projectId, id),
    enabled: Boolean(modelId && api.routingForecast),
    retry: false,
    ...periodicRead,
  });
  useRefreshAtMidnight(refetch, Boolean(modelId && api.routingForecast));
  // 설정과 평가 이력은 물을 때 한 번 읽는다. 그 뒤에는 여기서 이어 읽어, 다른 창에서 바뀐 것을 간격 안에 안다.
  const known = (queryKey: readonly unknown[]) =>
    Boolean(modelId && api.routingForecast && cache.getQueryData(queryKey) !== undefined);
  const settings = useQuery<Project>({
    queryKey: projectKey(projectId),
    queryFn: () => api.getProject(projectId),
    enabled: known(projectKey(projectId)),
    ...basisRead,
  });
  const history = useQuery<Reevaluation[]>({
    queryKey: evaluationsKey(projectId, id),
    queryFn: () => api.evaluations!.list(projectId, id),
    enabled: Boolean(api.evaluations) && known(evaluationsKey(projectId, id)),
    ...basisRead,
  });
  const present = presentOf(cache, projectId, id);
  const { settings: revision, evaluation } = present;
  useEffect(
    () => rereadResults(cache, projectId, id, { settings: revision, evaluation }),
    [cache, projectId, id, revision, evaluation],
  );
  const current = !!data && sameBasis(data, present);
  // 지금의 설정이나 평가를 읽지 못했으면 앞서 확인한 번호로 지금의 답이라고 하지 않는다 (V34).
  const isError = unanswered || settings.isError || history.isError;
  const error = failure ?? settings.error ?? history.error;
  // 화면을 새로 열 때는 재확인 전의 지난번 수치를 쓰지 않는다. 이미 보인 답을 같은 근거로 다시 물을 때(연결 복구, 창 복귀,
  // 5분마다)는 새 답이 올 때까지 둔다: 단추와 초점이 사라지지 않는다 (R742).
  const shown = useRef<string>();
  const key = JSON.stringify([queryKey, present]);
  if (isError || !current) shown.current = undefined;
  else if (!asking) shown.current = key;
  // 다른 근거로 물은 답이 남아 있으면 확인 중이고, 지금의 근거로 다시 묻는다.
  const outdated = !!data && !isError && !current;
  const again = outdated && !asking;
  useEffect(() => {
    // 한 화면의 여러 자리가 이 답을 함께 쓴다. 먼저 보낸 물음이 있으면 그것을 같이 기다린다.
    if (again) void refetch({ cancelRefetch: false });
  }, [again, refetch]);
  const isFetching = outdated || (asking && shown.current !== key);
  return {
    data: isFetching || isError ? undefined : data,
    // 이름표 단추만 같은 모델의 마지막 답을 유지한다. 판정과 운영 수치는 새 답을 기다린다.
    ...(data ? { labelReview: data.modelUse ?? null } : {}),
    isFetching,
    isError,
    refetch,
    ...(error instanceof ApiError && error.code === 'records_preparing' ? { preparing: true } : {}),
  };
}
