import { useQuery } from '@tanstack/react-query';
import { browserDay } from '../domain/operationTime';
import { useApi } from './context';
import { ApiError } from './types';

/** 동일 프로젝트에서 입력·오늘 검사·결정 기록이 같은 서버 날짜를 쓴다. */
export function useOperationDay(projectId: string, active = true) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['operation-day', projectId],
    enabled: Boolean(site && active),
    queryFn: async () => {
      try {
        const day = await site!.operationDay(projectId);
        return { ...day, legacy: false };
      } catch (error) {
        if (!(error instanceof ApiError && error.code === 'http-404')) throw error;
        return { ...browserDay(), legacy: true };
      }
    },
    refetchOnWindowFocus: 'always',
    refetchInterval: (q) => {
      const d = q.state.data;
      if (!d || q.state.error) return 30_000;
      // PC 시계가 서버와 달라도 다음 자정에 갱신한다.
      return Math.max(500, Math.min(60_000, Date.parse(d.end) - Date.parse(d.now) + 1));
    },
  });
}
