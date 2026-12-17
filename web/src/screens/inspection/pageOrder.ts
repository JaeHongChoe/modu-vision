/**
 * 쪽으로 나눈 목록의 순서를 지킨다. 목록은 읽은 행 전체를 다시 정렬하므로(재검 대기 먼저), 다음 쪽을 읽으면
 * 뒤에서 온 행이 앞쪽으로 끼어들어 이미 본 쪽이 밀린다(같은 행이 두 쪽에 나오고 어떤 행은 어느 쪽에도 나오지 않는다).
 * 이미 놓인 행은 그 자리에 두고, 새로 읽은 행은 정렬한 순서대로 뒤에 붙인다.
 */
export function keepOrder<T extends { id: number }>(
  previous: readonly number[],
  rows: readonly T[],
): T[] {
  const byId = new Map(rows.map((r) => [r.id, r]));
  const kept = previous.filter((id) => byId.has(id));
  const placed = new Set(kept);
  return [...kept.map((id) => byId.get(id) as T), ...rows.filter((r) => !placed.has(r.id))];
}
