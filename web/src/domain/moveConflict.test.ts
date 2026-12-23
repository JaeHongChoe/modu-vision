import { describe, expect, it } from 'vitest';
import type { ClassificationDataset, Photo } from '../api/types';
import { changedSince, unknownCount, type SentPhoto } from './moveConflict';

const read = (rows: readonly (readonly [string, number, string | null])[]) =>
  ({
    kind: 'classification',
    labels: ['긁힘', '양품'].map((name) => ({
      id: `l:${name}`,
      name,
      photoIds: rows.filter(([, , label]) => label === name).map(([id]) => id),
    })),
    unlabeled: rows.filter(([, , label]) => label === null).map(([id]) => id),
    photos: Object.fromEntries(
      rows.map(([id, revision]) => [id, { id, file: `${id}.png`, revision } as Photo]),
    ),
  }) as unknown as ClassificationDataset;
const sent = (id: string, label: string | null = null): SentPhoto => ({
  id,
  file: `${id}.png`,
  revision: 1,
  label,
});

describe('저장이 엇갈린 사진', () => {
  it('보낸 뒤에 판이 오른 사진만, 지금 이름표와 함께 말한다', () => {
    const now = read([
      ['a', 1, null],
      ['b', 2, '양품'],
      ['c', 3, null],
    ]);
    expect(changedSince([sent('a'), sent('b'), sent('c', '긁힘')], [now])).toEqual([
      { id: 'b', file: 'b.png', before: null, label: '양품' },
      { id: 'c', file: 'c.png', before: '긁힘', label: null },
    ]);
  });

  it('여러 목록 가운데 가장 새로 읽은 판을 쓴다', () => {
    const [old, now] = [read([['a', 1, null]]), read([['a', 2, '긁힘']])];
    for (const reads of [
      [old, now],
      [now, old],
    ])
      expect(changedSince([sent('a')], reads)).toMatchObject([{ label: '긁힘' }]);
  });

  it('읽은 목록에 없거나 보낸 판을 모르면 아무 말도 하지 않는다', () => {
    expect(changedSince([sent('a')], [read([])])).toEqual([]);
    expect(
      changedSince([{ ...sent('a'), revision: undefined }], [read([['a', 2, '양품']])]),
    ).toEqual([]);
  });

  it('어느 목록에도 없는 사진은 확인하지 못한 수로 센다', () => {
    const reads = [read([['a', 1, null]]), read([['b', 2, '양품']])];
    expect(unknownCount([sent('a'), sent('b'), sent('c'), sent('d')], reads)).toBe(2);
    expect(unknownCount([sent('a')], reads)).toBe(0);
    expect(unknownCount([sent('a')], [])).toBe(1);
  });
});
