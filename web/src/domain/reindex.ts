import type { PhotoReindexPreview } from '../api/lifecycle';

export type ReindexCounts = Omit<PhotoReindexPreview, 'revision' | 'projectName'>;

/** 폴더에서 찾은 장수와 등록 장수가 각각 맞아야 승인할 수 있다. */
export function knownReindex(value: unknown): value is ReindexCounts {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const { registered, indexed, changed, unchanged, added, missing } = value as ReindexCounts;
  return (
    [registered, indexed, changed, unchanged, added, missing].every(
      (count) => Number.isSafeInteger(count) && count >= 0,
    ) &&
    registered === unchanged + changed + missing &&
    indexed === unchanged + changed + added
  );
}

export function reviewedReindex(
  value: PhotoReindexPreview | undefined,
  name: string,
): value is PhotoReindexPreview {
  return (
    knownReindex(value) &&
    value.projectName === name &&
    !!name.trim() &&
    typeof value.revision === 'string' &&
    /^[0-9a-f]{64}$/.test(value.revision)
  );
}
