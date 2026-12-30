import type { Query } from '@tanstack/react-query';
import { isOpenRun, type InspectionRun } from './inspection';

/** 읽지 못한 횟수에 따라 다음에 스스로 다시 읽기까지 기다리는 시간. 세 번째부터는 30초를 유지한다. */
export const REFUSED_WAITS_MS = [5_000, 10_000, 30_000] as const;

type ReadState = Pick<
  Query<InspectionRun>['state'],
  'data' | 'error' | 'errorUpdateCount' | 'status'
>;

/** 마지막으로 읽은 때까지의 오류 수. 조회의 오류 수는 읽은 뒤에도 0으로 돌아가지 않으므로 따로 둔다. */
const before = new WeakMap<object, number>();

/**
 * 검사 하나를 다시 읽는 간격. 진행 중이면 1초, 끝난 검사는 10초다.
 * 읽지 못한 동안에는 간격을 늘린다. 응답하지 않는 서버에 열린 화면마다 1초씩 요청하지 않는다.
 * 다시 읽으면 처음 간격으로 돌아가고, ‘다시 시도’는 이 간격과 관계없이 곧바로 읽는다.
 */
export function inspectionInterval(query: { state: ReadState }): number {
  const { data, error, errorUpdateCount, status } = query.state;
  // 한 번도 읽지 못한 조회는 다시 요청하는 동안 오류가 비므로 상태로 구분한다.
  if (status === 'success') before.set(query, errorUpdateCount);
  const refused = errorUpdateCount - (before.get(query) ?? (data ? errorUpdateCount - 1 : 0));
  if (error && refused > 0)
    return REFUSED_WAITS_MS[Math.min(refused, REFUSED_WAITS_MS.length) - 1] ?? 30_000;
  return data && !isOpenRun(data) ? 10_000 : 1000;
}
