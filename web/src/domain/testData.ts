import type { ClassificationDataset, DetectionDataset, Photo } from '../api/types';

const photo = (id: string, extra: Partial<Photo> = {}): Photo => ({
  id,
  file: `${id}.jpg`,
  url: `data:,${id}`,
  ...extra,
});

/** 시험용 작은 분류 데이터: 좋음 a1..a3, 나쁨 b1..b2, 이름표 없음 u1 */
export function smallDataset(): ClassificationDataset {
  const ids = ['a1', 'a2', 'a3', 'b1', 'b2', 'u1'];
  return {
    kind: 'classification',
    settingsRevision: null,
    photos: Object.fromEntries(ids.map((id) => [id, photo(id)])),
    labels: [
      { id: 'L1', name: '양품', photoIds: ['a1', 'a2', 'a3'] },
      { id: 'L2', name: '불량', photoIds: ['b1', 'b2'] },
    ],
    unlabeled: ['u1'],
  };
}

/** n장을 가진 이름표들로 만든 분류 데이터 */
export function datasetWithCounts(counts: Record<string, number>): ClassificationDataset {
  const photos: Record<string, Photo> = {};
  const labels = Object.entries(counts).map(([name, n], i) => {
    const photoIds = Array.from({ length: n }, (_, k) => {
      const id = `${i}-${k}`;
      photos[id] = photo(id);
      return id;
    });
    return { id: `L${i}`, name, photoIds };
  });
  return { kind: 'classification', photos, labels, unlabeled: [], settingsRevision: null };
}

export function detectionDataset(
  reviewed: number,
  total = 12,
  boxesPerPhoto = 1,
): DetectionDataset {
  const photos = Array.from({ length: total }, (_, i) => photo(`d${i}`));
  const annotations: DetectionDataset['annotations'] = {};
  photos.slice(0, reviewed).forEach((p, i) => {
    annotations[p.id] = {
      reviewed: true,
      boxes: Array.from({ length: boxesPerPhoto }, (_, k) => ({
        id: `${p.id}b${k}`,
        cls: i % 2 ? '긁힘' : '찍힘',
        x: 10,
        y: 10,
        w: 20,
        h: 20,
      })),
    };
  });
  return { kind: 'detection', photos, classes: ['긁힘', '찍힘'], annotations };
}

export { photo };
