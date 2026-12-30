import { describe, expect, it } from 'vitest';
import {
  nextVisible,
  pruneSelection,
  reconcileSelection,
  selectRange,
  toggleAll,
  toggleOne,
} from './selection';

const order = ['a', 'b', 'c', 'd', 'e'];

describe('사진 고르기', () => {
  it('한 장씩 켜고 끈다', () => {
    expect([...toggleOne(new Set(['a']), 'b')]).toEqual(['a', 'b']);
    expect([...toggleOne(new Set(['a']), 'a')]).toEqual([]);
  });
  it('Shift: 기준에서 누른 사진까지 더한다 (거꾸로도)', () => {
    expect([...selectRange(new Set(['b']), order, 'b', 'd')].sort()).toEqual(['b', 'c', 'd']);
    expect([...selectRange(new Set(), order, 'e', 'c')].sort()).toEqual(['c', 'd', 'e']);
  });
  it('기준이 다른 칸이면 누른 사진만 바꾼다', () => {
    expect([...selectRange(new Set(), order, 'zz', 'c')]).toEqual(['c']);
    expect([...selectRange(new Set(), order, null, 'c')]).toEqual(['c']);
  });
  it('칸 전체: 다 골라져 있으면 그 칸만 풀고 다른 칸 선택은 둔다', () => {
    const all = toggleAll(new Set(['x']), order);
    expect(all.size).toBe(6);
    expect([...toggleAll(all, order)]).toEqual(['x']);
  });
  it('사라진 사진은 선택에서 뺀다 (바뀐 것이 없으면 같은 객체)', () => {
    const s = new Set(['a', 'b']);
    expect(pruneSelection(s, () => true)).toBe(s);
    expect([...pruneSelection(s, (id) => id === 'a')]).toEqual(['a']);
  });
  it('옮긴 뒤 칸을 다시 읽을 때 뒤쪽 사진의 선택은 남기고 사라진 사진만 뺀다', () => {
    const chosen = new Set(['moved', 'later', 'removed', 'pending']);
    const previous = new Map([
      ['moved', 'a'],
      ['later', 'a'],
      ['removed', 'a'],
    ]);
    const bins = (ids: string[]) => [
      { key: 'a', ids, total: 3 },
      { key: 'b', ids: ['moved'], total: 2 },
    ];
    const page = (ids: string[]) =>
      new Map<string, string>(ids.map((id) => [id, 'a'])).set('moved', 'b');
    const first = ['one'];
    const partial = reconcileSelection(chosen, previous, page(first), bins(first), 'loading');
    expect([...partial.selected]).toEqual(['later', 'removed', 'pending']);
    const all = ['one', 'two', 'later'];
    const full = reconcileSelection(partial.selected, partial.places, page(all), bins(all));
    expect([...full.selected]).toEqual(['later']);
  });

  it('다 읽지 않은 칸에서 없어진 사진은 한 쪽만 더 확인하고 남은 선택으로 옮긴다', () => {
    const chosen = new Set(['here', 'gone']);
    const before = new Map([
      ['here', 'a'],
      ['gone', 'a'],
    ]);
    const page = new Map([['here', 'a']]);
    const bins = [{ key: 'a', ids: ['here'], total: 5000 }];
    const first = reconcileSelection(chosen, before, page, bins);
    expect(first.read).toBe('a');
    expect(first.selected).toBe(chosen);
    const checked = reconcileSelection(chosen, first.places, page, bins, { checked: 'a' });
    expect([...checked.selected]).toEqual(['here']);
    expect(checked.read).toBeNull();
    expect(reconcileSelection(checked.selected, checked.places, page, bins).read).toBeNull();
  });

  it('더 보기는 처음 60장 다음 120장씩 늘리고 전체를 넘지 않는다', () => {
    expect(nextVisible(60, 406)).toBe(180);
    expect(nextVisible(180, 200)).toBe(200);
  });
});
