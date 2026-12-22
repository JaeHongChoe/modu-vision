import { useQuery } from '@tanstack/react-query';
import { useCallback, useMemo, useState } from 'react';
import { useApi, type Project } from '../../api';
import { data } from '../../messages';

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
        {data.labelOrder.title}
      </label>
      {selected && (
        <p className="small muted" role="status">
          {query.isError
            ? query.error.message
            : query.isFetching
              ? data.labelOrder.loading
              : items?.length
                ? data.labelOrder.ready
                : data.labelOrder.empty}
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
