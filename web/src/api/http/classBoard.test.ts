import { describe, expect, it, vi } from 'vitest';
import { labelUndoHttp } from '../labelUndo';
import type { Http } from './client';
import { datasetFromServer, photoFromServer } from './mapping';
import type { ServerCounts, ServerPhoto } from './serverTypes';

const photo = (over: Partial<ServerPhoto> = {}) =>
  ({
    id: 'a',
    name: 'a.png',
    thumbnailUrl: '/a',
    label: null,
    split: null,
    ...over,
  }) as ServerPhoto;
const counts = (over: Partial<ServerCounts> = {}) =>
  ({ total: 0, train: 0, val: 0, test: 0, unlabeled: 0, labels: {}, ...over }) as ServerCounts;

describe('이름표의 순서', () => {
  it('서버가 보낸 만든 순서를 쓴다. 숫자로 된 이름도 앞으로 오지 않는다', () => {
    const d = datasetFromServer(
      [],
      counts({ labels: { 긁힘: 1, 양품: 0, '12': 2 }, labelOrder: ['긁힘', '양품', '12'] }),
      () => '',
    );
    expect(d.labels.map((l) => [l.name, l.count])).toEqual([
      ['긁힘', 1],
      ['양품', 0],
      ['12', 2],
    ]);
  });

  it('순서를 보내지 않는 서버에서는 받은 순서를 쓴다', () => {
    const d = datasetFromServer([], counts({ labels: { 나: 0, 가: 0 } }), () => '');
    expect(d.labels.map((l) => l.name)).toEqual(['나', '가']);
    expect(d.importedLabels).toBeUndefined();
  });
});

describe('가져온 이름표', () => {
  it('확인하지 않은 가져온 이름표만 사진에 싣는다', () => {
    const imported = (p: Partial<ServerPhoto>) => photoFromServer(photo(p), '').importedLabel;
    expect(imported({ pendingLabel: '긁힘', labelSource: 'folders' })).toBe('긁힘');
    expect(imported({ pendingLabel: '긁힘', labelSource: 'field' })).toBeUndefined();
    expect(imported({ pendingLabel: '긁힘', label: '양품' })).toBeUndefined();
    expect(imported({})).toBeUndefined();
  });

  it('칸의 수를 그대로 넘긴다', () => {
    const d = datasetFromServer([], counts({ importedLabels: { 긁힘: 3 } }), () => '');
    expect(d.importedLabels).toEqual({ 긁힘: 3 });
  });
});

it('되돌리기는 한 요청이고 되돌린 사진과 남긴 사진을 나누어 알린다', async () => {
  const post = vi.fn().mockResolvedValue({
    items: [photo({ id: 'a', revision: 7 })],
    changedSince: ['b'],
  });
  const done = await labelUndoHttp({ post } as unknown as Http).undo('p 1', { a: 6, b: 2 });
  expect(post.mock.calls).toEqual([
    ['/projects/p%201/photos/move/undo', { revisions: { a: 6, b: 2 } }],
  ]);
  expect(done).toEqual({ restored: { a: 7 }, changed: ['b'] });
});
