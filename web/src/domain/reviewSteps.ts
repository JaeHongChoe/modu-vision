import type { InspectionRow } from '../api/inspection';
import { isPending, sortForReview } from './inspection';

/**
 * 한 장씩 확인에서 어느 사진을 여는가. 목록은 확정할 때마다 순서가 바뀌므로(확정한 재검은 대기 사진 뒤로 간다)
 * 목록의 자리만으로는 사람이 방금 판정한 사진으로 돌아갈 수 없다. 이 파일은 사진 번호로만 답한다.
 */

/** 열 사진과, 되짚어 보기를 시작한 사진 (되짚는 중이 아니면 null) */
export interface Step {
  open: number;
  from: number | null;
}

/** 이 창에서 판정한 사진. order는 누른 순서이고(마지막이 방금), ever는 되돌린 사진까지 담는다. */
export interface DecidedHere {
  order: readonly number[];
  claimed: ReadonlySet<number>;
  ever: ReadonlySet<number>;
}

export const noneDecided: DecidedHere = { order: [], claimed: new Set(), ever: new Set() };

/**
 * 누른 순서를 잇는다. claimed는 확정을 누른 사진, saved는 서버가 기록을 돌려준 사진이다. 서버가 거절했거나 되돌렸거나
 * 다른 창에서 바꾼 사진은 둘 다에서 빠지므로 순서에서도 빠진다. 다시 판정하면 맨 뒤로 온다. 바뀐 것이 없으면 그대로 돌려준다.
 */
export function decidedHere(
  before: DecidedHere,
  claimed: ReadonlySet<number>,
  saved: ReadonlyMap<number, unknown>,
): DecidedHere {
  const fresh = [...claimed].filter((id) => !before.claimed.has(id));
  const order = [
    ...before.order.filter((id) => (claimed.has(id) || saved.has(id)) && !fresh.includes(id)),
    ...fresh,
  ];
  if (before.claimed === claimed && order.length === before.order.length) return before;
  return { order, claimed, ever: new Set([...before.ever, ...fresh]) };
}

export interface Walk extends Step {
  /** 목록의 사진 번호 (화면에 놓인 순서) */
  list: readonly number[];
  /** 이 창에서 판정한 사진 (누른 순서) */
  decided: readonly number[];
}

/** 지금 사진에서 뒤로 이어지는 길: 목록에서 앞에 있는 사진, 이 창에서 판정한 사진(누른 순서), 떠나온 사진 */
function trail({ list, decided, open, from }: Walk): number[] {
  const end = from ?? open;
  const own = new Set(decided);
  return [
    ...list.slice(0, Math.max(0, list.indexOf(end))).filter((id) => !own.has(id)),
    ...decided.filter((id) => id !== end),
    end,
  ];
}

/** 되짚는 중에 연 사진이 길에서 빠졌으면(되돌렸거나 다른 창에서 바꿨다) 그 사진에서 새로 시작한다. */
const placed = (walk: Walk): Walk =>
  walk.from !== null && !trail(walk).includes(walk.open) ? { ...walk, from: null } : walk;

/**
 * '이전': 이 창에서 마지막으로 판정한 사진, 이어서 그보다 먼저 판정한 사진. 처음 판정한 사진까지 보았으면
 * 떠나온 사진보다 목록에서 앞에 있는 사진으로 간다. 이 창에서 판정한 사진이 없으면 목록의 앞 사진이다.
 */
export function previousStep(walk: Walk): Step | null {
  const w = placed(walk);
  const path = trail(w);
  const to = path[path.indexOf(w.open) - 1];
  return to === undefined ? null : { open: to, from: w.from ?? w.open };
}

/** '다음': 되짚는 중이면 같은 길을 앞으로 걸어 떠나온 사진에서 끝난다. 그 밖에는 목록의 다음 사진이다. */
export function nextStep(walk: Walk): Step | null {
  const w = placed(walk);
  if (w.from === null || w.from === w.open) {
    const to = w.list[w.list.indexOf(w.open) + 1];
    return to === undefined ? null : { open: to, from: null };
  }
  const path = trail(w);
  const to = path[path.indexOf(w.open) + 1];
  if (to !== undefined && to !== w.from) return { open: to, from: w.from };
  // 떠나온 사진이 그사이 목록에서 빠졌으면 아직 판정하지 않은 첫 사진을 연다. 이 창에서 판정한 사진은 목록에 없어도 연다.
  const reachable = w.list.includes(w.from) || w.decided.includes(w.from);
  const back = reachable ? w.from : w.list.find((id) => !w.decided.includes(id));
  return back === undefined ? null : { open: back, from: null };
}

/**
 * 마친 안내를 열린 사진의 단추 자리에 둘 수 있는가. 되짚어 보는 사진에는 그 사진의 단추를 두고(누를 수 없으면 꺼져 있고 옆에
 * 이유가 있다), 되짚어 가서 방금 확정한 사진이면 그 확정으로 마친 것이므로 둔다. 앞서 확정한 사진을 다시 연 것과는 다르다.
 */
export const endsOn = ({ open, from }: Step, decided: readonly number[]): boolean =>
  from === null || decided[decided.length - 1] === open;

/** 되돌린 뒤에는 되돌린 사진에 선다. 다음에 누르는 키는 그 사진에 대한 것이다. */
export const afterUndo = (taken: number): Step => ({ open: taken, from: null });

/**
 * Z와 '방금 확정' 줄이 말하는 판정. 이 창에서 판정한 사진을 열어 보고 있으면 그 사진의 것이고(아직 저장 중이거나
 * 되돌릴 판정이 없으면 없다), 그 밖에는 마지막으로 한 판정이다. 화면에 없는 사진을 대신 되돌리지 않는다.
 */
export function verdictToTakeBack<T extends { rowId: number }>(
  open: number,
  decided: readonly number[],
  own: T | null,
  last: T | null,
): T | null {
  if (!decided.includes(open)) return last;
  return own ?? (last?.rowId === open ? last : null);
}

/**
 * 확정을 눌렀는데 목록의 행은 아직 재검 대기인 사진. 서버의 답이 목록에 옮겨지기 전의 짧은 사이도 든다: 그때 사진이
 * 앞자리로 돌아갔다 다시 뒤로 가지 않는다. 답이 '아직 재검'이거나 목록의 행이 답보다 새로우면 목록을 따른다.
 */
export function awaitingList(
  row: InspectionRow,
  claimed: ReadonlySet<number>,
  saved: ReadonlyMap<number, InspectionRow>,
): boolean {
  if (!isPending(row) || !claimed.has(row.id)) return false;
  const answer = saved.get(row.id);
  return !answer || (!isPending(answer) && answer.decisionRevision >= row.decisionRevision);
}

/**
 * 확정을 눌러 기록하는 중인 재검 사진을 서버가 답한 뒤의 자리에 미리 놓는다. 목록 위치와 이전·다음이 누를 때 한 번,
 * 답이 올 때 또 한 번 바뀌지 않게 한다. 행의 내용은 바꾸지 않는다. first는 목록 순서에 넣지 않는 앞쪽 사진 수다.
 */
export function settledOrder(
  rows: readonly InspectionRow[],
  sending: (row: InspectionRow) => boolean,
  rank?: (row: InspectionRow) => number | null,
  first = 0,
): readonly InspectionRow[] {
  if (!rows.some(sending)) return rows;
  const kept = new Map(rows.map((r) => [r.id, r]));
  const settled = rows
    .slice(first)
    .map((r) => (sending(r) ? { ...r, needsReview: false, decision: 'REVIEW' } : r));
  return [
    ...rows.slice(0, first),
    ...sortForReview(settled, rank).map((r) => kept.get(r.id) as InspectionRow),
  ];
}
