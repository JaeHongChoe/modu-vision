import { useQuery } from '@tanstack/react-query';
import { useCallback, useMemo, useState } from 'react';
import { useApi, type Project } from '../../api';

export function useLabelOrder(project: Project | undefined) {
  const api = useApi();
  const [selected, setSelected] = useState(false);
  const model = project?.activeModelId ?? project?.latestModelId;
  const enabled = Boolean(
    project && ['goodbad', 'kinds', 'location'].includes(project.task) && model && api.labelQueue,
  );
  const query = useQuery({
    queryKey: ['label-order', project?.id, model],
    queryFn: () => api.labelQueue!(project!.id, model!),
    enabled: enabled && selected,
    retry: false,
    staleTime: 0,
    refetchOnWindowFocus: false,
  });
  const items = enabled && selected ? query.data?.items : undefined;
  const rank = useMemo(() => new Map(items?.map((item, i) => [item.photoId, i])), [items]);
  const order = useCallback(
    <T,>(photos: T[], id: (p: T) => string) =>
      rank.size
        ? photos
            .slice()
            .sort((a, b) => (rank.get(id(a)) ?? Infinity) - (rank.get(id(b)) ?? Infinity))
        : photos,
    [rank],
  );
  const reason = (id: string) => items?.[rank.get(id) ?? -1]?.reasons[0];
  const control = enabled && (
    <div>
      <label>
        <input type="checkbox" checked={selected} onChange={(e) => setSelected(e.target.checked)} />{' '}
        추천 순서
      </label>
      {selected && (
        <p className="small muted" role="status">
          {query.isError
            ? query.error.message
            : query.isFetching
              ? '확인할 사진의 순서를 계산하고 있습니다.'
              : items?.length
                ? '모델의 판정과 사진의 차이를 참고해 미확인 사진을 먼저 표시합니다.'
                : '추천할 사진이 없습니다.'}
        </p>
      )}
      {selected && query.isError && (
        <button type="button" className="btn sm" onClick={() => void query.refetch()}>
          다시 시도
        </button>
      )}
    </div>
  );
  return { order, reason, control, recommended: enabled && selected };
}
