import type { ClassificationDataset } from '../api/types';

/** 저장하려고 보낸 사진의 모습: 보던 판과 이름표 */
export interface SentPhoto {
  id: string;
  file: string;
  revision: number | undefined;
  /** 보던 이름표. 없으면 null */
  label: string | null;
}

/** 저장하지 못한 까닭이 된 사진. label은 지금 이름표이고 없으면 null이다 */
export interface ChangedPhoto {
  id: string;
  file: string;
  before: string | null;
  label: string | null;
}

/** 새로 읽은 목록에 있는 사진의 판과 이름표 */
export function readPhoto(
  dataset: ClassificationDataset,
  id: string,
): { revision: number; label: string | null } | null {
  const photo = dataset.photos[id];
  if (!photo) return null;
  const label = dataset.labels.find((l) => l.photoIds.includes(id))?.name ?? null;
  return { revision: photo.revision ?? 0, label };
}

/**
 * 거절 응답에는 사진도 이름표도 없다. 그 뒤에 다시 읽은 목록(reads)을 보낸 판과 견주어 그사이 바뀐 사진과 지금 이름표를 찾는다.
 * 목록마다 읽은 때가 다를 수 있으므로 사진마다 가장 새 판을 쓴다.
 */
export function changedSince(
  sent: readonly SentPhoto[],
  reads: readonly ClassificationDataset[],
): ChangedPhoto[] {
  return sent.flatMap(({ id, file, revision, label: before }) => {
    const found = reads
      .map((dataset) => readPhoto(dataset, id))
      .reduce((a, b) => (!a || (b && b.revision > a.revision) ? b : a), null);
    if (!found || revision === undefined || found.revision <= revision) return [];
    return [{ id, file, before, label: found.label }];
  });
}

/** 읽은 목록 어디에도 없어 지금 이름표를 모르는 사진의 수 */
export const unknownCount = (
  sent: readonly SentPhoto[],
  reads: readonly ClassificationDataset[],
): number => sent.filter(({ id }) => !reads.some((dataset) => id in dataset.photos)).length;

/** 한 번에 이름을 말하는 사진 수. 목록의 앞쪽에 없어 따로 읽는 사진도 이만큼만 읽는다 */
export const NAMED = 3;
