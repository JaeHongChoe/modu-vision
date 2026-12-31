import { useQuery, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation } from './cacheWrite';
import { useApi } from './context';
import type { ModelInputSizes, SmallestDefect } from './generated';
import type { Http } from './http/client';

/** 가장 작은 불량의 크기 (원본 픽셀). 서버 계약: backend/api/v2/smallest_defect.py */
export type { SmallestDefect } from './generated';

export interface SmallestDefectApi {
  inputs?: (projectId: string) => Promise<ModelInputSizes>;
  read: (projectId: string) => Promise<SmallestDefect>;
  /** 담당자가 정한 크기. null이면 정한 크기를 지운다. */
  state: (
    projectId: string,
    pixels: number | null,
    expectedPixels?: number | null,
  ) => Promise<SmallestDefect>;
}

export function smallestDefectHttp(http: Http): SmallestDefectApi {
  const path = (id: string) => `/projects/${encodeURIComponent(id)}/smallest-defect`;
  return {
    inputs: (id) => http.get(path(id) + '/model-inputs'),
    read: (id) => http.get(path(id)),
    state: (id, pixels, expectedPixels) =>
      http.json(path(id), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pixels, expectedPixels }),
      }),
  };
}

/** 가짜 어댑터: 이름표에서 잰 크기는 없고, 정한 크기만 둔다. */
export function fakeSmallestDefect(canEdit: boolean): SmallestDefectApi {
  const stated = new Map<string, number>();
  const read = async (id: string): Promise<SmallestDefect> => {
    const pixels = stated.get(id) ?? null;
    return { pixels, labelled: null, stated: pixels, complete: true, canEdit };
  };
  return {
    read,
    state: (id, pixels) => {
      if (pixels === null) stated.delete(id);
      else stated.set(id, pixels);
      return read(id);
    },
  };
}

const keyOf = (projectId: string) => ['smallest-defect', projectId];

/** 영역 이름표가 많으면 서버가 나누어 잰다. 다 잴 때까지 다시 묻는다. */
const AGAIN_MS = 1_000;

export function useSmallestDefect(projectId: string) {
  const api = useApi().smallestDefect;
  return useQuery({
    queryKey: keyOf(projectId),
    queryFn: () => api!.read(projectId),
    enabled: api !== undefined,
    staleTime: 60_000,
    retry: 1,
    refetchInterval: (query) => (query.state.data?.complete === false ? AGAIN_MS : false),
  });
}

export function useStateSmallestDefect(projectId: string, expectedPixels?: number | null) {
  const api = useApi().smallestDefect;
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (pixels: number | null) => api!.state(projectId, pixels, expectedPixels),
    onError: () => cache.invalidateQueries({ queryKey: keyOf(projectId) }),
    onSuccess: (now) => {
      storeWrite(cache, keyOf(projectId), now);
      void cache.invalidateQueries({ queryKey: ['results', projectId, 'input-sizes'] });
    },
  });
}
