import { detectionReadiness } from '../../domain/checks';
import { reviewedCount } from '../../domain/dataset';
import type { DatasetPage, DetectionDataset, Photo } from '../types';

/** 실제 서버의 사진 쪽 크기 */
export const FAKE_PAGE = 500;

/**
 * 사진이 아주 많은 검출 프로젝트 (?fake=many). 예시 24장의 그림을 돌려 쓰고, 앞의 80%는 확인한 사진이다.
 * 사진 띠의 가상화, 미확인만, 번호로 가기, 첫 쪽만 받고 여는 편집기를 가짜 어댑터로 시험하고 잴 때 쓴다.
 */
export function manyPhotos(base: DetectionDataset, count: number): DetectionDataset {
  const photos: Photo[] = [];
  const annotations: DetectionDataset['annotations'] = {};
  const reviewedUntil = Math.floor(count * 0.8);
  for (let i = 0; i < count; i++) {
    const src = base.photos[i % base.photos.length] as Photo;
    const id = `${src.id}-m${i}`;
    photos.push({ ...src, id, file: `IMG_${String(i + 1).padStart(5, '0')}.png` });
    const a = base.annotations[src.id];
    if (i < reviewedUntil)
      annotations[id] = {
        reviewed: true,
        boxes: (a?.boxes ?? []).map((b, j) => ({ ...b, id: `${id}b${j}` })),
      };
  }
  return withReadiness({ ...base, photos, annotations });
}

export function withReadiness(d: DetectionDataset): DetectionDataset {
  const { ready, reason } = detectionReadiness(d);
  return { ...d, readiness: { ready, reason, warnings: [], reviewed: reviewedCount(d) } };
}

function slice(d: DetectionDataset, from: number, to: number): DetectionDataset {
  const photos = d.photos.slice(from, to);
  return {
    ...withReadiness(d),
    photos,
    annotations: Object.fromEntries(
      photos.flatMap((p) => {
        const a = d.annotations[p.id];
        return a ? [[p.id, a] as const] : [];
      }),
    ),
  };
}

/** 실제 서버의 loadDataset처럼 첫 쪽과 첫 미확인 사진이 든 쪽까지 준다 */
export function firstPages(d: DetectionDataset): DetectionDataset {
  let end = Math.min(FAKE_PAGE, d.photos.length);
  const unreviewed = (to: number) =>
    d.photos.slice(0, to).some((p) => !d.annotations[p.id]?.reviewed);
  while (end < d.photos.length && !unreviewed(end))
    end = Math.min(end + FAKE_PAGE, d.photos.length);
  const first = slice(d, 0, end);
  return end < d.photos.length
    ? { ...first, more: { cursor: String(end), total: d.photos.length, fresh: end } }
    : first;
}

export function pageAt(d: DetectionDataset, from: number): DatasetPage {
  const to = Math.min(from + FAKE_PAGE, d.photos.length);
  return { dataset: slice(d, from, to), next: to < d.photos.length ? String(to) : null };
}
