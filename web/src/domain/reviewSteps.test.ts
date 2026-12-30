import { describe, expect, it } from 'vitest';
import type { InspectionRow } from '../api/inspection';
import {
  afterUndo,
  awaitingList,
  decidedHere,
  endsOn,
  nextStep,
  noneDecided,
  previousStep,
  settledOrder,
  verdictToTakeBack,
  type DecidedHere,
  type Step,
  type Walk,
} from './reviewSteps';
import { isPending, nextPending, sortForReview } from './inspection';

const row = (id: number, change: Partial<InspectionRow> = {}) =>
  ({
    id,
    name: `${id}.png`,
    verdict: 'REVIEW',
    decision: null,
    needsReview: false,
    decisionRevision: 0,
    ...change,
  }) as InspectionRow;

/** 이전·다음을 n번 누른다 */
const press = (walk: Walk, move: (w: Walk) => Step | null, n: number) => {
  const seen: number[] = [];
  let at = walk;
  for (let i = 0; i < n; i++) {
    const to = move(at);
    if (!to) break;
    at = { ...at, ...to };
    seen.push(at.open);
  }
  return { seen, at };
};
const walk = (
  list: number[],
  open: number,
  decided: number[] = [],
  from: number | null = null,
) => ({
  list,
  open,
  decided,
  from,
});

/** 판정한 순서를 화면처럼 잇는다 */
class Window {
  here: DecidedHere = noneDecided;
  claimed: ReadonlySet<number> = new Set();
  saved: ReadonlyMap<number, unknown> = new Map();
  private step() {
    this.here = decidedHere(this.here, this.claimed, this.saved);
    return this.here.order;
  }
  give(id: number) {
    this.claimed = new Set(this.claimed).add(id);
    return this.step();
  }
  store(id: number) {
    this.saved = new Map(this.saved).set(id, {});
    return this.step();
  }
  /** 되돌렸거나, 서버가 거절했거나, 다른 창에서 바꿨다 */
  drop(id: number) {
    this.claimed = new Set([...this.claimed].filter((x) => x !== id));
    this.saved = new Map([...this.saved].filter(([x]) => x !== id));
    return this.step();
  }
}

describe('이 창에서 판정한 순서', () => {
  it('답이 온 순서가 아니라 누른 순서다', () => {
    const w = new Window();
    w.give(3);
    w.give(1);
    w.give(2);
    w.store(2);
    w.store(3);
    expect(w.store(1)).toEqual([3, 1, 2]);
  });

  it('되돌리거나 거절된 사진은 빠지고, 다시 판정하면 맨 뒤로 온다', () => {
    const w = new Window();
    w.give(1);
    w.give(2);
    expect(w.drop(1)).toEqual([2]);
    expect(w.here.ever.has(1)).toBe(true);
    expect(w.give(1)).toEqual([2, 1]);
  });

  it('답을 받으면 claimed에서 풀리는 화면에서도 순서가 남고, 다시 판정한 사진만 뒤로 간다', () => {
    const sent = decidedHere(noneDecided, new Set([1, 2]), new Map());
    const stored = decidedHere(
      sent,
      new Set(),
      new Map([
        [2, {}],
        [1, {}],
      ]),
    );
    expect(stored.order).toEqual([1, 2]);
    expect(
      decidedHere(
        stored,
        new Set([1]),
        new Map([
          [2, {}],
          [1, {}],
        ]),
      ).order,
    ).toEqual([2, 1]);
  });

  it('바뀐 것이 없으면 같은 값을 돌려준다', () => {
    const claimed = new Set([1]);
    const once = decidedHere(noneDecided, claimed, new Map());
    expect(decidedHere(once, claimed, new Map())).toBe(once);
  });
});

describe('이전·다음', () => {
  it('판정한 사진이 없으면 목록의 앞뒤 사진이다', () => {
    const list = [5, 6, 7];
    expect(previousStep(walk(list, 5))).toBeNull();
    expect(previousStep(walk(list, 7))?.open).toBe(6);
    expect(nextStep(walk(list, 5))?.open).toBe(6);
    expect(nextStep(walk(list, 7))).toBeNull();
    // 앞으로 갔다가 뒤로 가도 목록 순서다
    const back = press(walk(list, 5), nextStep, 2).at;
    expect(press(back, previousStep, 5).seen).toEqual([6, 5]);
  });

  it('목록의 순서가 어떻게 바뀌었든 마지막에 판정한 사진부터 거꾸로 열고, 떠나온 사진에서 끝난다', () => {
    for (const decided of [
      [1, 2, 3],
      [1, 3, 2],
      [2, 1, 3],
      [2, 3, 1],
      [3, 1, 2],
      [3, 2, 1],
    ])
      // 확정한 사진은 대기 사진 뒤로 갔다: 뒤에서의 순서는 판정한 순서와 상관없다
      for (const list of [
        [4, 5, 6, 1, 2, 3],
        [4, 5, 6, 3, 1, 2],
      ]) {
        const back = press(walk(list, 4, decided), previousStep, 9);
        expect(back.seen).toEqual([...decided].reverse());
        expect(previousStep(back.at)).toBeNull();
        const on = press(back.at, nextStep, 3);
        expect(on.seen).toEqual([...decided.slice(1), 4]);
        expect(on.at.from).toBeNull();
        expect(nextStep(on.at)).toEqual({ open: 5, from: null });
      }
  });

  it('건너뛴 사진은 판정한 사진을 다 되짚은 다음에 나온다', () => {
    const back = press(walk([9, 4, 5, 1, 2], 4, [1, 2]), previousStep, 9);
    expect(back.seen).toEqual([2, 1, 9]);
    expect(press(back.at, nextStep, 3).seen).toEqual([1, 2, 4]);
  });

  it('마지막 재검까지 판정해 그 사진에 머물면 이전은 바로 앞에 판정한 사진이다', () => {
    const back = press(walk([1, 2, 3], 3, [1, 2, 3]), previousStep, 9);
    expect(back.seen).toEqual([2, 1]);
    expect(press(back.at, nextStep, 2).seen).toEqual([2, 3]);
  });

  it('목록에서 빠진 사진도 판정한 순서대로 연다', () => {
    const back = press(walk([4, 5], 4, [1, 2]), previousStep, 9);
    expect(back.seen).toEqual([2, 1]);
    expect(press(back.at, nextStep, 2).seen).toEqual([2, 4]);
  });

  it('떠나온 사진이 목록에서 빠졌으면 아직 판정하지 않은 첫 사진에서 끝난다', () => {
    expect(nextStep(walk([5, 6, 2], 2, [1, 2], 4))).toEqual({ open: 5, from: null });
    expect(nextStep(walk([2], 2, [1, 2], 4))).toBeNull();
  });

  it('떠나온 사진이 이 창에서 판정한 사진이면 목록에서 빠졌어도 그 사진에서 끝난다', () => {
    const w = walk([4, 5], 3, [1, 2, 3]);
    const back = press(w, previousStep, 2);
    expect(back.seen).toEqual([2, 1]);
    const on = press(back.at, nextStep, 2);
    expect(on.seen).toEqual([2, 3]);
    expect(on.at.from).toBeNull();
  });

  it('한 장뿐이면 어느 쪽도 열지 않는다', () => {
    expect(previousStep(walk([1], 1))).toBeNull();
    expect(nextStep(walk([1], 1))).toBeNull();
    expect(previousStep(walk([1], 1, [1]))).toBeNull();
    expect(nextStep(walk([1], 1, [1]))).toBeNull();
  });
});

describe('되돌리기', () => {
  it('되돌린 사진에 서고, 이전은 남은 판정 중 마지막이다', () => {
    const at = afterUndo(2);
    expect(at).toEqual({ open: 2, from: null });
    // 2는 재검으로 돌아가 목록 앞에 다시 놓였다
    expect(previousStep({ ...at, list: [2, 3, 4, 1], decided: [1] })?.open).toBe(1);
    expect(nextStep({ ...at, list: [2, 3, 4, 1], decided: [1] })?.open).toBe(3);
  });

  it('되짚던 사진이 길에서 빠지면 그 사진에서 새로 시작한다', () => {
    const w = walk([4, 2, 5, 1], 2, [1], 4);
    expect(nextStep(w)).toEqual({ open: 5, from: null });
    expect(previousStep(w)).toEqual({ open: 1, from: 2 });
  });

  it('판정한 사진을 열어 보고 있으면 그 사진만 되돌린다', () => {
    const last = { rowId: 2 };
    const own = { rowId: 1 };
    expect(verdictToTakeBack(4, [1, 2], null, last)).toBe(last);
    // 다시 읽은 행으로 만든 것이 저장할 때의 답보다 앞선다
    const read = { rowId: 2 };
    expect(verdictToTakeBack(2, [1, 2], read, last)).toBe(read);
    expect(verdictToTakeBack(2, [1, 2], null, last)).toBe(last);
    expect(verdictToTakeBack(1, [1, 2], own, last)).toBe(own);
    // 아직 저장 중인 사진에서는 다른 사진의 판정을 대신 되돌리지 않는다
    expect(verdictToTakeBack(1, [1, 2], null, last)).toBeNull();
  });
});

describe('목록 위치', () => {
  it('누를 때와 답이 올 때 두 번 바뀌지 않는다', () => {
    const rank = (r: InspectionRow) => 1 - r.id / 100;
    let rows = sortForReview(
      [
        ...Array.from({ length: 6 }, (_, i) => row(i + 1)),
        row(7, { verdict: 'NG' }),
        row(8, { verdict: 'OK' }),
      ],
      rank,
    );
    const seen: number[] = [];
    let open = 1;
    for (let i = 0; i < 6; i++) {
      const decided = open;
      const pressed = settledOrder(rows, (r) => r.id === decided, rank);
      const to = nextPending(
        pressed,
        pressed.findIndex((r) => r.id === decided),
        new Set([decided]),
      );
      open = to < 0 ? decided : (pressed[to]?.id ?? 0);
      const place = (list: readonly InspectionRow[]) => list.findIndex((r) => r.id === open) + 1;
      const during = place(pressed);
      rows = sortForReview(
        rows.map((r) => (r.id === decided ? { ...r, decision: 'NG' } : r)),
        rank,
      );
      expect(place(rows)).toBe(during);
      expect(rows.map((r) => r.id)).toEqual(pressed.map((r) => r.id));
      seen.push(during);
    }
    expect(seen).toEqual([1, 1, 1, 1, 1, 7]);
  });

  it('행의 내용은 바꾸지 않고, 먼저 연 사진은 맨 앞에 둔다', () => {
    const rows = [row(9), row(1), row(2)];
    const order = settledOrder(rows, (r) => r.id === 9 || r.id === 1, undefined, 1);
    expect(order.map((r) => r.id)).toEqual([9, 2, 1]);
    expect(order.every(isPending)).toBe(true);
    expect(settledOrder(rows, () => false)).toBe(rows);
  });

  it('서버의 답이 목록에 옮겨지기 전에도 사진은 앞자리로 돌아가지 않는다', () => {
    const none = new Map<number, InspectionRow>();
    const pressed = new Set([1]);
    const answered = new Map([[1, row(1, { decision: 'OK', decisionRevision: 1 })]]);
    expect(awaitingList(row(1), new Set(), none)).toBe(false);
    expect(awaitingList(row(1), pressed, none)).toBe(true);
    expect(awaitingList(row(1), pressed, answered)).toBe(true);
    const order = settledOrder([row(1), row(2)], (r) => awaitingList(r, pressed, answered));
    expect(order.map((r) => r.id)).toEqual([2, 1]);
    // 목록이 답을 받았다
    expect(awaitingList(answered.get(1)!, pressed, answered)).toBe(false);
    // 다른 창에서 되돌려 목록의 행이 더 새롭다
    expect(awaitingList(row(1, { decisionRevision: 2 }), pressed, answered)).toBe(false);
    // 의견이 갈려 아직 재검이다
    const open = new Map([[1, row(1, { needsReview: true, decisionRevision: 1 })]]);
    expect(awaitingList(row(1), pressed, open)).toBe(false);
  });
});

describe('마친 안내의 자리', () => {
  it('앞서 확정한 사진을 되짚어 열면 그 사진의 단추가 남고, 방금 확정한 사진이면 안내가 그 자리에 온다 (R700)', () => {
    const decided = [1, 2, 3, 4, 5, 6];
    expect(endsOn({ open: 6, from: null }, decided)).toBe(true);
    for (const open of [5, 3, 1]) expect(endsOn({ open, from: 6 }, decided)).toBe(false);
    // 건너뛴 4번으로 되돌아가 확정하면서 마친 때
    expect(endsOn({ open: 4, from: 6 }, [1, 2, 3, 5, 6, 4])).toBe(true);
  });
});
