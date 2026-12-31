import { countWaiting } from '../../domain/waitingCount';
import { waitForRecords } from '../access/recordPreparation';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useWaitingQuery } from '../../api/cacheWrite';
import { useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, useRelease, type Project } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { lineReview as M } from '../../messages.review';
import { target } from '../access/TodayQueue';

export function useLineQueue(project: Project, focus?: string) {
  const api = useApi().projectAccess;
  const shared = Boolean(useCapabilities().teamSettings);
  const cache = useQueryClient();
  const navigate = useNavigate();
  const id = project.id;
  const canInspect = project.access?.actions.includes('inspect') ?? true;
  const offered = useRelease().line;
  const enabled = offered && canInspect && Boolean(api?.linePhotoUrl && api.confirmLine);
  const query = useWaitingQuery({
    ...waitForRecords,
    queryKey: ['review-queue', id, 'line', focus ?? 'start'],
    queryFn: () => api!.queue(id, { kind: 'line', summary: true, focus }),
    enabled,
    refetchOnMount: 'always',
    refetchInterval: 30_000,
  });
  const open = useMutation({
    mutationFn: async (item: QueueItem) => {
      const route = target(id, item);
      if (!route || item.kind !== 'line' || !enabled) throw new Error(M.unavailable);
      if (shared && !item.claimedBy) await api!.act(id, { item: item.id, action: 'claim' });
      return route;
    },
    onSuccess: (route) => navigate(route.path, { replace: !!focus, state: route.state }),
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', id] }),
  });
  // 요약을 지원하지 않는 서버의 상세 목록도 같은 순서로 연다.
  const items = enabled ? (query.data?.items.filter((item) => item.kind === 'line') ?? []) : [];
  const first = items.find((item) => item.claimedBy) ?? items[0];
  const current = items.find((item) => item.id === focus);
  // 사진이 있는 묶음과 사진 없는 묶음을 합한 수
  const { total } = countWaiting(items);
  const withoutPhoto = countWaiting(items.filter((item) => item.photoAvailable === false)).total;
  return { query, canInspect, enabled, shared, open, first, current, total, withoutPhoto };
}
