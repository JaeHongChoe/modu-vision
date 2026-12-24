import { describe, expect, it } from 'vitest';
import { labelEdit as L } from '../../messages.labeledit';
import { NOTHING_TOLD, sentenceOf, told, type Told } from './droppedMarks';

const drop = (state: Told, photo: number, cause: 'photo' | 'saving' = 'photo') =>
  told(state, { type: 'drop', drop: { photo, cause, mark: 'box' } });
const press = (state: Told) => told(state, { type: 'press' });
const time = (state: Told) => told(state, { type: 'time' });
const dropAll = (...photos: number[]) => photos.reduce((s, p) => drop(s, p), NOTHING_TOLD);
const photosOf = (state: Told) => state.drops.map((d) => d.photo);

describe('버린 표시를 말하는 차례', () => {
  it('확인하지 않은 채 세 사진에서 버리면 그때마다 그 사진을 말하고, 앞선 사진도 남는다', () => {
    let state = NOTHING_TOLD;
    const named: number[] = [];
    for (const photo of [1, 4, 7]) {
      const before = state.turn;
      state = time(drop(state, photo));
      expect(state.turn).toBeGreaterThan(before);
      named.push(sentenceOf(state.drops)!.newest.photo);
    }
    expect(named).toEqual([1, 4, 7]);
    expect(sentenceOf(state.drops)).toMatchObject({ shown: [1, 4], more: 0 });
    const done = time(press(state));
    expect(done).toMatchObject({ drops: [], phase: 'open' });
  });

  it('문장이 바뀐 직후의 누름은 아무것도 확인하지 않는다', () => {
    const state = drop(time(dropAll(1)), 2);
    expect(press(state)).toBe(state);
    expect(photosOf(time(press(state)))).toEqual([1, 2]);
    expect(press(time(state)).phase).toBe('leaving');
  });

  it('확인을 누른 뒤 자리를 지키는 동안 버린 것은 남고, 확인한 것은 다시 말하지 않는다', () => {
    const state = drop(press(time(dropAll(1, 2))), 3);
    expect(photosOf(state)).toEqual([3]);
    expect(press(state)).toBe(state);
  });

  it('같은 사진에서 또 버리면 새 까닭을 말하고, 번호를 두 번 적지 않는다', () => {
    const state = drop(dropAll(1, 2), 1, 'saving');
    expect(sentenceOf(state.drops)).toEqual({
      newest: { photo: 1, cause: 'saving', mark: 'box' },
      shown: [2],
      more: 0,
    });
    expect(drop(state, 1, 'saving').turn).toBeGreaterThan(state.turn);
  });

  it('번호를 적지 못한 사진은 확인을 누른 뒤에 말한다', () => {
    const many = time(dropAll(9, 2, 3, 4, 5, 6, 7, 8));
    expect(sentenceOf(many.drops)).toMatchObject({
      newest: { photo: 8 },
      shown: [3, 4, 5, 6, 7],
      more: 2,
    });
    const rest = time(press(many));
    expect(rest).toMatchObject({ phase: 'fresh' });
    expect(photosOf(rest)).toEqual([9, 2]);
    expect(time(press(time(rest))).drops).toEqual([]);
  });

  it('함께 보이는 다른 문장이 나오면 잠시 확인을 받지 않는다', () => {
    const state = told(time(dropAll(1)), { type: 'other' });
    expect(press(state)).toBe(state);
    expect(photosOf(state)).toEqual([1]);
  });

  it('앞선 사진을 하나면 번호로, 여럿이면 장수와 번호로, 많으면 나머지 장수로 적는다', () => {
    expect(L.drawnEarlier([4], 0)).toBe('앞서 4번 사진에 표시한 것도 반영하지 않았습니다.');
    expect(L.drawnEarlier([1, 4], 0)).toBe(
      '앞서 사진 2장(1, 4번)에 표시한 것도 반영하지 않았습니다.',
    );
    expect(L.drawnEarlier([3, 4, 5, 6, 1200], 7)).toBe(
      '앞서 사진 12장(3, 4, 5, 6, 1,200번 외 7장)에 표시한 것도 반영하지 않았습니다.',
    );
  });
});
