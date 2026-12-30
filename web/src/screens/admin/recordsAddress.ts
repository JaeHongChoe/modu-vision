import type { DecisionSearchQuery } from '../../api/trends';

/** 결정 기록의 조회 조건은 주소에 남는다: 운영 추이에서 넘어올 때, 새로 고침할 때, 링크를 보낼 때 같은 조건이 열린다. */
export const VERDICTS = ['합격', '불합격', '재검'] as const;
export type VerdictChoice = '' | NonNullable<DecisionSearchQuery['verdict']>;

export function searchFrom(params: URLSearchParams): DecisionSearchQuery | null {
  const q: DecisionSearchQuery = {};
  const text = params.get('q');
  if (text) {
    q.q = text;
    const field = params.get('field');
    if (field === 'part' || field === 'name' || field === 'decision') q.field = field;
  }
  if (params.has('type')) q.defectType = params.get('type') ?? '';
  const verdict = params.get('verdict');
  if (verdict === '합격' || verdict === '불합격' || verdict === '재검' || verdict === '건너뜀')
    q.verdict = verdict;
  if (params.get('held') === '1') q.held = true;
  const change = params.get('change');
  if (change) q.change = change;
  return Object.keys(q).length ? q : null;
}

export interface RecordConditions {
  from: string;
  to: string;
  newestFirst: boolean;
  search: DecisionSearchQuery | null;
}

/** 조회한 조건을 담은 새 주소. 조건이 아닌 값(관리 화면의 프로젝트 등)은 그대로 둔다. */
export function withConditions(
  params: URLSearchParams,
  { from, to, newestFirst, search }: RecordConditions,
): URLSearchParams {
  const next = new URLSearchParams(params);
  const put = (key: string, value: string | undefined) => {
    if (value === undefined) next.delete(key);
    else next.set(key, value);
  };
  put('from', from.trim() || undefined);
  put('to', to.trim() || undefined);
  put('q', search?.q || undefined);
  put('field', search?.q && search.field && search.field !== 'any' ? search.field : undefined);
  put('type', search?.defectType);
  put('verdict', search?.verdict);
  put('held', search?.held ? '1' : undefined);
  put('change', search?.change || undefined);
  // 최신순이 기본이므로 오래된 순일 때만 적는다. 이미 적힌 newest=1은 그대로 둔다.
  if (!newestFirst) next.set('newest', '0');
  else if (next.get('newest') === '0') next.delete('newest');
  return next;
}

export function withProject(params: URLSearchParams, projectId: string) {
  const next = new URLSearchParams(params);
  next.set('project', projectId);
  return next;
}
