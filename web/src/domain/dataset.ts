import type { ClassificationDataset, Dataset, DetectionDataset, Label, Photo } from '../api/types';

export const UNLABELED = 'unlabeled';

/** 사진 한 장을 가진 칸. 이름표 칸이 아니면 undefined. */
export function labelOf(ds: ClassificationDataset, photoId: string): Label | undefined {
  return ds.labels.find((l) => l.photoIds.includes(photoId));
}

/** 이름표의 전체 사진 수 (서버가 센 값, 없으면 받아 둔 사진 수) */
export const labelSize = (l: Label): number => l.count ?? l.photoIds.length;

export const unlabeledSize = (ds: ClassificationDataset): number =>
  ds.unlabeledCount ?? ds.unlabeled.length;

/** 칸의 사진을 모두 받아 두었는가 */
export function binComplete(ds: ClassificationDataset, bin: string): boolean {
  if (bin === UNLABELED) return ds.unlabeled.length >= unlabeledSize(ds);
  const l = ds.labels.find((x) => x.id === bin);
  return !l || l.photoIds.length >= labelSize(l);
}

/** 프로젝트의 전체 사진 수 */
export const totalPhotoCount = (ds: ClassificationDataset): number =>
  ds.labels.reduce((n, l) => n + labelSize(l), 0) + unlabeledSize(ds);

/** AI를 만드는 데 쓰이는 사진 수 (이름표 없는 사진은 제외). */
export function usablePhotoCount(ds: Dataset): number {
  return ds.kind === 'classification'
    ? ds.labels.reduce((n, l) => n + labelSize(l), 0)
    : ds.photos.length;
}

export function isEmptyDataset(ds: Dataset): boolean {
  return ds.kind === 'classification' ? totalPhotoCount(ds) === 0 : ds.photos.length === 0;
}

function withoutPhotos(ds: ClassificationDataset, ids: ReadonlySet<string>): ClassificationDataset {
  return {
    ...ds,
    labels: ds.labels.map((l) => ({ ...l, photoIds: l.photoIds.filter((id) => !ids.has(id)) })),
    unlabeled: ds.unlabeled.filter((id) => !ids.has(id)),
  };
}

/**
 * 사진을 한 칸으로 옮긴다. 이미 다른 칸에 있으면 거기서 빠지고, 옮기는 칸의 맨 끝에 붙는다.
 * target은 이름표 id 또는 UNLABELED. 모르는 칸이거나 데이터에 없는 사진은 무시한다.
 */
export function movePhotos(
  ds: ClassificationDataset,
  photoIds: readonly string[],
  target: string,
): ClassificationDataset {
  const known = [...new Set(photoIds)].filter((id) => id in ds.photos);
  if (known.length === 0) return ds;
  const toLabel = target === UNLABELED ? undefined : ds.labels.find((l) => l.id === target);
  if (target !== UNLABELED && !toLabel) return ds;
  const stripped = withoutPhotos(ds, new Set(known));
  if (target === UNLABELED) return { ...stripped, unlabeled: [...stripped.unlabeled, ...known] };
  return {
    ...stripped,
    labels: stripped.labels.map((l) =>
      l.id === target ? { ...l, photoIds: [...l.photoIds, ...known] } : l,
    ),
  };
}

/** 사진을 데이터에서 완전히 뺀다. */
export function removePhotos(
  ds: ClassificationDataset,
  photoIds: readonly string[],
): ClassificationDataset {
  const ids = new Set(photoIds);
  const photos: Record<string, Photo> = {};
  for (const [id, p] of Object.entries(ds.photos)) if (!ids.has(id)) photos[id] = p;
  return { ...withoutPhotos(ds, ids), photos };
}

export function duplicatePhotoIds(ds: ClassificationDataset): string[] {
  return Object.values(ds.photos)
    .filter((p) => p.duplicateOf !== undefined)
    .map((p) => p.id);
}

/** 이름표 칸 안에 있는 "중복" 표시 사진 수 (자동 점검에서 쌍의 수로 보여 준다). */
export function duplicatePairCount(ds: ClassificationDataset): number {
  if (ds.duplicateCount !== undefined) return ds.duplicateCount;
  return duplicatePhotoIds(ds).filter((id) => labelOf(ds, id)).length;
}

export interface DuplicatePair {
  /** "중복" 표시가 붙은 사진 (나중에 들어온 쪽) */
  copy: { id: string; file: string; label: string | null };
  /** 같은 바이트의 먼저 들어온 사진 */
  first: { id: string; file: string; label: string | null };
  /** 두 사진이 서로 다른 이름표에 있다: 같은 사진에 정답이 둘이다. */
  conflict: boolean;
}

/** 받아 둔 사진 안의 중복 쌍. 이름표가 다른 쌍을 앞에 둔다. */
export function duplicatePairs(ds: ClassificationDataset): DuplicatePair[] {
  const out: DuplicatePair[] = [];
  for (const copy of Object.values(ds.photos)) {
    if (copy.duplicateOf === undefined) continue;
    const first = ds.photos[copy.duplicateOf];
    if (!first) continue;
    const a = labelOf(ds, copy.id)?.name ?? null;
    const b = labelOf(ds, first.id)?.name ?? null;
    out.push({
      copy: { id: copy.id, file: copy.file, label: a },
      first: { id: first.id, file: first.file, label: b },
      conflict: a !== b,
    });
  }
  return out.sort((x, y) => Number(y.conflict) - Number(x.conflict));
}

export function removeDuplicates(ds: ClassificationDataset): {
  dataset: ClassificationDataset;
  removed: number;
} {
  const ids = duplicatePhotoIds(ds);
  return { dataset: removePhotos(ds, ids), removed: ids.length };
}

export type NewLabelProblem = 'empty' | 'duplicate';

export function validateNewLabel(
  ds: ClassificationDataset,
  rawName: string,
): NewLabelProblem | null {
  const name = rawName.trim();
  if (!name) return 'empty';
  if (ds.labels.some((l) => l.name === name)) return 'duplicate';
  return null;
}

export function addLabel(
  ds: ClassificationDataset,
  rawName: string,
  id: string,
): ClassificationDataset {
  if (validateNewLabel(ds, rawName) !== null) return ds;
  return { ...ds, labels: [...ds.labels, { id, name: rawName.trim(), photoIds: [] }] };
}

/** 위치 찾기: 이름표(불량 종류)별 박스 수 */
export function boxCountsByClass(ds: DetectionDataset): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const a of Object.values(ds.annotations))
    for (const b of a.boxes) counts[b.cls] = (counts[b.cls] ?? 0) + 1;
  return counts;
}

export function reviewedCount(ds: DetectionDataset): number {
  return Object.values(ds.annotations).filter((a) => a.reviewed).length;
}

/** 이름만으로 정상(양품)임을 알 수 있는 이름. 서버의 이름 규칙(class_semantics)과 같은 뜻이다. */
const NORMAL_NAMES = new Set(['양품', '정상', '정상품', '합격', 'ok', 'good', 'normal', 'pass']);

/** 이름표 중 정상으로 알아볼 수 있는 것이 정확히 하나면 그 이름. 둘 이상이거나 없으면 null (사용자가 고른다). */
export function recognisedNormalLabel(names: readonly string[]): string | null {
  const hits = names.filter((n) => NORMAL_NAMES.has(n.trim().toLowerCase()));
  return hits.length === 1 ? (hits[0] ?? null) : null;
}

/** 정상 이름표가 있는 프로젝트에서만 이름표에 의미 색을 쓴다. 없으면 undefined(중립). */
export function labelTone(
  normalLabel: string | null | undefined,
  name: string,
): 'ok' | 'bad' | undefined {
  if (!normalLabel) return undefined;
  return name.trim().toLowerCase() === normalLabel.trim().toLowerCase() ? 'ok' : 'bad';
}
