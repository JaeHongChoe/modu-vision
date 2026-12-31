import { useEffect, useRef } from 'react';
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { periodicRead, useRefreshAtMidnight } from './siteRefresh';
import { useApi } from './context';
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
 * 서버의 답에는 둘 다 없으므로(settingsRevision, evaluationId) 물을 때 화면이 알던 값을 적어 둔다. 적은 값이 실제보다
 * 오래될 수는 있어도 새로울 수는 없으므로, 지난 답을 지금의 답으로 읽는 일은 없다 (V4, V17, V18, V19).
 */
interface Asked {
  /** 지금 가고 있는 물음의 근거 */
  asking?: string | undefined;
  /** 받은 답의 근거와 받은 때 */
  basis?: string | undefined;
  at?: number | undefined;
}
const asked = new WeakMap<QueryClient, Map<string, Asked>>();
function askedOf(qc: QueryClient, projectId: string, modelId: string) {
  const all = asked.get(qc) ?? new Map<string, Asked>();
  asked.set(qc, all);
  const id = JSON.stringify([projectId, modelId]);
  const one = all.get(id) ?? {};
  all.set(id, one);
  return one;
}

const evaluationsKey = (projectId: string, modelId: string) => [
  'reevaluations',
  projectId,
  modelId,
];

/** 지금의 설정 번호와 그 모델의 가장 새 평가 */
const basisNow = (qc: QueryClient, projectId: string, modelId: string) =>
  JSON.stringify([
    qc.getQueryData<Project>(['project', projectId])?.settingsRevision ?? null,
    qc.getQueryData<Reevaluation[]>(evaluationsKey(projectId, modelId))?.[0]?.id ?? null,
  ]);

async function ask(api: Api, qc: QueryClient, projectId: string, modelId: string) {
  // 평가 이력을 모른 채 물으면 이력을 읽자마자 다시 물어야 한다. 이력을 읽지 못해도 예상량은 묻는다.
  if (api.evaluations?.list)
    await qc
      .ensureQueryData({
        queryKey: evaluationsKey(projectId, modelId),
        queryFn: () => api.evaluations!.list(projectId, modelId),
      })
      .catch(() => undefined);
  askedOf(qc, projectId, modelId).asking = basisNow(qc, projectId, modelId);
  return api.routingForecast!(projectId, modelId);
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
    dataUpdatedAt,
    isFetching: asking,
    isError,
    error,
    refetch,
  } = useQuery<RoutingForecast>({
    queryKey,
    queryFn: () => ask(api, cache, projectId, id),
    enabled: Boolean(modelId && api.routingForecast),
    retry: false,
    ...periodicRead,
  });
  useRefreshAtMidnight(refetch, Boolean(modelId && api.routingForecast));
  // 다시 평가한 기록이 바뀌면 이 답도 다시 견준다. 이력은 여기서 읽지 않고, 읽는 곳의 값을 함께 본다.
  useQuery<Reevaluation[]>({
    queryKey: evaluationsKey(projectId, id),
    queryFn: () => api.evaluations!.list(projectId, id),
    enabled: false,
  });
  const present = basisNow(cache, projectId, id);
  const note = askedOf(cache, projectId, id);
  if (asking) note.asking ??= present;
  else {
    // 받은 때가 그대로이면 물음이 취소되었거나 실패한 것이다: 남아 있는 답의 근거는 바뀌지 않는다.
    if (note.at !== dataUpdatedAt) {
      note.basis = note.asking ?? present;
      note.at = dataUpdatedAt;
    }
    note.asking = undefined;
  }
  const current = !!data && note.at === dataUpdatedAt && note.basis === present;
  // 화면을 새로 열 때는 재확인 전의 지난번 수치를 쓰지 않는다. 이미 보인 답을 같은 근거로 다시 물을 때(연결 복구, 창 복귀,
  // 5분마다)는 새 답이 올 때까지 둔다: 단추와 초점이 사라지지 않는다 (R742).
  const shown = useRef<string>();
  const key = [...queryKey, present].join('/');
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
