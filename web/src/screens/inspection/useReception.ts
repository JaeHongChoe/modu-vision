import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useApi } from '../../api';
import type { InspectionRun } from '../../api';
import type { Reception } from '../../domain/inspection';

const live = (run: Pick<InspectionRun, 'watch' | 'state' | 'deletedAt'>) =>
  Boolean(run.watch) && run.state === 'running' && !run.deletedAt;

/**
 * 실시간 검사에 새 사진이 오는가. 운영 현황과 같은 서버 판단(inputStopped)을 쓰므로 같은 입력을 화면마다 다르게 부르지
 * 않는다. 검사 목록은 실행 중인데 운영 상태는 멈춤이면 어느 쪽이 먼저인지 모르므로 받는 중이라고 하지 않고 바로 다시 묻는다.
 * 서버의 답이 없으면 받는 중이라고 하지 않고 모른다고 하며, 15초마다 다시 묻는다. 지켜보는 검사가 없으면 묻지 않는다.
 */
export function useReception(
  projectId: string,
  runs: readonly Pick<InspectionRun, 'id' | 'watch' | 'state' | 'deletedAt'>[],
) {
  const api = useApi();
  const asked = runs.some(live);
  const query = useQuery({
    queryKey: ['operations-status', projectId],
    queryFn: () => api.operationsStatus(projectId),
    enabled: asked,
    refetchInterval: 15_000,
  });
  const stopped = (runId: string) => {
    const state = query.data?.watches.find((w) => w.id === runId)?.state;
    return state === 'stopped' || state === 'paused';
  };
  const differing = runs
    .filter((run) => live(run) && stopped(run.id))
    .map((run) => run.id)
    .join(' ');
  const { refetch } = query;
  useEffect(() => {
    if (differing) void refetch({ cancelRefetch: false });
  }, [differing, refetch]);
  const of = (runId: string): Reception => {
    const source = query.data?.watches.find((w) => w.id === runId);
    // 마지막 답이 끊김이면 그 뒤의 조회가 실패해도 경고를 거두지 않는다.
    if (source?.inputStopped) return 'silent';
    if (query.isError) return 'unknown';
    if (!query.data) return 'checking';
    if (stopped(runId)) return 'checking';
    return source ? 'receiving' : 'unknown';
  };
  return {
    of,
    /** 새 사진이 와야 하는 간격(초). 모르면 null */
    interval: (runId: string) =>
      query.data?.watches.find((w) => w.id === runId)?.expectedIntervalSeconds ?? null,
    /** 조회하지 못한 까닭. 화면은 이때 모른다는 문장과 다시 시도를 함께 보인다. */
    error: asked ? query.error : null,
    retry: () => void query.refetch(),
  };
}
