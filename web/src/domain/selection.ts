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

/** 선택한 사진이 빠지면 원래 칸을 한 쪽만 더 읽는다. 다른 칸으로 옮겨졌거나 다시 읽어도 없으면 뺀다. */
export function reconcileSelection(
  selected: ReadonlySet<string>,
  previous: ReadonlyMap<string, string>,
  binOf: ReadonlyMap<string, string>,
  bins: readonly { key: string; ids: readonly string[]; total: number }[],
  phase: 'loading' | { checked: string | null } = { checked: null },
) {
  const partial = new Set(bins.filter((b) => b.ids.length < b.total).map((b) => b.key));
  const places = new Map<string, string>();
  let read: string | null = null;
  for (const id of selected) {
    const before = previous.get(id);
    const now = binOf.get(id);
    if (now !== undefined) {
      if (before === undefined || before === now) places.set(id, now);
    } else if (before !== undefined) {
      if (phase === 'loading') places.set(id, before);
      else if (partial.has(before) && before !== phase.checked) {
        places.set(id, before);
        read ??= before;
      }
    }
  }
  // 조건으로 칸 전체를 고르면 사진을 받기 전에 번호가 먼저 올 수 있다.
  const kept = pruneSelection(
    selected,
    (id) => places.has(id) || (phase === 'loading' && !previous.has(id)),
  );
  return { selected: kept, places, read };
}

/** 칸에 처음 보이는 사진 수와 "더 보기"마다 늘어나는 수 */
export const BIN_FIRST_PAGE = 60;
export const BIN_PAGE = 120;

export function nextVisible(visible: number, total: number): number {
  return Math.min(total, Math.max(visible, BIN_FIRST_PAGE) + BIN_PAGE);
}
