import { useQuery } from '@tanstack/react-query';
import { useApi } from './context';

/** 합격 취소의 경고를 다시 읽는 간격. 사본의 이동과 수신 확인은 서버가 알려 주지 않는다. */
export const WITHDRAWAL_READ_MS = 15_000;

/**
 * 프로젝트 전체의 경고(운영 현황의 답). 화면의 기억이 아니라 이 답이 경고의 근거이다: 새로 고친 화면과 다른 탭의 화면도
 * 여기에서 안다. 검사의 판정을 보이는 화면은 열 때(`opening`), 다시 보일 때, 그리고 정해진 간격으로 읽는다. 사진과 단추는
 * 이 답을 기다리지 않는다. 답을 적어 두는 일은 withdrawalWarnings.ts가 한다.
 */
export function useWithdrawalStatus(
  projectId: string,
  { opening = false, enabled = true }: { opening?: boolean; enabled?: boolean } = {},
) {
  const api = useApi();
  const query = useQuery({
    queryKey: ['operations-status', projectId],
    queryFn: () => api.operationsStatus(projectId),
    enabled,
    staleTime: WITHDRAWAL_READ_MS,
    refetchOnMount: opening ? 'always' : true,
    refetchOnWindowFocus: 'always',
    refetchInterval: WITHDRAWAL_READ_MS,
  });
  // 앞의 화면이 읽은 답은 간격보다 오래되지 않았을 때만 이 화면의 첫 답으로 삼는다.
  const waiting =
    enabled && !query.isError && (!query.data || (query.isStale && !query.isFetchedAfterMount));
  return { query, waiting };
}
