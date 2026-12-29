import type { ImportInput } from '../../api';
import { anomalyFolderLabel } from '../../domain/importRoles';
import { labelKey } from '../../domain/dataset';
import { pinPath, planUpload, relativePathOf } from '../../domain/uploadPlan';
import { upload as M } from '../../messages';

export type Drop = Pick<
  ImportInput,
  'files' | 'labelId' | 'unlabeledPaths' | 'photosOnly' | 'expectedNormalLabel' | 'loneFolderLabels'
> & { labelName?: string; folderMode?: 'labels' | 'flat' | 'anomaly' };

const identity = (f: File) => JSON.stringify([f.name, f.size, f.lastModified, relativePathOf(f)]);

export function sameDrop(a: File[], b: File[]) {
  if (a.length !== b.length) return false;
  const old = a.map(identity).sort();
  return b
    .map(identity)
    .sort()
    .every((v, i) => v === old[i]);
}

function plan(drop: Drop) {
  const known = drop.loneFolderLabels?.map(labelKey);
  return planUpload(drop.files ?? [], {
    flat: drop.labelId !== undefined || drop.folderMode === 'flat',
    folderLabel: drop.folderMode === 'anomaly' && !drop.labelId ? anomalyFolderLabel : undefined,
    unlabeledPaths: drop.unlabeledPaths,
    loneFolder: known ? (name) => known.includes(labelKey(name)) : undefined,
  });
}

export function sameTarget(a: Drop, b: Drop) {
  return (
    a.labelId === b.labelId &&
    a.labelName === b.labelName &&
    a.folderMode === b.folderMode &&
    !!a.photosOnly === !!b.photosOnly &&
    a.expectedNormalLabel === b.expectedNormalLabel &&
    (a.unlabeledPaths?.size ?? 0) === (b.unlabeledPaths?.size ?? 0) &&
    [...(a.unlabeledPaths ?? [])].every((path) => b.unlabeledPaths?.has(path)) &&
    ((!a.loneFolderLabels && !b.loneFolderLabels) ||
      plan(a).loneFolder?.asLabel === plan(b).loneFolder?.asLabel)
  );
}

const folder = (path: string) => (path.includes('/') ? path.split('/')[0] : undefined);

function target(drop: Drop) {
  if (drop.labelName) return M.toLabel(drop.labelName);
  const labels = new Set(
    plan(drop)
      .batches.flat()
      .map((f) => folder(f.path)),
  );
  if (labels.size > 1) return M.byFolder;
  const [name] = labels;
  return name ? M.toLabel(name) : M.withoutLabel;
}

/** 이미 접수된 사진은 새 이름표에 한 번 더 올리지 않는다. 경로가 같아도 수량을 지킨다. */
export function changeOfDrop(before: Drop, next: Drop, paths: string[], added: number) {
  const counts = new Map<string, number>();
  const saved = new Map<string, number>();
  for (const path of paths) {
    counts.set(path, (counts.get(path) ?? 0) + 1);
    const name = before.labelName ?? folder(path);
    const dest = name ? M.toLabel(name) : M.withoutLabel;
    saved.set(dest, (saved.get(dest) ?? 0) + 1);
  }
  const old = target(before);
  if (added > paths.length) saved.set(old, (saved.get(old) ?? 0) + added - paths.length);
  const omit = new Map<string, number>();
  const same = sameDrop(before.files ?? [], next.files ?? []);
  const reason =
    before.labelId !== next.labelId || before.labelName !== next.labelName
      ? M.changedLabel
      : same
        ? M.changedSettings
        : M.changedFiles;
  if (paths.length && same) {
    for (const f of plan(before).batches.flat()) {
      const n = counts.get(f.path) ?? 0;
      if (!n) continue;
      counts.set(f.path, n - 1);
      const key = identity(f.file);
      omit.set(key, (omit.get(key) ?? 0) + 1);
    }
  }
  const files = next.files?.filter((f) => {
    const key = identity(f);
    const n = omit.get(key) ?? 0;
    if (!n) return true;
    omit.set(key, n - 1);
    return false;
  });
  let updated: Drop = { ...next, files };
  // 접수한 사진을 빼고 나면 상위 폴더가 하나만 남을 수 있다. 원래 드롭 전체에서 고른 이름표를 지킨다.
  if (
    files &&
    files.length !== next.files?.length &&
    next.folderMode === 'labels' &&
    !next.labelId
  ) {
    const keep = new Set(files);
    updated = {
      ...next,
      files: plan(next)
        .batches.flat()
        .filter((f) => keep.has(f.file))
        .map(pinPath),
      loneFolderLabels: undefined,
      unlabeledPaths: undefined,
    };
  }
  return {
    old,
    reason,
    destination: target(updated),
    saved: [...saved],
    next: updated,
    photos: plan(updated).photos,
  };
}
