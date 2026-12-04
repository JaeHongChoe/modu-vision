import { describe, expect, it } from 'vitest';
import type { DetectionDataset, Photo } from '../api/types';
import { appendPage, keepLoaded, keepTail, totalPhotos } from './datasetPages';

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
