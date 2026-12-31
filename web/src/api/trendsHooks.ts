import { useQuery } from '@tanstack/react-query';
import { useWaitingQuery } from './cacheWrite';
import { useOperationDay } from './operationDay';
import { storageWarning } from './storageWarning';
import { useApi } from './context';
import type { DecisionSearchQuery } from './trends';

/** 운영 현황에서 14일 추이와 전체 기간의 라인 재검을 같은 응답으로 읽는다. */
export function useOverviewTrends(projectId: string) {
  return useOperationTrends(projectId, 14, 30_000);
}

/** 운영 추이. 결정 기록이 바뀌면(재검 확정 등) 같이 다시 읽도록 `decisions` 열쇠 아래에 둔다. */
export function useOperationTrends(projectId: string, days: number, interval = 60_000) {
  const trends = useApi().trends;
  const calendar = useOperationDay(projectId, !!trends);
  // 남은 라인 재검의 수도 이 답에서 온다.
  return useWaitingQuery({
    queryKey: ['decisions', projectId, 'trends', days, calendar.data?.day],
    queryFn: () => (trends as NonNullable<typeof trends>).trends(projectId, days),
    enabled: Boolean(trends),
    // 이전 기록을 정리하는 동안은 요청마다 정리가 조금씩 진행되므로 자주 부른다.
    refetchInterval: (query) =>
      storageWarning(query.state.error) ? 10000 : query.state.data?.preparing ? 2500 : interval,
  });
}

/** 결정 기록 검색 한 쪽. 검색어도 불량 종류도 없으면 부르지 않는다. */
export function useDecisionSearch(
  projectId: string,
  query: DecisionSearchQuery | null,
  interval?: number,
) {
  const trends = useApi().trends;
  return useQuery({
    // 조건이 달라지면 다른 사진의 판정이 섞이지 않도록 이전 검색 결과를 쓰지 않는다.
    queryKey: ['decisions', projectId, 'search', query],
    queryFn: () =>
      (trends as NonNullable<typeof trends>).search(projectId, query as DecisionSearchQuery),
    enabled: Boolean(trends && query),
    refetchInterval: interval,
  });
}
