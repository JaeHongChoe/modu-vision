import { useRef } from 'react';
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { periodicRead, useRefreshAtMidnight } from './siteRefresh';
import { useApi } from './context';
import { ApiError } from './types';
import type { RoutingForecast } from './generated';
import type { Project } from './types';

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
 * 기준을 저장했거나 다시 평가한 뒤: 앞의 답은 이미 다른 물음의 답이므로 버리고 새로 묻는다. 새 답이 올 때까지 화면은 확인 중이다.
 * 저장의 답이 새 설정 번호를 바로 주지 않는 곳에서 부른다. 설정 번호가 바뀌면 훅이 스스로 앞의 답을 거둔다 (V4).
 */
export const dropRoutingForecast = (qc: QueryClient, projectId: string) =>
  void qc.resetQueries({ queryKey: ['results', projectId, 'routing-forecast'] });

export function useRoutingForecast(projectId: string, modelId: string | null | undefined) {
  const api = useApi();
  const cache = useQueryClient();
  const queryKey = routingForecastKey(projectId, modelId ?? 'none');
  const {
    data,
    isFetching: asking,
    isError,
    error,
    refetch,
  } = useQuery<RoutingForecast>({
    queryKey,
    queryFn: () => api.routingForecast!(projectId, modelId as string),
    enabled: Boolean(modelId && api.routingForecast),
    retry: false,
    ...periodicRead,
  });
  useRefreshAtMidnight(refetch, Boolean(modelId && api.routingForecast));
  // 다른 창에서 검사 영역이나 판정 기준을 바꿀 수 있다. 화면을 새로 열 때는 재확인 전의 지난번 수치를 쓰지 않는다.
  // 이미 보인 답을 다시 물을 때(연결 복구, 창 복귀, 5분마다)는 새 답이 올 때까지 둔다: 단추와 초점이 사라지지 않는다 (R742).
  // 판정 기준, 목표, 검사 영역, 양품 이름표가 바뀌면 프로젝트의 설정 번호가 바뀐다: 그때는 같은 물음이 아니다 (V4).
  const shown = useRef<string>();
  const settings = cache.getQueryData<Project>(['project', projectId])?.settingsRevision;
  const key = [...queryKey, settings].join('/');
  if (isError || !data) shown.current = undefined;
  else if (data && !asking) shown.current = key;
  const isFetching = asking && shown.current !== key;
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
