import { describe, expect, it } from 'vitest';
import type { Photo } from '../api/types';
import {
  afterGiving,
  differsFromImported,
  given,
  holdKeys,
  keyOf,
  moveQuestion,
  nextToLabel,
  pressDuringSave,
  refusedAtStay,
  stayReason,
  strayClick,
  takenBack,
  viewOrder,
} from './labelWalk';

const kind = (name: string) => ({ id: `id-${name}`, name });
const photo = (id: string, over: Partial<Photo> = {}) =>
  ({ id, file: `${id}.png`, revision: 1, ...over }) as Photo;

describe('숫자 키', () => {
  const opened = holdKeys([], ['긁힘', '양품', '이물'].map(kind));

  it('보기를 연 뒤 생긴 종류는 어디에 끼어도 끝의 번호를 받는다', () => {
    const later = holdKeys(opened, ['기포', '긁힘', '양품', '이물'].map(kind));
    expect(['긁힘', '양품', '이물', '기포'].map((n) => keyOf(later, `id-${n}`))).toEqual([
      '1',
      '2',
      '3',
      '4',
    ]);
  });

  it('종류가 없어져도 다른 키를 당기지 않는다', () => {
    const later = holdKeys(opened, ['긁힘', '이물'].map(kind));
    expect(keyOf(later, 'id-이물')).toBe('3');
  });

  it('바뀐 것이 없으면 같은 목록이고, 열째부터는 키가 없다', () => {
    expect(holdKeys(opened, opened)).toBe(opened);
    const many = holdKeys(
      [],
      Array.from({ length: 10 }, (_, i) => kind(String(i))),
    );
    expect(keyOf(many, 'id-8')).toBe('9');
    expect(keyOf(many, 'id-9')).toBeNull();
    expect(keyOf(many, 'id-none')).toBeNull();
  });
});

describe('이전과 다음', () => {
  it('이 보기에서 이름표를 붙인 사진은 칸에서 빠져도 제자리에 남는다', () => {
    expect(viewOrder(['a', 'b', 'c'], ['a', 'c'], new Set(['b']))).toEqual(['a', 'b', 'c']);
  });

  it('다른 사람이 옮긴 사진은 빠진다', () => {
    expect(viewOrder(['a', 'b', 'c'], ['a', 'c'], new Set())).toEqual(['a', 'c']);
  });

  it('더 받은 사진은 칸의 순서대로 들어간다', () => {
    expect(viewOrder(['a', 'b'], ['n', 'b', 'c', 'd'], new Set(['a']))).toEqual([
      'n',
      'a',
      'b',
      'c',
      'd',
    ]);
  });

  it('마지막 사진이 칸에서 빠지고 다음 쪽이 오면 그 사진 뒤로 잇는다', () => {
    expect(viewOrder(['a', 'b'], ['a', 'c'], new Set(['b']))).toEqual(['a', 'b', 'c']);
    expect(viewOrder(['b'], ['c'], new Set(['b']))).toEqual(['b', 'c']);
  });

  it('바뀐 것이 없으면 같은 목록이다', () => {
    const before = ['a', 'b'];
    expect(viewOrder(before, ['a', 'b'], new Set())).toBe(before);
  });

  it('이름표를 붙인 뒤에는 뒤에 있는, 아직 붙이지 않은 첫 사진을 연다', () => {
    const order = ['a', 'b', 'c', 'd'];
    expect(nextToLabel(order, 'a', new Set(['b']))).toBe('c');
    expect(nextToLabel(order, 'd', new Set())).toBeNull();
    expect(nextToLabel(order, 'none', new Set())).toBeNull();
  });
});

describe('되돌리기', () => {
  it('같은 사진에 두 번 붙였으면 앞의 것도 차례로 되돌릴 수 있다', () => {
    const first = given(photo('a', { revision: 4 }), 'none', 'x');
    const other = given(photo('b', { revision: 9 }), 'none', 'x');
    const second = given(photo('a', { revision: 5 }), 'x', 'y');
    expect([first.after, second.after]).toEqual([5, 6]);
    // 되돌리면 서버의 판은 다시 하나 오른다.
    expect(takenBack([first, other, second], second, 7)).toEqual([{ ...first, after: 7 }, other]);
  });
});

describe('저장하는 동안 누른 키', () => {
  const now = { photo: 'b', saving: 'a', waiting: false, blocked: false, question: false };

  it('저장하는 것이 없으면 바로 저장한다', () => {
    expect(pressDuringSave({ ...now, saving: null })).toBe('give');
    expect(pressDuringSave({ ...now, saving: null, question: true })).toBe('give');
  });

  it('다른 사진을 저장하는 동안에는 한 번만 받아 둔다', () => {
    expect(pressDuringSave(now)).toBe('keep');
    expect(pressDuringSave({ ...now, waiting: true })).toBe('refuse');
  });

  it('저장하고 있는 사진, 물어야 하는 사진, 다른 작업 중에는 쓰지 않는다', () => {
    expect(pressDuringSave({ ...now, photo: 'a' })).toBe('refuse');
    expect(pressDuringSave({ ...now, question: true })).toBe('refuse');
    expect(pressDuringSave({ ...now, blocked: true })).toBe('refuse');
    expect(pressDuringSave({ ...now, saving: null, blocked: true })).toBe('refuse');
    expect(pressDuringSave({ ...now, saving: null, waiting: true })).toBe('refuse');
  });
});

describe('옮기기 전의 물음', () => {
  const ids = Array.from({ length: 12 }, (_, i) => `p${i}`);
  const all = new Map(ids.map((id) => [id, photo(id)]));
  const photoOf = (id: string) => all.get(id);

  it('10장까지는 묻지 않고 11장부터 표시하지 않은 수와 함께 묻는다', () => {
    expect(moveQuestion(ids.slice(0, 10), photoOf, new Set(), '양품')).toBeNull();
    expect(moveQuestion(ids.slice(0, 11), photoOf, new Set(ids.slice(0, 8)), '양품')).toEqual({
      count: 11,
      unseen: 3,
      differing: 0,
      imported: null,
    });
  });

  it('가져온 이름표와 다르면 한 장도 묻고, 같으면 묻지 않는다', () => {
    const scratched = photo('s', { importedLabel: '긁힘' });
    const of = () => scratched;
    expect(moveQuestion(['s'], of, new Set(['s']), '긁힘')).toBeNull();
    expect(moveQuestion(['s'], of, new Set(['s']), '양품')).toEqual({
      count: 1,
      unseen: 0,
      differing: 1,
      imported: '긁힘',
    });
    expect(differsFromImported(scratched, undefined)).toBe(true);
    expect(differsFromImported(photo('n'), '양품')).toBe(false);
  });

  it('여러 장에서는 가져온 이름표가 다른 사진을 센다', () => {
    const mixed = (id: string) => photo(id, id === 'p1' ? { importedLabel: '긁힘' } : {});
    expect(moveQuestion(['p0', 'p1'], mixed, new Set(['p0', 'p1']), '양품')).toMatchObject({
      count: 2,
      differing: 1,
      imported: null,
    });
  });
});

describe('이어서 열 사진이 없어 머문 사진', () => {
  const view = { bin: 'none', id: 'c' };

  it('다음 사진이 있으면 그 사진을 열고 머문 것으로 보지 않는다', () => {
    const next = afterGiving({ ...view, id: 'a' }, 'a', '긁힘', 'b');
    expect(next).toEqual({ bin: 'none', id: 'b' });
    expect(refusedAtStay(next, 'b', 'key')).toBe(false);
  });

  it('머문 사진에 누른 숫자 키는 거절하고 단추는 받는다', () => {
    const stayed = afterGiving(view, 'c', '긁힘', null);
    expect(stayed).toEqual({ bin: 'none', id: 'c', stayed: '긁힘' });
    expect(refusedAtStay(stayed, 'c', 'key')).toBe(true);
    expect(refusedAtStay(stayed, 'c', 'click')).toBe(false);
  });

  it('저장하는 동안 다른 사진으로 넘겼으면 어느 사진에도 머문 것이 아니다', () => {
    const elsewhere = { bin: 'none', id: 'b' };
    expect(afterGiving(elsewhere, 'c', '긁힘', null)).toBe(elsewhere);
    expect(afterGiving(elsewhere, 'c', '긁힘', 'd')).toBe(elsewhere);
    expect(afterGiving(null, 'c', '긁힘', null)).toBeNull();
  });

  it('사진을 떠났다가 돌아오거나 이름표를 되돌린 보기에서는 거절하지 않는다', () => {
    expect(refusedAtStay(view, 'c', 'key')).toBe(false);
    expect(refusedAtStay(null, 'c', 'key')).toBe(false);
  });
});

describe('두 번 누른 단추', () => {
  const began = { photo: 'a', action: '양품' };

  it('첫 누르기와 키보드로 누른 단추는 언제나 이 사진의 것이다', () => {
    expect(strayClick(null, began, 1)).toBe(false);
    expect(strayClick(began, { photo: 'b', action: '양품' }, 1)).toBe(false);
    expect(strayClick(began, { photo: 'b', action: '양품' }, 0)).toBe(false);
  });

  it('둘째 누르기는 첫 누르기가 있던 사진과 단추에만 쓴다', () => {
    expect(strayClick(began, began, 2)).toBe(false);
    expect(strayClick(began, { photo: 'b', action: '양품' }, 2)).toBe(true);
    expect(strayClick(began, { photo: 'b', action: '양품' }, 3)).toBe(true);
    expect(strayClick(began, { photo: 'a', action: '긁힘' }, 2)).toBe(true);
  });

  it('첫 누르기가 꺼진 단추에 있어 어디서 시작했는지 모르면 쓰지 않는다', () => {
    expect(strayClick(null, began, 2)).toBe(true);
  });
});

describe('머문 까닭', () => {
  const at = { next: null, complete: true, atEnd: true };

  it('더 있는 사진을 읽지 못했으면 마지막이라거나 다 붙였다고 하지 않는다', () => {
    expect(stayReason({ ...at, complete: false })).toBe('unread');
    expect(stayReason({ ...at, complete: false, atEnd: false })).toBe('unread');
  });

  it('머문 뒤에 다음 사진을 읽어 왔으면 그렇게 말한다', () => {
    expect(stayReason({ ...at, next: 'd', atEnd: false })).toBe('next');
    expect(stayReason({ ...at, next: 'd', atEnd: false, complete: false })).toBe('next');
  });

  it('모두 읽었으면 마지막 사진과 뒤에 이미 붙인 사진이 있는 때를 나눈다', () => {
    expect(stayReason(at)).toBe('last');
    expect(stayReason({ ...at, atEnd: false })).toBe('labelled');
  });
});
