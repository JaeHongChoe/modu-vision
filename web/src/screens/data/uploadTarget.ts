import type { ImportInput } from '../../api';
import { anomalyFolderLabel } from '../../domain/importRoles';
import { labelKey } from '../../domain/dataset';
import { sameContent } from '../../domain/fileContent';
import { pinPath, planUpload, relativePathOf } from '../../domain/uploadPlan';
import { upload as M } from '../../messages';

export type Drop = Pick<
  ImportInput,
  'files' | 'labelId' | 'unlabeledPaths' | 'photosOnly' | 'expectedNormalLabel' | 'loneFolderLabels'
> & { labelName?: string; folderMode?: 'labels' | 'flat' | 'anomaly' };

/** 견줘 볼 후보를 고르는 값. 이것이 같아도 내용이 다를 수 있으므로 같은 사진이라는 근거로 쓰지 않는다. */
const identity = (f: File) => JSON.stringify([f.name, f.size, f.lastModified, relativePathOf(f)]);

export function sameDrop(a: File[], b: File[]) {
  if (a.length !== b.length) return false;
  const old = a.map(identity).sort();
  return b
    .map(identity)
    .sort()
    .every((v, i) => v === old[i]);
}

/** 새로 고른 파일과, 내용까지 같은 앞선 파일. 앞선 파일 하나는 한 번만 짝이 된다. */
export type SameFiles = ReadonlyMap<File, File>;

/** 같은 파일 객체로 이미 아는 짝 */
export function knownPairs(before: File[], next: File[]): SameFiles {
  const old = new Set(before);
  return new Map(next.filter((f) => old.has(f)).map((f) => [f, f]));
}

/** 이름, 크기, 수정 시각, 경로가 같은 것끼리만 내용을 읽어 짝을 짓는다. */
export async function pairFiles(before: File[], next: File[], late = () => false) {
  let unread = false;
  const pairs = new Map(knownPairs(before, next));
  const left = new Map<string, File[]>();
  const used = new Set(pairs.values());
  for (const f of before)
    if (!used.has(f)) left.set(identity(f), [...(left.get(identity(f)) ?? []), f]);
  for (const f of next) {
    if (late()) break;
    if (pairs.has(f)) continue;
    const candidates = left.get(identity(f)) ?? [];
    for (const [i, old] of candidates.entries()) {
      if (late()) break;
      if (
        await sameContent(
          old,
          f,
          () => {
            unread = true;
          },
          'complete',
        )
      ) {
        pairs.set(f, old);
        candidates.splice(i, 1);
        break;
      }
    }
  }
  return { pairs, unread };
}

/** 새로 고른 것이 앞서 고른 것과 장수도 내용도 모두 같다. */
export const allPaired = (before: Drop, next: Drop, pairs: SameFiles) =>
  before.files?.length === next.files?.length && (next.files ?? []).every((f) => pairs.has(f));

function plan(drop: Drop) {
  const known = drop.loneFolderLabels?.map(labelKey);
  return planUpload(drop.files ?? [], {
    flat: drop.labelId !== undefined || drop.folderMode === 'flat',
    folderLabel: drop.folderMode === 'anomaly' && !drop.labelId ? anomalyFolderLabel : undefined,
    unlabeledPaths: drop.unlabeledPaths,
    loneFolder: known ? (name) => known.includes(labelKey(name)) : undefined,
  });
}

/** 취소하거나 일부만 전송했을 때 남은 수에 첨부 파일과 숨김 파일을 넣지 않는다. */
export const photoCount = (drop: Drop) => plan(drop).photos;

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

/**
 * 이미 접수된 사진은 새 이름표에 한 번 더 올리지 않는다. 경로가 같아도 수량을 지킨다.
 * 빼는 것은 접수된 파일과 내용까지 같은 것(pairs)뿐이다. 견주지 못한 파일은 저장되었다고 하지 않고 보낸다.
 */
export function changeOfDrop(
  before: Drop,
  next: Drop,
  paths: string[],
  added: number,
  pairs: SameFiles = knownPairs(before.files ?? [], next.files ?? []),
  confirmed?: ReadonlySet<File>,
) {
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
  const stored = new Set<File>();
  const same = allPaired(before, next, pairs);
  const reason =
    before.labelId !== next.labelId || before.labelName !== next.labelName
      ? M.changedLabel
      : same
        ? M.changedSettings
        : M.changedFiles;
  if (paths.length) {
    // 순번 정보가 없는 접수 내역은 그 경로의 파일이 모두 들어간 때만 쓸 수 있다.
    const batch = plan(before).batches.flat();
    const all = new Map<string, number>();
    for (const f of batch) all.set(f.path, (all.get(f.path) ?? 0) + 1);
    for (const f of batch) {
      if (confirmed ? confirmed.has(f.file) : counts.get(f.path) === all.get(f.path))
        stored.add(f.file);
    }
  }
  const files = next.files?.filter((f) => !stored.has(pairs.get(f)!));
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
