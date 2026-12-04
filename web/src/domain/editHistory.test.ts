import { describe, expect, it } from 'vitest';
import { GROUP_MS, HISTORY_LIMIT, emptyHistory, record, redo, undo } from './editHistory';

describe('편집 이력', () => {
  it('되돌리고 다시 실행한다', () => {
    let h = emptyHistory<number>();
    h = record(h, 1);
    h = record(h, 2);
    const u = undo(h, 3)!;
    expect(u.value).toBe(2);
    const u2 = undo(u.history, 2)!;
    expect(u2.value).toBe(1);
    expect(undo(u2.history, 1)).toBeNull();
    const r = redo(u2.history, 1)!;
    expect(r.value).toBe(2);
    expect(redo(r.history, 2)!.value).toBe(3);
  });

  it('새로 바꾸면 다시 실행 목록을 비운다', () => {
    let h = record(emptyHistory<number>(), 1);
    h = undo(h, 2)!.history;
    expect(h.future).toEqual([2]);
    h = record(h, 1);
    expect(h.future).toEqual([]);
  });

  it(`최대 ${HISTORY_LIMIT}단계만 남긴다`, () => {
    let h = emptyHistory<number>();
    for (let i = 0; i < HISTORY_LIMIT + 10; i++) h = record(h, i);
    expect(h.past).toHaveLength(HISTORY_LIMIT);
    expect(h.past[0]).toBe(10);
  });

  it('같은 묶음의 연속 동작은 한 단계로 되돌린다', () => {
    let h = emptyHistory<string>();
    h = record(h, 'a', 'nudge:b1', 1000);
    h = record(h, 'b', 'nudge:b1', 1200);
    h = record(h, 'c', 'nudge:b1', 1400);
    expect(h.past).toEqual(['a']);
    // 오래 쉬면 새 단계
    h = record(h, 'd', 'nudge:b1', 1400 + GROUP_MS + 1);
    expect(h.past).toEqual(['a', 'd']);
    // 다른 묶음도 새 단계
    h = record(h, 'e', 'nudge:b2', 1400 + GROUP_MS + 2);
    expect(h.past).toEqual(['a', 'd', 'e']);
  });
});
