/** 사진 고르기: 한 장씩 켜고 끄기, Shift로 범위, 칸 전체. 순서는 칸에 보이는 순서다. */

export function toggleOne(selected: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(selected);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

/**
 * 기준(anchor)에서 누른 사진까지를 고른다. 기준이 이 칸에 없으면 누른 사진만 켜고 끈다.
 * 범위는 언제나 "고름"으로 더한다 (파일 탐색기처럼 범위로 지우지는 않는다).
 */
export function selectRange(
  selected: ReadonlySet<string>,
  order: readonly string[],
  anchor: string | null,
  id: string,
): Set<string> {
  const a = anchor === null ? -1 : order.indexOf(anchor);
  const b = order.indexOf(id);
  if (a < 0 || b < 0) return toggleOne(selected, id);
  const next = new Set(selected);
  for (let i = Math.min(a, b); i <= Math.max(a, b); i++) {
    const x = order[i];
    if (x !== undefined) next.add(x);
  }
  return next;
}

/** 칸의 사진이 모두 골라져 있으면 그 칸만 풀고, 아니면 칸 전체를 더한다. */
export function toggleAll(selected: ReadonlySet<string>, ids: readonly string[]): Set<string> {
  const next = new Set(selected);
  const all = ids.length > 0 && ids.every((id) => next.has(id));
  for (const id of ids) {
    if (all) next.delete(id);
    else next.add(id);
  }
  return next;
}

/** 데이터가 바뀐 뒤 사라진 사진은 고른 목록에서 뺀다. */
export function pruneSelection(
  selected: ReadonlySet<string>,
  exists: (id: string) => boolean,
): ReadonlySet<string> {
  for (const id of selected) if (!exists(id)) return new Set([...selected].filter(exists));
  return selected;
}

/** 칸에 처음 보이는 사진 수와 "더 보기"마다 늘어나는 수 */
export const BIN_FIRST_PAGE = 60;
export const BIN_PAGE = 120;

export function nextVisible(visible: number, total: number): number {
  return Math.min(total, Math.max(visible, BIN_FIRST_PAGE) + BIN_PAGE);
}
