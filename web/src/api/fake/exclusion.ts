import { UNLABELED } from '../../domain/dataset';
import type { Dataset, Photo } from '../types';

/**
 * 가짜 어댑터의 사진 제외: 서버(backend/api/v2/photo_work.py)처럼 사진을 데이터에서 빼 두었다가 같은 번호·이름표·
 * 박스로 되돌린다. 빼 둔 기록은 사진과, 칸 방식이면 칸, 검출이면 박스, 분할이면 마스크 정보다.
 */
export interface ExcludedRecord {
  photo: Photo;
  /** 칸 방식의 칸 (이름표 id 또는 UNLABELED) */
  bin?: string;
  annotation?: unknown;
  mask?: unknown;
  at: number;
}

/** 사진을 데이터에서 뺀다. 없는 사진이 하나라도 있으면 아무것도 바꾸지 않고 null */
export function takePhotos(
  ds: Dataset,
  ids: readonly string[],
): { dataset: Dataset; records: ExcludedRecord[] } | null {
  const want = new Set(ids);
  const at = Date.now() / 1000;
  if (ds.kind === 'classification') {
    if (ids.some((id) => !ds.photos[id])) return null;
    const records: ExcludedRecord[] = [];
    const photos = { ...ds.photos };
    for (const id of ids) {
      const bin = ds.labels.find((l) => l.photoIds.includes(id))?.id ?? UNLABELED;
      records.push({ photo: ds.photos[id] as Photo, bin, at });
      delete photos[id];
    }
    const labels = ds.labels.map((l) => {
      const photoIds = l.photoIds.filter((id) => !want.has(id));
      const gone = l.photoIds.length - photoIds.length;
      return { ...l, photoIds, ...(l.count !== undefined ? { count: l.count - gone } : {}) };
    });
    const unlabeled = ds.unlabeled.filter((id) => !want.has(id));
    const goneUnlabeled = ds.unlabeled.length - unlabeled.length;
    return {
      dataset: {
        ...ds,
        photos,
        labels,
        unlabeled,
        ...(ds.unlabeledCount !== undefined
          ? { unlabeledCount: ds.unlabeledCount - goneUnlabeled }
          : {}),
      },
      records,
    };
  }
  const known = new Set(ds.photos.map((p) => p.id));
  if (ids.some((id) => !known.has(id))) return null;
  const records = ds.photos
    .filter((p) => want.has(p.id))
    .map((photo): ExcludedRecord =>
      ds.kind === 'detection'
        ? { photo, annotation: ds.annotations[photo.id], at }
        : { photo, mask: ds.masks[photo.id], at },
    );
  const photos = ds.photos.filter((p) => !want.has(p.id));
  if (ds.kind === 'detection') {
    const annotations = { ...ds.annotations };
    for (const id of ids) delete annotations[id];
    return { dataset: { ...ds, photos, annotations }, records };
  }
  const masks = { ...ds.masks };
  for (const id of ids) delete masks[id];
  return { dataset: { ...ds, photos, masks }, records };
}

/** 빼 둔 사진을 되돌린다. 없어진 이름표는 이름표 없음으로 둔다 (가짜 어댑터의 단순화). */
export function putPhotos(ds: Dataset, records: readonly ExcludedRecord[]): Dataset {
  if (ds.kind === 'classification') {
    const photos = { ...ds.photos };
    const add = new Map<string, string[]>();
    for (const r of records) {
      photos[r.photo.id] = r.photo;
      const bin = ds.labels.some((l) => l.id === r.bin) ? (r.bin as string) : UNLABELED;
      add.set(bin, [...(add.get(bin) ?? []), r.photo.id]);
    }
    const back = add.get(UNLABELED) ?? [];
    return {
      ...ds,
      photos,
      labels: ds.labels.map((l) => {
        const more = add.get(l.id) ?? [];
        return {
          ...l,
          photoIds: [...l.photoIds, ...more],
          ...(l.count !== undefined ? { count: l.count + more.length } : {}),
        };
      }),
      unlabeled: [...ds.unlabeled, ...back],
      ...(ds.unlabeledCount !== undefined
        ? { unlabeledCount: ds.unlabeledCount + back.length }
        : {}),
    };
  }
  const photos = [...ds.photos, ...records.map((r) => r.photo)];
  if (ds.kind === 'detection') {
    const annotations = { ...ds.annotations };
    for (const r of records)
      annotations[r.photo.id] = (r.annotation as (typeof annotations)[string] | undefined) ?? {
        reviewed: false,
        boxes: [],
      };
    return { ...ds, photos, annotations };
  }
  const masks = { ...ds.masks };
  for (const r of records) if (r.mask) masks[r.photo.id] = r.mask as (typeof masks)[string];
  return { ...ds, photos, masks };
}
