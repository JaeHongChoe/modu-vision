import { queryOptions } from '@tanstack/react-query';
import type { ProjectAccessApi } from './projectAccess';
import { PREPARATION_WAIT, waitForRecords } from './recordPreparation';

/**
 * 오늘의 확인 목록. 답을 기다리는 동안에는 간격이 지나도 다시 묻지 않는다. 저장한 뒤나 화면을 닫을 때는 앞의 요청을
 * 닫으므로, 한 화면의 같은 요청이 서버에 둘 남지 않는다.
 */
export function todayQuery(api: Pick<ProjectAccessApi, 'today'> | undefined, ids: string[]) {
  return queryOptions({
    ...waitForRecords,
    queryKey: ['review-queue', 'today', ids],
    queryFn: ({ signal }) => api!.today(ids, signal),
    enabled: ids.length > 0,
    staleTime: 0,
    refetchInterval: ({ state }) =>
      ids.some((id) => state.data?.unavailable[id] === 'records_preparing')
        ? PREPARATION_WAIT
        : 30_000,
    networkMode: 'always',
  });
}
