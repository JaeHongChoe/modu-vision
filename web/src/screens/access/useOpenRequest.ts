import { useLocation, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useApi } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { requestsKey } from './LabelRequest';

/** 읽을 수 없는 요청이 앞에 올 수 있어 한 건보다 조금 더 읽는다 */
const FEW = 10;

/** 이 사진에서 답을 기다리는 이름표 확인 요청. 다른 사람이 요청하거나 결정하면 곧 바뀐다. */
export function useOpenRequest(photoId: string | undefined) {
  const { projectId = '' } = useParams();
  const api = useApi().labelRequests;
  return useQuery({
    queryKey: [...requestsKey(projectId), 'open', photoId ?? 'none'],
    queryFn: () => api!.list(projectId, 'open', FEW, 0, photoId),
    enabled: Boolean(api && projectId && photoId),
    refetchInterval: 30_000,
  }).data?.items.find((r) => r.photoId === photoId && r.state === 'open');
}

/** 맡은 이름표 확인 요청이 이 사진의 것이면 그 요청 */
export function useClaimedRequest(photoId: string | undefined) {
  const state = useLocation().state as { assignment?: QueueItem; photoId?: string } | null;
  const item = state?.assignment;
  return item?.kind === 'correction' && photoId !== undefined && state?.photoId === photoId
    ? item.correction
    : undefined;
}

/**
 * 확인 요청이 열려 있어 표시를 고칠 수 없는 사진인지. 요청을 맡은 사람도 같다. 표시를 고쳐 달라는 요청만은 맡은
 * 사람이 고친다. 서버도 같은 저장을 거절한다.
 */
export function useMarksHeld(photoId: string | undefined) {
  const claimed = useClaimedRequest(photoId);
  const open = useOpenRequest(photoId);
  return claimed ? claimed.proposal.kind !== 'revise' : Boolean(open);
}
