import { useEffect } from 'react';
import { replaceEqualDeep, useQueryClient } from '@tanstack/react-query';
import { extendRead, useQuery } from './cacheWrite';
import { appendPage, keepLoaded } from '../domain/datasetPages';
import { useApi } from './context';
import type { Dataset } from './types';

/**
 * 검출·분할 사진의 이어 받기. getDataset이 첫 쪽만 주고 more를 남기면 나머지 쪽을 배경에서 차례로 받아 붙인다.
 * 같은 프로젝트를 여러 화면이 보고 있어도 쪽마다 요청은 한 번이다(같은 쿼리 키).
 */
export function useDatasetMore(projectId: string, data: Dataset | undefined) {
  const api = useApi();
  const qc = useQueryClient();
  const cursor =
    data && (data.kind === 'detection' || data.kind === 'segmentation')
      ? data.more?.cursor
      : undefined;
  const page = useQuery({
    queryKey: ['datasetMore', projectId, cursor],
    queryFn: () =>
      (api.getDatasetMore as NonNullable<typeof api.getDatasetMore>)(projectId, cursor as string),
    enabled: Boolean(cursor && api.getDatasetMore),
    // 붙인 뒤에는 버린다. 다시 읽어 같은 커서가 다시 나오면 새로 받는다.
    gcTime: 0,
    staleTime: Infinity,
    retry: 2,
  });
  useEffect(() => {
    if (!cursor || !page.data) return;
    extendRead<Dataset>(
      qc,
      ['dataset', projectId],
      ['datasetMore', projectId, cursor],
      (d, latest) => appendPage(d, cursor, page.data, latest),
    );
  }, [qc, projectId, cursor, page.data]);
  return page;
}

/** 다시 읽은 첫 쪽에 직전 목록의 뒤쪽을 이어 둔다 (useQuery의 structuralSharing) */
export function keepLoadedSharing(old: unknown, fresh: unknown): unknown {
  const kept = keepLoaded(old as Dataset | undefined, fresh as Dataset);
  return replaceEqualDeep(old, kept);
}
