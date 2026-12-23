import { labelKey } from './dataset';
import { planUpload } from './uploadPlan';

/** backend/api/v2/routes.py의 이상 영역 가져오기와 같다: 이 이름의 폴더는 양품·불량으로 들어간다 (대소문자 무시). */
const ROLES = new Map<string, 'good' | 'defect'>([
  ['ok', 'good'],
  ['good', 'good'],
  ['양품', 'good'],
  ['ng', 'defect'],
  ['defect', 'defect'],
  ['불량', 'defect'],
]);

/** 폴더 깊이와 무관하게 양품과 불량이 함께 표시된 경로는 비워 두고 사람이 분류한다. */
function folderRole(folders: readonly string[]) {
  let found: 'good' | 'defect' | undefined;
  for (const folder of folders) {
    const role = ROLES.get(folder.normalize('NFC').toLowerCase());
    if (role && found && found !== role) return 'conflict';
    if (role) found = role;
  }
  return found;
}

export function anomalyFolderLabel(folders: readonly string[]) {
  const role = folderRole(folders);
  return role === 'conflict' ? '' : (role ?? '');
}

export interface FolderRoles {
  good: number;
  defect: number;
  /** 알아본 폴더 밖의 사진 (이름표 없이 들어온다) */
  other: number;
  /** 이름표 없이 두는 사진 중 상위·하위 폴더의 뜻이 다른 사진 */
  conflicts?: string[];
}

/** 실제 보낼 경로를 기준으로 센다. 건너뛸 파일이나 묶음 크기에 따라 미리 보기와 결과가 달라지면 안 된다. */
export function anomalyFolderRoles(files: readonly File[]): FolderRoles {
  const roles: FolderRoles = { good: 0, defect: 0, other: 0 };
  for (const batch of planUpload(files).batches) {
    for (const { name } of batch) {
      const role = folderRole(name.split(/[\\/]+/).slice(0, -1));
      if (role === 'conflict') {
        (roles.conflicts ??= []).push(name);
        roles.other += 1;
      } else {
        roles[role ?? 'other'] += 1;
      }
    }
  }
  return roles;
}

// 분류에서는 이름이 같은 폴더만 비교합니다. 폴더 이름 일부를 근거로 양품을 새로 지정하지 않습니다.
const CLASS_ROLES = new Map([
  ...ROLES,
  ...['정상', '정상품', '합격', 'normal', 'pass', 'passed'].map((word) => [word, 'good'] as const),
  ...['불량품', '불합격', '비정상', '결함', 'nok', 'defective', 'fail', 'failed'].map(
    (word) => [word, 'defect'] as const,
  ),
]);

function disagreesWithFolder(known: ReadonlyMap<string, string>, normal: string | null) {
  return (folders: string[], label: string) => {
    const key = labelKey(label);
    // 양품 이름표를 처음 정하기 전에도 ‘양품’과 ‘NG’는 서로 다른 뜻입니다.
    const meaning = CLASS_ROLES.get(key);
    const selected = normal === null ? undefined : key === labelKey(normal) ? 'good' : 'defect';
    return folders.some((folder) => {
      const part = labelKey(folder);
      if (part === key) return false;
      const role = CLASS_ROLES.get(part);
      return (
        known.has(part) ||
        (role !== undefined &&
          (role !== (meaning ?? selected) || (selected !== undefined && role !== selected)))
      );
    });
  };
}

/** 전송 경로로 줄일 때 사라지는 상하위 이름표를 원래 경로와 비교합니다. */
export function classificationFolderReview(
  files: readonly File[],
  labels: readonly string[],
  normal: string | null,
) {
  const plan = planUpload(files);
  const known = new Map(labels.map((name) => [labelKey(name), name]));
  const disagrees = disagreesWithFolder(known, normal);
  const conflicts: string[] = [];
  for (const batch of plan.batches) {
    for (const { name, path } of batch) {
      const folders = name.split(/[\\/]+/).slice(0, -1);
      if (folders.length < 2 || !path.includes('/')) continue;
      const target = path.split('/')[0]!;
      if (disagrees(folders, target)) conflicts.push(name);
    }
  }
  return conflicts.length ? { conflicts, photos: plan.photos } : null;
}

/** 자동 점검에서 한 이름표를 골랐을 때, 그 이름표로 폴더 전체를 넣어도 되는지 확인합니다.
 * 분류의 일반 가져오기는 첫 하위 폴더를 이름표로 씁니다. 경로의 다른 이름표가 그와 다르면
 * 자동 분류를 제안하지 않습니다. */
export function labelFolderReview(
  files: readonly File[],
  target: string,
  labels: readonly string[],
  normal: string | null,
) {
  const known = new Map(labels.map((name) => [labelKey(name), name]));
  const disagrees = disagreesWithFolder(known, normal);
  const plan = planUpload(files);
  if (!plan.photos) return null;
  const conflicts: string[] = [];
  const counts = new Map<string, number>();
  let exact = true;
  let canSplit = true;
  for (const batch of plan.batches) {
    for (const { name, path } of batch) {
      const folders = name.split(/[\\/]+/).slice(0, -1);
      if (!folders.length) {
        canSplit = false;
        continue;
      }
      if (disagrees(folders, target)) conflicts.push(name);
      if (folders.length !== 1 || labelKey(folders[0]!) !== labelKey(target)) exact = false;
      const split = path.includes('/') ? known.get(labelKey(path.split('/')[0]!)) : undefined;
      if (!split || disagrees(folders, split)) canSplit = false;
      else counts.set(split, (counts.get(split) ?? 0) + 1);
    }
  }
  if (exact && !conflicts.length) return null;
  return {
    target,
    photos: plan.photos,
    conflicts,
    split: canSplit && conflicts.length > 0 ? [...counts.entries()] : null,
  };
}
