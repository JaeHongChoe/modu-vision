import { useCallback } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { photoToCheck, usePhotoAsk } from './photoAsk';

/** 한 장씩 확인의 사진 보기 정보. 파일이 바뀌면 그 파일의 주소를 서버가 거절하고, 그때 다시 읽는다. */
const viewKey = (projectId: string, runId: string, rowId: number | null) =>
  ['inspectionPhotoView', projectId, runId, rowId] as const;

export function useInspectionPhotoView(projectId: string, runId: string, rowId: number | null) {
  const api = useApi();
  return useQuery({
    queryKey: viewKey(projectId, runId, rowId),
    queryFn: () => api.inspectionPhotoView(projectId, runId, rowId as number),
    enabled: rowId !== null,
    staleTime: Infinity,
    retry: false,
  });
}

/** 사진 보기의 바탕·조각 주소. 바탕은 서버가 보낸 기록이 남도록 이 페이지의 주소로 요청한다. */
export function useInspectionViewUrl(projectId: string, runId: string) {
  const api = useApi();
  const ask = usePhotoAsk();
  return useCallback(
    (
      rowId: number,
      part: 'base' | { level: number; col: number; row: number },
      overlay: boolean,
      content?: string | null,
    ) => {
      const url = api.inspectionViewUrl(projectId, runId, rowId, part, overlay, content);
      return part === 'base' ? photoToCheck(url, ask) : url;
    },
    [api, projectId, runId, ask],
  );
}

/** 다음 사진의 보기 정보를 미리 묻는다 (넘길 때 기다리지 않게) */
export function usePrefetchInspectionPhotoView(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useCallback(
    (rowId: number) =>
      qc
        .fetchQuery({
          queryKey: viewKey(projectId, runId, rowId),
          queryFn: () => api.inspectionPhotoView(projectId, runId, rowId),
          staleTime: Infinity,
          retry: false,
        })
        .catch(() => null),
    [api, qc, projectId, runId],
  );
}
