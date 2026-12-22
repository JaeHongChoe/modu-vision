import { searchText } from './searchText';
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

/** 이름표가 없는 사본도 중복 쌍에 포함한다. */
export function duplicatePairCount(ds: ClassificationDataset): number {
  if (ds.duplicateCount !== undefined) return ds.duplicateCount;
  return duplicatePhotoIds(ds).length;
}

export interface DuplicatePair {
  /** "중복" 표시가 붙은 사진 (나중에 들어온 쪽) */
  copy: { id: string; file: string; label: string | null };
  /** 같은 바이트의 먼저 들어온 사진 */
  first: { id: string; file: string; label: string | null };
  /** 한쪽에 이름표가 없는 경우도 직접 확인해야 한다. */
  conflict: boolean;
}

export interface DuplicateReview extends DuplicatePair {
  photo: Photo;
  name: string;
  stamp: string;
  protected: boolean;
}

export interface DuplicateChoice {
  pairs: readonly DuplicateReview[];
  /** 한 쌍에서 직접 선택한 경우에만 남길 사진을 지정한다. */
  keepId?: string;
}

/** 목록에 없는 사진, 정보가 다른 사진, 아직 정하지 않은 이름표는 지우지 않는다. */
export function duplicateSelection({ pairs, keepId }: DuplicateChoice) {
  if (!pairs.length || (keepId !== undefined && pairs.length !== 1)) return null;
  const ids: string[] = [];
  const checks: [string, string][] = [];
  for (const { copy, first, stamp, protected: locked } of pairs) {
    if (locked || !stamp || first.id === copy.id) return null;
    if (keepId !== undefined) {
      const choice = [first, copy].find((p) => p.id === keepId);
      if (!choice?.label) return null;
      ids.push(keepId === first.id ? copy.id : first.id);
    } else {
      if (first.label !== copy.label) return null;
      ids.push(copy.id);
    }
    checks.push([copy.id, stamp]);
  }
  if (new Set(ids).size !== ids.length) return null;
  return {
    ids,
    duplicateChecks: Object.fromEntries(checks),
    ...(keepId !== undefined ? { resolveDuplicate: true } : {}),
  };
}

/** 받아 둔 사진 안의 중복 쌍. 이름표가 다른 쌍을 앞에 둔다. */
export function duplicatePairs(ds: ClassificationDataset): DuplicatePair[] {
  const out: DuplicatePair[] = [];
  const labels = new Map<string, string>();
  for (const label of ds.labels) for (const id of label.photoIds) labels.set(id, label.name);
  for (const copy of Object.values(ds.photos)) {
    if (copy.duplicateOf === undefined) continue;
    const first = ds.photos[copy.duplicateOf];
    if (!first) continue;
    const a = labels.get(copy.id) ?? null;
    const b = labels.get(first.id) ?? null;
    out.push({
      copy: { id: copy.id, file: copy.file, label: a },
      first: { id: first.id, file: first.file, label: b },
      conflict: a !== b,
    });
  }
  return out.sort((x, y) => Number(y.conflict) - Number(x.conflict));
}

export function reviewDuplicates(ds: ClassificationDataset): DuplicateReview[] {
  return duplicatePairs(ds).map((pair) => ({
    ...pair,
    name: pair.first.file + ' ' + pair.copy.file,
    photo: ds.photos[pair.copy.id]!,
    stamp: JSON.stringify(pair),
    protected: false,
  }));
}

export function removeDuplicates(
  ds: ClassificationDataset,
  choice?: DuplicateChoice,
): {
  dataset: ClassificationDataset;
  removed: number;
} {
  const current = reviewDuplicates(ds);
  const plan = duplicateSelection(choice ?? { pairs: current.filter((p) => !p.conflict) });
  if (!plan) return { dataset: ds, removed: 0 };
  const checks = new Map(current.map((p) => [p.copy.id, p.stamp]));
  if (Object.entries(plan.duplicateChecks).some(([id, stamp]) => checks.get(id) !== stamp))
    return { dataset: ds, removed: 0 };
  const dataset = removePhotos(ds, plan.ids);
  if (choice?.keepId) {
    for (const photo of Object.values(dataset.photos)) {
      if (photo.duplicateOf !== plan.ids[0]) continue;
      const updated = { ...photo };
      if (photo.id === choice.keepId) delete updated.duplicateOf;
      else updated.duplicateOf = choice.keepId;
      dataset.photos[photo.id] = updated;
    }
  }
  return { dataset, removed: plan.ids.length };
}

export type NewLabelProblem = 'empty' | 'duplicate';

/** 자모가 분리된 한글과 완성형을 대조합니다. 저장한 이름과 실제 이름표 번호는 그대로 둡니다. */
export const labelKey = (name: string) => searchText(name.trim());

export function ambiguousLabel(names: readonly string[]): string | null {
  const seen = new Set<string>();
  for (const name of names) {
    const key = labelKey(name);
    if (seen.has(key)) return name.normalize('NFC');
    seen.add(key);
  }
  return null;
}

export function validateNewLabel(
  ds: ClassificationDataset,
  rawName: string,
): NewLabelProblem | null {
  const name = rawName.trim();
  if (!name) return 'empty';
  if (ds.labels.some((l) => labelKey(l.name) === labelKey(name))) return 'duplicate';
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

/** 불량 종류별 확인 사진 수. 아직 받지 않은 사진은 0장으로 세지 않는다. */
export function reviewedPhotosByClass(ds: DetectionDataset) {
  if (ds.more) return undefined;
  const photos = new Map<string, number>();
  for (const annotation of Object.values(ds.annotations)) {
    if (!annotation.reviewed) continue;
    for (const cls of new Set(annotation.boxes.map((b) => b.cls)))
      photos.set(cls, (photos.get(cls) ?? 0) + 1);
  }
  return ds.classes.map((label) => ({ label, count: photos.get(label) ?? 0 }));
}

export function reviewedCount(ds: DetectionDataset): number {
  return Object.values(ds.annotations).filter((a) => a.reviewed).length;
}

/** 이름만으로 정상(양품)임을 알 수 있는 이름. 서버의 이름 규칙(class_semantics)과 같은 뜻이다. */
const NORMAL_NAMES = new Set(['양품', '정상', '정상품', '합격', 'ok', 'good', 'normal', 'pass']);

/** 이름표 중 정상으로 알아볼 수 있는 것이 정확히 하나면 그 이름. 둘 이상이거나 없으면 null (사용자가 고른다). */
export function recognisedNormalLabel(names: readonly string[]): string | null {
  const hits = names.filter((n) => NORMAL_NAMES.has(labelKey(n)));
  return hits.length === 1 ? (hits[0] ?? null) : null;
}

/** 양품 이름표가 있는 프로젝트에서만 이름표에 의미 색을 쓴다. 없으면 undefined(중립). */
export function labelTone(
  normalLabel: string | null | undefined,
  name: string,
  legacyNormalLabels?: readonly string[] | null,
): 'ok' | 'bad' | undefined {
  if (!normalLabel && legacyNormalLabels?.length)
    return legacyNormalLabels.includes(name) ? 'ok' : 'bad';
  if (!normalLabel) return undefined;
  return name.trim().toLowerCase() === normalLabel.trim().toLowerCase() ? 'ok' : 'bad';
}
