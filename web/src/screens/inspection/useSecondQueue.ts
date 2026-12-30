import { waitForRecords } from '../access/recordPreparation';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, type Project } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { overview as M } from '../../messages.operation';
import { checkCount, isInspectionCheck, nextCheck } from '../access/SecondInspectionCheck';
import { target } from '../access/TodayQueue';

/** 담당자가 두 번째로 확인할 검사 사진. 검사자에게는 이 사진이 평소의 재검이며, 이름표 확인은 오늘에 따로 모은다. */
export function useSecondQueue(project: Project) {
  const api = useApi().projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const id = project.id;
  const enabled = !!(
    useCapabilities().teamSettings &&
    api &&
    project.access?.actions.includes('inspect') &&
    project.access.actions.includes('manage')
  );
  const query = useQuery({
    ...waitForRecords,
    queryKey: ['review-queue', id, 'second'],
    queryFn: () => api!.queue(id, { kind: 'second', source: 'inspection', summary: true }),
    enabled,
    refetchOnMount: 'always',
    refetchInterval: 30_000,
  });
  const open = useMutation({
    mutationFn: async (item: QueueItem) => {
      const route = target(id, item);
      if (!enabled || !isInspectionCheck(item) || !route) throw new Error(M.todo.secondError);
      if (!item.claimedBy) await api!.act(id, { item: item.id, action: 'claim' });
      return route;
    },
    onSuccess: (route) => navigate(route.path, { state: route.state }),
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', id] }),
  });
  const items = enabled && query.isFetchedAfterMount && query.isSuccess ? query.data.items : [];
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
  return { enabled, query, open, lists };
}
