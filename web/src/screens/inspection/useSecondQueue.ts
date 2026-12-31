import { waitForRecords } from '../access/recordPreparation';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useWaitingQuery } from '../../api/cacheWrite';
import { useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, type Project } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { overview as M } from '../../messages.operation';
import { checkCount, isInspectionCheck, nextCheck } from '../access/SecondInspectionCheck';
import { target } from '../access/TodayQueue';

/**
 * 이 사람이 두 번째로 확인할 검사 사진. 서버가 이 사람에게 확인하라고 준 사진은 모델 조치가 있든 없든 모두 보인다 (LG3, LG9).
 * 첫 의견을 숨기는 프로젝트에서 검사자가 맡을 합격은 서버가 평소의 재검으로 주므로 여기에 오지 않는다. 이름표 확인은 오늘에 따로
 * 모은다.
 */
export function useSecondQueue(project: Project) {
  const api = useApi().projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const id = project.id;
  const shared = useCapabilities().teamSettings;
  const enabled = !!(
    shared &&
    api &&
    project.access?.actions.includes('inspect') &&
    project.access.actions.includes('manage')
  );
  const read =
    !!api &&
    (project.access?.actions.includes('review') ?? true) &&
    (project.access?.actions.includes('inspect') ?? true);
  const query = useWaitingQuery({
    ...waitForRecords,
    queryKey: ['review-queue', id, 'second', enabled],
    queryFn: async () => {
      // 검사별 재검 수에는 보류 장수가 섞일 수 있다. 사유가 있으면 같은 응답의 사진 묶음만 센다.
      const checks = await api!.queue(id, { kind: 'second', source: 'inspection', summary: true });
      return checks.modelStops?.some((stop) => stop.projectId === id)
        ? api!.queue(id, { summary: true })
        : checks;
    },
    enabled: read,
    refetchOnMount: 'always',
    refetchInterval: 30_000,
  });
  const open = useMutation({
    mutationFn: async (item: QueueItem) => {
      const route = target(id, item);
      if (!items.includes(item) || !isInspectionCheck(item) || !route)
        throw new Error(M.todo.secondError);
      if (!item.claimedBy) await api!.act(id, { item: item.id, action: 'claim' });
      return route;
    },
    onSuccess: (route) => navigate(route.path, { state: route.state }),
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', id] }),
  });
  const data = read && query.isSuccess ? query.data : undefined;
  const stops = data?.modelStops?.filter((stop) => stop.projectId === id) ?? [];
  const items = shared ? (data?.items.filter(isInspectionCheck) ?? []) : [];
  const photos = stops.length
    ? (data?.items.filter((item) => item.kind === 'inspection' || item.kind === 'blocked') ?? [])
    : [];
  // 오늘과 같이 나눈다: 기다리는 합격의 확인과 불합격의 확인은 서로 다른 목록이며, 연 화면의 남은 수도 그 목록의 수다.
  const lists = [false, true].flatMap((rejects) => {
    const own = items.filter((item) => (item.confirmsReject === true) === rejects);
    const first = nextCheck(own, '');
    return first
      ? [
          {
            rejects,
            first,
            total: checkCount(own),
            trialCount: checkCount(own.filter((item) => item.trial)),
          },
        ]
      : [];
  });
  return { shared, read, query, open, lists, stops, photos };
}
