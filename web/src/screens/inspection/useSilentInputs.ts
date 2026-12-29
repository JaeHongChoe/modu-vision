import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useApi } from '../../api';

/**
 * 받고 있지만 예상 간격 안에 새 사진이 없는 실시간 검사의 번호. 운영 현황과 같은 서버 판단(inputStopped)을 쓰므로
 * 같은 입력을 화면마다 다르게 부르지 않는다. 지켜보는 검사가 없으면 읽지 않는다.
 */
export function useSilentInputs(projectId: string, watching: boolean): ReadonlySet<string> {
  const api = useApi();
  const { data } = useQuery({
    queryKey: ['operations-status', projectId],
    queryFn: () => api.operationsStatus(projectId),
    enabled: watching,
    refetchInterval: 15_000,
  });
  return useMemo(
    () => new Set((data?.watches ?? []).filter((w) => w.inputStopped).map((w) => w.id)),
    [data],
  );
}
