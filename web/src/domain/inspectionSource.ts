import { IMAGE_EXTENSIONS } from './uploadPlan';

/** 서버에서 묶음을 접수할 수 있는 한도. 장당 제한·손상 여부는 서버가 개별 재검으로 처리한다. */
export const INSPECTION_FILES = 5000;
export const INSPECTION_BYTES = 4 * 1024 ** 3;

/** 경로는 전송하지 않는다. 사용자가 방금 선택한 사진의 출처를 시작 전에 대조할 때만 쓴다. */
export function inspectionSource(files: File[]) {
  const images = files.filter((f) =>
    IMAGE_EXTENSIONS.has(f.name.slice(f.name.lastIndexOf('.')).toLowerCase()),
  );
  const roots = new Set(images.map((f) => f.webkitRelativePath?.split('/')[0] || f.name));
  const first = images[0];
  const bytes = images.reduce((total, f) => total + f.size, 0);
  return {
    images,
    source: first?.webkitRelativePath?.split('/')[0] || first?.name || '',
    directory: Boolean(first?.webkitRelativePath),
    others: Math.max(0, roots.size - 1),
    skipped: files.length - images.length,
    tooMany: images.length > INSPECTION_FILES,
    tooLarge: bytes > INSPECTION_BYTES,
  };
}
