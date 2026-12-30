import { describe, expect, it } from 'vitest';
import { emptyHistory, record, redo, undo } from './editHistory';
import { reviewedAfter, reviewedToSend } from './reviewedState';

describe('사진의 확인 상태', () => {
  it('확인 전 사진은 어떤 편집으로도 확인됨이 되지 않는다', () => {
    for (const marks of [0, 1, 2, 50])
      expect(reviewedAfter(false, { kind: 'edit', marks })).toBe(false);
  });

  it('확인만 확인 전 사진을 확인됨으로 바꾼다', () => {
    expect(reviewedAfter(false, { kind: 'confirm' })).toBe(true);
    expect(reviewedAfter(true, { kind: 'confirm' })).toBe(true);
  });

  it('확인한 사진은 고쳐도 확인됨이다', () => {
    expect(reviewedAfter(true, { kind: 'edit', marks: 1 })).toBe(true);
    expect(reviewedAfter(true, { kind: 'edit', marks: 3 })).toBe(true);
  });

  it('확인한 사진의 마지막 박스나 영역을 지우면 확인 전이다', () => {
    expect(reviewedAfter(true, { kind: 'edit', marks: 0 })).toBe(false);
  });

  it('되돌리기와 다시 실행은 그 단계의 확인 상태를 되살린다', () => {
    for (const now of [true, false])
      for (const reviewed of [true, false])
        expect(reviewedAfter(now, { kind: 'restore', reviewed })).toBe(reviewed);
  });

  it('사전 박스 묶음이 있는 사진은 박스 저장으로 확인되지 않는다', () => {
    expect(reviewedToSend(true, true)).toBe(false);
    expect(reviewedToSend(true, false)).toBe(true);
    expect(reviewedToSend(false, false)).toBe(false);
    expect(reviewedToSend(false, true)).toBe(false);
  });
});

describe('되돌리기 이력과 함께 쓴 확인 상태', () => {
  type State = { marks: number; reviewed: boolean };
  const edit = (s: State, marks: number): State => ({
    marks,
    reviewed: reviewedAfter(s.reviewed, { kind: 'edit', marks }),
  });
  const restored = (now: State, to: State): State => ({
    marks: to.marks,
    reviewed: reviewedAfter(now.reviewed, { kind: 'restore', reviewed: to.reviewed }),
  });

  it('불량 없음으로 확인한 사진에 그린 박스를 되돌리면 불량 없음으로 확인한 상태다', () => {
    const none: State = { marks: 0, reviewed: true };
    const drawn = edit(none, 1);
    expect(drawn).toEqual({ marks: 1, reviewed: true });
    const back = undo(record(emptyHistory<State>(), none), drawn)!;
    expect(restored(drawn, back.value)).toEqual(none);
    const again = redo(back.history, none)!;
    expect(restored(none, again.value)).toEqual(drawn);
  });

  it('확인 전 사진의 삭제를 되돌려도 확인 전이다', () => {
    const three: State = { marks: 3, reviewed: false };
    const two = edit(three, 2);
    const back = undo(record(emptyHistory<State>(), three), two)!;
    expect(restored(two, back.value)).toEqual(three);
  });

  it('확인한 사진의 마지막 박스를 지웠다가 되돌리면 박스와 확인이 함께 돌아온다', () => {
    const one: State = { marks: 1, reviewed: true };
    const none = edit(one, 0);
    expect(none.reviewed).toBe(false);
    const back = undo(record(emptyHistory<State>(), one), none)!;
    expect(restored(none, back.value)).toEqual(one);
  });

  it('확인 전에 그린 단계로 돌아가면 확인도 풀린다', () => {
    const empty: State = { marks: 0, reviewed: false };
    const drawn = edit(empty, 1);
    const confirmed: State = {
      marks: 1,
      reviewed: reviewedAfter(drawn.reviewed, { kind: 'confirm' }),
    };
    const back = undo(record(emptyHistory<State>(), empty), confirmed)!;
    expect(restored(confirmed, back.value)).toEqual(empty);
  });
});
