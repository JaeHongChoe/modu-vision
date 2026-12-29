import type { Http } from './http/client';
import type { DecisionSearchPage, OperationTrends } from './generated';

export type { DecisionSearchPage, OperationTrends };

/** 결정 기록 검색. 부품 번호는 앞부분, 사진 이름은 어디든 맞으면 찾는다. 새것부터. */
export interface DecisionSearchQuery {
  timeZone?: string;
  q?: string;
  field?: 'any' | 'part' | 'name' | 'decision';
  /** 모델이 본 불량 종류. 빈 문자열은 종류가 없는 불합격 */
  defectType?: string;
  verdict?: '합격' | '불합격' | '재검' | '건너뜀';
  /** 자동 합격 보류 중 모델이 합격으로 판단해 사람에게 보낸 사진만 */
  held?: boolean;
  /** 한 번의 변경으로 합격이 바뀐 기록만 (운영 현황 passesChanged의 change) */
  change?: string;
  modelId?: string;
  start?: string;
  end?: string;
  after?: string;
  limit?: number;
}

export function recordHeaders(timeZone?: string): RequestInit {
  return timeZone ? { headers: { 'X-Modu-Timezone': timeZone } } : {};
}

export function searchParams(query: DecisionSearchQuery): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (k === 'timeZone') continue;
    if (v === undefined || v === '' || v === false) {
      if (k === 'defectType' && v === '') p.set(k, '');
      continue;
    }
    p.set(k, String(v));
  }
  return p.toString();
}

/** 운영 추이(일별 수율·재검률, 불량 종류, 보류 기간 대조)와 결정 기록 검색 */
export function trendsService(http: Http) {
  const project = (id: string) => '/projects/' + encodeURIComponent(id);
  return {
    trends: (id: string, days: number) =>
      http.get<OperationTrends>(project(id) + '/operation-trends?days=' + days),
    search: (id: string, query: DecisionSearchQuery) =>
      http.json<DecisionSearchPage>(
        project(id) + '/decision-search?' + searchParams(query),
        recordHeaders(query.timeZone),
      ),
  };
}

export type TrendsApi = ReturnType<typeof trendsService>;
