import { useSaveMutation } from './saveMutation';
import { useQueryClient } from '@tanstack/react-query';
import { storeWrite, useQuery } from './cacheWrite';
import { useApi } from './context';
import { useRelease } from './release';
import { fullSettings, type LineOriginalSettings, type LineOriginalStatus } from './lineOriginals';

const key = (projectId: string) => ['lineOriginals', projectId];

export function useLineOriginalStatus(projectId: string) {
  const api = useApi().lineOriginals;
  const offered = useRelease().line;
  return useQuery({
    queryKey: [...key(projectId), 'status'],
    queryFn: () => api!.status(projectId),
    enabled: Boolean(api) && offered,
    refetchInterval: 60_000,
  });
}

export function useSaveLineOriginals(projectId: string) {
  const api = useApi().lineOriginals;
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: (v: { next: LineOriginalSettings; expected: LineOriginalSettings }) =>
      api!.save(projectId, {
        ...v.next,
        expected: fullSettings(v.expected),
      }),
    onSuccess: (settings) => {
      storeWrite<LineOriginalStatus>(qc, [...key(projectId), 'status'], (status) =>
        status ? { ...status, settings } : status,
      );
      void qc.invalidateQueries({ queryKey: key(projectId) });
    },
  });
}

/** 사진이 저장되거나 기간이 지나 삭제될 수 있으므로 열 때마다 다시 확인한다. */
export function useLineOriginal(projectId: string, decisionId: string) {
  const api = useApi().lineOriginals;
  return useQuery({
    queryKey: [...key(projectId), 'original', decisionId],
    queryFn: () => api!.original(projectId, decisionId),
    enabled: Boolean(api),
    staleTime: 0,
  });
}

/** 사람이 확정한 라인 사진. 판정이 바뀌면 같이 다시 읽도록 `decisions` 열쇠 아래에 둔다. */
export function useDecidedLinePhotos(projectId: string | undefined, after?: string) {
  const api = useApi().lineOriginals;
  return useQuery({
    queryKey: ['decisions', projectId, 'line-photos', after ?? ''],
    queryFn: () => api!.decided(projectId as string, after),
    enabled: Boolean(api && projectId),
  });
}
