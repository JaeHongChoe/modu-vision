import {
  IMAGE_EXTENSIONS,
  MAX_FILE_BYTES,
  relativePathOf,
  type UploadPlan,
  type PlannedFile,
} from '../domain/uploadPlan';
import { assistantLocal as L } from '../messages.assistantLocal';

/** 이름표 교환은 폴더 구조와 상대 경로가 짝을 정한다. 가져오기 전용 묶음 하나에 유지한다. */
export function planLabels(files: readonly File[]): UploadPlan {
  const skipped: UploadPlan['skipped'] = [];
  const selected: PlannedFile[] = [];
  let photos = 0;
  let bytes = 0;
  for (const file of files) {
    const name = relativePathOf(file);
    const path = name.replaceAll('\\', '/');
    const last = path.split('/').at(-1) ?? '';
    const image = IMAGE_EXTENSIONS.has(last.slice(last.lastIndexOf('.')).toLowerCase());
    const label = /\.(json|txt|xml)$/i.test(last) || /^data\.ya?ml$/.test(last);
    if (!image && !label) {
      skipped.push({ name, reason: 'not_image' });
      continue;
    }
    if (file.size > MAX_FILE_BYTES) {
      skipped.push({ name, reason: 'too_large' });
      continue;
    }
    selected.push({ file, size: file.size, name, path, ...(!image ? { sidecar: true } : {}) });
    photos += Number(image);
    bytes += file.size;
  }
  return {
    batches: selected.length ? [selected] : [],
    bytes,
    photos,
    files: selected.length,
    skipped,
  };
}

const utf8 = new TextEncoder();
function validPath(path: string) {
  return (
    Array.from(path).length <= 1024 &&
    !/[\p{Cc}\p{Cs}:]/u.test(path) &&
    path
      .split('/')
      .every(
        (part) => part !== '' && part !== '.' && part !== '..' && utf8.encode(part).length <= 240,
      )
  );
}

export function labelIssue(plan: UploadPlan) {
  if (!plan.photos) return L.requestFiles.noPhotos;
  const paths = new Set<string>();
  for (const { path } of plan.batches[0] ?? []) {
    if (!validPath(path)) return L.requestFiles.invalidPath;
    if (paths.has(path)) return L.requestFiles.repeated;
    paths.add(path);
  }
  if (plan.skipped.some((f) => f.reason === 'too_large')) return L.requestFiles.large;
  return null;
}
