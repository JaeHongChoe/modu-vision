import { useCallback, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useQuery } from './cacheWrite';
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

/** 맡아 열기 전에 다음 사진의 기록과 그림을 받아 둔다. 주소와 기록의 이름은 화면이 쓰는 것과 같다. */
export function usePrefetchReviewPhoto(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  const ask = usePhotoAsk();
  const ready = useRef<HTMLImageElement | null>(null);
  return useCallback(
    async (runId: string, rowId: number) => {
      void qc.prefetchQuery({
        queryKey: ['inspectionRows', projectId, runId, 'claimed', rowId],
        queryFn: () => api.listInspectionRows(projectId, runId, { after: rowId - 1, limit: 1 }),
      });
      const view = await qc
        .fetchQuery({
          queryKey: viewKey(projectId, runId, rowId),
          queryFn: () => api.inspectionPhotoView(projectId, runId, rowId),
          staleTime: Infinity,
          retry: false,
        })
        .catch(() => null);
      if (!view) return;
      const image = new Image();
      image.src = photoToCheck(
        api.inspectionViewUrl(projectId, runId, rowId, 'base', false, view.photoContent),
        ask,
      );
      ready.current = image;
    },
    [api, qc, projectId, ask],
  );
}
