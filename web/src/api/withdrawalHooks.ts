import { useEffect, useRef } from 'react';
import { focusManager, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';

/** 보이는 탭이 프로젝트의 경고를 다시 읽는 간격. 사본의 이동과 수신 확인은 서버가 알려 주지 않는다. */
export const WITHDRAWAL_READ_MS = 30_000;

/**
 * 프로젝트 전체의 경고(운영 현황의 답)를 읽는 한 곳. 프로젝트의 틀(ProjectWarnings)만 부르며, 다른 화면은 경고 때문에
 * 따로 읽거나 시계를 두지 않는다. 프로젝트의 화면(`page`)을 열 때, 탭이 다시 보일 때, 보이는 동안 30초마다 읽는다.
 * 답을 적어 두는 일은 withdrawalWarnings.ts가 한다.
 */
export function useWithdrawalStatus(projectId: string, page: string) {
  const api = useApi();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ['operations-status', projectId],
    queryFn: () => api.operationsStatus(projectId),
    staleTime: WITHDRAWAL_READ_MS,
    refetchOnMount: 'always',
    // 다시 보일 때는 아래에서 새로 보낸다. 조회 도구는 가고 있던 요청에 합친다.
    refetchOnWindowFocus: false,
    refetchInterval: WITHDRAWAL_READ_MS,
  });
  const { refetch } = query;
  const shown = useRef(page);
  useEffect(() => {
    if (shown.current === page) return;
    shown.current = page;
    void refetch({ cancelRefetch: false });
  }, [page, refetch]);
  // 가려지기 전에 보낸 요청의 답은 다시 보인 뒤의 답이 아니다. 그 요청을 놓고 새 요청을 보낸다.
  useEffect(
    () =>
      focusManager.subscribe((visible) => {
        if (!visible) return;
        const queryKey = ['operations-status', projectId];
        void qc
          .cancelQueries({ queryKey, exact: true })
          .then(() => qc.refetchQueries({ queryKey, exact: true }));
      }),
    [projectId, qc],
  );
  // 앞서 읽은 답은 간격보다 오래되지 않았을 때만 첫 답으로 삼는다.
  const waiting = !query.isError && (!query.data || (query.isStale && !query.isFetchedAfterMount));
  return { query, waiting };
}
