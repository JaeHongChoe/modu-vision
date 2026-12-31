import { useQueryClient } from '@tanstack/react-query';
import { ApiError, keys, useApi } from '../../api';
import { beginRequest, storeRead, useQuery } from '../../api/cacheWrite';

/**
 * 다른 작업자가 재검을 확정해도 목록과 합격 근거를 새로 읽는다.
 * 프로젝트 자체를 오류로 바꾸면 화면 전체가 닫혀 입력 중인 기준을 잃는다.
 * 일시적인 장애는 여기에서만 처리하고 접근이 취소되면 상위 화면도 즉시 갱신한다.
 */
export function useReviewUpdates(id: string, poll: boolean) {
  const api = useApi();
  const cache = useQueryClient();
  return useQuery({
    queryKey: ['operation-review-updates', id],
    // 모델 지정 전에는 저장 후에만 조회한다. 507 경고에서 이 조회를 다시 실행할 수 있어야 한다.
    initialData: null,
    gcTime: 0,
    staleTime: 30_000,
    refetchInterval: poll ? 30_000 : false,
    refetchOnMount: false,
    refetchOnWindowFocus: poll,
    refetchOnReconnect: poll,
    queryFn: async ({ signal }) => {
      const key = keys.project(id);
      const since = beginRequest();
      const revision = cache.getQueryState(key)?.dataUpdateCount;
      void cache.invalidateQueries({ queryKey: keys.inspections(id) }, { cancelRefetch: false });
      try {
        const updated = await api.getProject(id);
        // 기준을 저장하거나 모델을 바꾸고 먼저 읽은 응답을 늦게 끝난 조회로 되돌리지 않는다.
        const current = cache.getQueryState(key);
        if (
          !signal.aborted &&
          current?.fetchStatus === 'idle' &&
          current.dataUpdateCount === revision
        )
          storeRead(cache, key, since, updated);
        return updated.id;
      } catch (error) {
        if (
          !signal.aborted &&
          error instanceof ApiError &&
          ['not_found', 'forbidden', 'unknown_project'].includes(error.code)
        )
          void cache.invalidateQueries({ queryKey: key });
        throw error;
      }
    },
  });
}
