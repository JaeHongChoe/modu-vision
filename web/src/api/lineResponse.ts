import { useQuery } from '@tanstack/react-query';
import { useApi } from './context';
import type { LineResponse, LineResponseCounts, LineResponseKey } from './generated';
import type { Http } from './http/client';
import { storageWarning } from './storageWarning';

export type { LineResponse, LineResponseCounts, LineResponseKey };

export interface LineResponseQuery {
  hours: number;
  /** 기한을 보내지 않은 요청에만 가정하는 기한(초). 없으면 서버 기본값 */
  assumedSeconds?: number;
}

/** 라인 요청의 응답 시간과 과부하. 판정한 요청과 판정하지 않은 답을 나누어 센다. */
export function lineResponseService(http: Http) {
  const path = (id: string, q: LineResponseQuery) =>
    `/projects/${encodeURIComponent(id)}/line-response?hours=${q.hours}` +
    (q.assumedSeconds === undefined ? '' : `&assumedSeconds=${q.assumedSeconds}`);
  return {
    read: (id: string, q: LineResponseQuery) => http.get<LineResponse>(path(id, q)),
    /** 요청마다 한 줄. 재생 도구가 이 파일의 접수 시각을 읽는다. */
    csv: (id: string, q: LineResponseQuery) => http.blob(path(id, q) + '&format=csv'),
  };
}
export type LineResponseApi = ReturnType<typeof lineResponseService>;

export function useLineResponse(projectId: string, query: LineResponseQuery) {
  const api = useApi().lineResponse;
  return useQuery({
    queryKey: ['lineResponse', projectId, query.hours, query.assumedSeconds ?? null],
    queryFn: () => (api as LineResponseApi).read(projectId, query),
    enabled: Boolean(api),
    // 긴 기간은 서버가 기록을 많이 읽는다. 라인을 판정하는 서버이므로 자주 다시 읽지 않는다.
    refetchInterval: (q) =>
      storageWarning(q.state.error) ? 10_000 : query.hours > 24 ? 600_000 : 60_000,
    refetchOnWindowFocus: query.hours <= 24,
  });
}
