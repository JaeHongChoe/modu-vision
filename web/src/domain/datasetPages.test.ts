import { describe, expect, it } from 'vitest';
import type { DetectionDataset, Photo } from '../api/types';
import {
  appendPage,
  insertWindow,
  atNumber,
  positionOf,
  receivedCount,
  keepLoaded,
  keepTail,
  totalPhotos,
} from './datasetPages';

const photo = (i: number): Photo => ({ id: `p${i}`, file: `IMG_${i}.png`, url: '' });
const range = (a: number, b: number) => Array.from({ length: b - a }, (_, i) => photo(a + i));

const det = (photos: Photo[], more?: DetectionDataset['more']): DetectionDataset => ({
  kind: 'detection',
  photos,
  classes: ['긁힘'],
  annotations: Object.fromEntries(
    photos.map((p) => [p.id, { reviewed: false, revision: 1, boxes: [] }]),
  ),
  ...(more ? { more } : {}),
});

describe('사진 쪽 이어 받기', () => {
  it('다음 쪽을 붙이고, 마지막 쪽이면 이어 받기를 끝낸다', () => {
    let d = det(range(0, 3), { cursor: 'c1', total: 7, fresh: 3 });
    d = appendPage(d, 'c1', { dataset: det(range(3, 6)), next: 'c2' });
    expect(d.photos.map((p) => p.id)).toEqual(['p0', 'p1', 'p2', 'p3', 'p4', 'p5']);
    expect(d.more).toEqual({ cursor: 'c2', total: 7, fresh: 6 });
    d = appendPage(d, 'c2', { dataset: det(range(6, 7)), next: null });
    expect(d.photos).toHaveLength(7);
    expect(d.more).toBeUndefined();
    expect(totalPhotos(d)).toBe(7);
    expect(d.annotations.p6).toBeDefined();
  });

  it('같은 커서의 쪽은 두 번 붙이지 않는다 (여러 화면이 같은 이어 받기를 볼 때)', () => {
    const d = det(range(0, 3), { cursor: 'c1', total: 6, fresh: 3 });
    const once = appendPage(d, 'c1', { dataset: det(range(3, 6)), next: null });
    expect(appendPage(once, 'c1', { dataset: det(range(3, 6)), next: null })).toBe(once);
  });

  it('다시 읽어 첫 쪽만 오면 직전 목록의 뒤쪽을 이어 두어 보던 사진이 사라지지 않는다', () => {
    const old = det(range(0, 9));
    const fresh = det(range(0, 3), { cursor: 'c1', total: 9, fresh: 3 });
    const kept = keepLoaded(old, fresh) as DetectionDataset;
    expect(kept.photos.map((p) => p.id)).toEqual(old.photos.map((p) => p.id));
    expect(kept.more).toEqual({ cursor: 'c1', total: 9, fresh: 3 });
    // 이어 받은 쪽이 뒤쪽을 차례로 바꾼다. 그사이 지워진 p4는 이어 받은 쪽에 없으므로 사라진다.
    const next = appendPage(kept, 'c1', {
      dataset: det([photo(3), photo(5), photo(6)]),
      next: 'c2',
    });
    expect(next.photos.map((p) => p.id)).toEqual(['p0', 'p1', 'p2', 'p3', 'p5', 'p6', 'p7', 'p8']);
  });

  it('앞쪽 범위에서 지운 사진은 이어 두지 않는다', () => {
    const old = det(range(0, 6));
    const fresh = det([photo(0), photo(2), photo(3)], { cursor: 'c1', total: 5, fresh: 3 });
    expect(keepTail(old.photos, fresh.photos).map((p) => p.id)).toEqual(['p4', 'p5']);
  });

  it('쪽으로 나뉘지 않은 새 값은 그대로 쓴다', () => {
    const fresh = det(range(0, 2));
    expect(keepLoaded(det(range(0, 9)), fresh)).toBe(fresh);
  });
});

it('먼저 연 가운데 쪽과 이어 받은 앞쪽이 만나도 번호와 장수가 맞는다', () => {
  const first = det(range(0, 3), { cursor: 'c1', total: 10, fresh: 3 });
  const d = insertWindow(first, 5, { dataset: det(range(5, 8)), next: 'x' }) as DetectionDataset;
  expect(atNumber(d, 4)).toBeUndefined();
  expect(positionOf(d, 3)).toBe(6);
  expect(receivedCount(d)).toBe(6);
  const a = appendPage(d, 'c1', { dataset: det(range(3, 6)), next: 'c2' });
  expect(receivedCount(a)).toBe(8);
  expect(atNumber(a, 7)?.id).toBe('p6');
  const b = appendPage(a, 'c2', { dataset: det(range(6, 10)), next: null });
  expect(b.photos).toEqual(range(0, 10));
});

it('앞에서 지우거나 뒤에 넣어 장수가 바뀌면 커서를 다시 맞춘다', () => {
  const d = det(range(0, 3), { cursor: 'c1', total: 10, fresh: 3 });
  const a = insertWindow(d, 5, {
    dataset: det(range(6, 9)),
    next: null,
    total: 8,
  }) as DetectionDataset;
  expect(a.more?.cursor).toBe('0');
  expect(atNumber(a, 6)?.id).toBe('p6');
  const b = appendPage(a, '0', { dataset: det(range(1, 4)), next: 'c2', total: 8 });
  expect(atNumber(b, 1)?.id).toBe('p1');
  expect(appendPage(b, 'c2', { dataset: det(range(4, 7)), next: 'c3', total: 9 }).more?.fresh).toBe(
    0,
  );
});

it('박스를 저장한 뒤에 도착한 쪽이 저장 전 박스를 되살리지 않는다', () => {
  const first = det(range(0, 3), { cursor: 'c1', total: 6, fresh: 3 });
  const page = { dataset: det(range(3, 6)), next: null };
  const d = insertWindow(first, 3, page) as DetectionDataset;
  d.annotations.p4 = { reviewed: true, revision: 2, boxes: [] };
  expect(appendPage(d, 'c1', page).annotations.p4?.revision).toBe(2);
});

it('한 장을 더하고 한 장을 지워도 겹치는 쪽에서 바뀐 순번을 알아낸다', () => {
  const first = det(range(0, 3), { cursor: 'c1', total: 6, fresh: 3 });
  const page = { dataset: det(range(3, 7)), next: null, total: 6 };
  const d = insertWindow(first, 2, page) as DetectionDataset;
  expect(atNumber(d, 3)?.id).toBe('p3');
  expect(d.more?.cursor).toBe('0');
});

it('이어 받기의 기준 사진이 삭제되면 다시 받은 앞쪽부터 센다', () => {
  const first = det(range(0, 3), { cursor: 'name:p2', total: 8, fresh: 3 });
  const page = {
    dataset: det([photo(0), photo(1), photo(3)]),
    next: 'name:p3',
    total: 7,
    restarted: true,
  };
  const d = appendPage(first, 'name:p2', page);
  expect(atNumber(d, 3)?.id).toBe('p3');
  expect(receivedCount(d)).toBe(3);
  expect(d.photos.some((p) => p.id === 'p2')).toBe(false);
  expect(keepLoaded(first, d)).toBe(d);
});
