import { useQuery } from '@tanstack/react-query';
import { periodicRead, useRefreshAtMidnight } from './siteRefresh';
import { useApi } from './context';
import { ApiError } from './types';
import type { RoutingForecast } from './generated';

/**
 * 지금 설정이 사람에게 보내는 양과 자동 합격에 아직 없는 근거.
 * 서버 계약: GET /projects/{id}/models/{modelId}/routing-forecast (backend/api/v2/routing_forecast.py).
 * 평가 사진을 모델 보고서·검사와 같은 판정 규칙으로 나누고, 하루 검사량(최근 기록, 없으면 예시 1,000장)에 곱한다.
 */
export type { DailyLoad, RoutedCounts, RoutingForecast } from './generated';

/** 결과 키 아래에 둔다: 기준 저장·재학습이 결과를 다시 읽을 때 함께 다시 읽는다. */
export const routingForecastKey = (projectId: string, modelId: string) =>
  ['results', projectId, 'routing-forecast', modelId] as const;

export function useRoutingForecast(projectId: string, modelId: string | null | undefined) {
  const api = useApi();
  const { data, isFetching, isError, error, refetch } = useQuery<RoutingForecast>({
    queryKey: routingForecastKey(projectId, modelId ?? 'none'),
    queryFn: () => api.routingForecast!(projectId, modelId as string),
    enabled: Boolean(modelId && api.routingForecast),
    retry: false,
    ...periodicRead,
  });
  useRefreshAtMidnight(refetch, Boolean(modelId && api.routingForecast));
  // 다른 창에서 검사 영역이나 판정 기준을 바꿀 수 있다. 재확인 전에는 지난번 수치를 근거로 쓰지 않는다.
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
