import type {
  LabelExportFormat,
  LabelFormat,
  LabelImportOptions,
  LabelPreview,
} from '../api/exchange';
import type { TaskKind } from '../api/types';
import { IMAGE_EXTENSIONS, MAX_FILE_BYTES, relativePathOf } from './uploadPlan';

/** 이름표 가져오기를 지원하는 프로젝트 종류 (이상 영역은 서버가 거절한다) */
export const canExchange = (task: TaskKind): boolean => task !== 'anomaly';

/** 결함 생성(양품 합성) 미리보기를 지원하는 프로젝트 종류: 양품/불량 분류, 검출, 분할 */
export const canSynthesize = (task: TaskKind): boolean =>
  task === 'goodbad' || task === 'location' || task === 'segmentation';

export function formatsFor(task: TaskKind): LabelFormat[] {
  if (task === 'segmentation') return ['coco', 'yolo', 'labelme', 'folders'];
  // 검출은 회전 박스 형식(DOTA, YOLO OBB, 네 꼭짓점 LabelMe)도 읽는다
  if (task === 'location') return ['coco', 'yolo', 'voc', 'folders', 'dota', 'yolo_obb', 'labelme'];
  // 분류는 폴더 이름이 곧 이름표다. 첫 형식(기본 선택)을 폴더 이름으로 둔다.
  return ['folders', 'coco', 'yolo', 'voc'];
}

/** 파일 이름은 형식을 미리 고를 단서일 뿐이다. 실제 짝과 도형은 서버가 미리보기에서 검사한다. */
export function labelFormatHint(task: TaskKind, files: File[]): LabelFormat | null {
  if (task !== 'location' && task !== 'segmentation') return null;
  const paths = labelUploadFiles(files).map(relativePathOf);
  const stems = new Set(
    paths
      .filter((p) => IMAGE_EXTENSIONS.has(p.slice(p.lastIndexOf('.')).toLowerCase()))
      .map((p) => p.slice(0, p.lastIndexOf('.'))),
  );
  if (paths.some((p) => /\.json$/i.test(p) && stems.has(p.slice(0, -5)))) return 'labelme';
  if (paths.some((p) => /(^|\/)(classes\.txt|data\.ya?ml)$/i.test(p))) return 'yolo';
  if (paths.some((p) => /\.json$/i.test(p))) return 'coco';
  if (task === 'location' && paths.some((p) => /\.xml$/i.test(p))) return 'voc';
  if (
    paths.some((p) => /\.txt$/i.test(p) && (stems.has(p.slice(0, -4)) || /(^|\/)labels\//i.test(p)))
  )
    return 'yolo';
  return null;
}

/** 이름표 전송에서는 숨김 파일과 숨김 폴더를 제외한다. */
export const labelUploadFiles = (files: readonly File[]) =>
  files.filter(
    (f) =>
      !relativePathOf(f)
        .split('/')
        .some((part) => part.startsWith('.')),
  );

/** 사진과 달리 한 이름표 묶음은 모든 짝을 함께 확인한다. 전송 정보까지 합쳐 256 MiB이므로 파일 합계만으로 한도에 닿아도 보낼 수 없다. */
export function labelUploadLimits(selected: readonly File[]) {
  const files = labelUploadFiles(selected);
  const hidden = selected.length - files.length;
  const hasPhoto = files.some(
    (f) =>
      f.size > 0 &&
      f.size <= MAX_FILE_BYTES &&
      IMAGE_EXTENSIONS.has(f.name.slice(f.name.lastIndexOf('.')).toLowerCase()),
  );
  const bytes = files.reduce((n, file) => n + file.size, 0);
  const oversized = files.filter((file) => file.size > MAX_FILE_BYTES).map(relativePathOf);
  const tooMany = files.length > 5000;
  const tooLarge = bytes >= 256 * 1024 ** 2;
  return {
    bytes,
    oversized,
    tooMany,
    tooLarge,
    files,
    hidden,
    hasPhoto,
    blocked: (hidden > 0 && !files.length) || !!oversized.length || tooMany || tooLarge,
  };
}

/** 첫 꼭짓점이 머리 쪽이라는 규약을 선언할 수 있는 형식 (방향 있음 프로젝트) */
export const hasHeadCorner = (f: LabelFormat): boolean => f === 'dota' || f === 'yolo_obb';

/** 검출 프로젝트가 내보낼 수 있는 형식. 회전 형식은 모든 박스가 회전 박스여야 한다. */
export function exportFormatsFor(task: TaskKind): LabelExportFormat[] {
  return task === 'location' ? ['coco', 'yolo', 'yolo_obb', 'dota', 'labelme'] : ['coco', 'yolo'];
}

/** 영역 분할 엔진의 0번 클래스. 다른 작업이나 다른 철자의 이름은 그대로 둔다. */
export const reservedMaskName = (task: TaskKind | undefined, name: string): boolean =>
  task === 'segmentation' && name.trim() === 'background';

export interface MappingRow {
  /** 건너뛰기 */
  skip: boolean;
  /** 새 이름. 원래 이름과 같으면 그대로 가져온다. */
  target: string;
}

export type MappingRows = Record<string, MappingRow>;

/** 미리보기에 나온 이름표마다 그대로 가져오는 행을 만든다. */
export function rowsFromPreview(
  preview: Pick<LabelPreview, 'labelsPerClass' | 'sourceLabelsPerClass'>,
  prior: MappingRows = {},
): MappingRows {
  return Object.fromEntries(
    Object.keys(preview.sourceLabelsPerClass ?? preview.labelsPerClass).map((name) => [
      name,
      (Object.hasOwn(prior, name) ? prior[name] : undefined) ?? { skip: false, target: name },
    ]),
  );
}

/** 서버와 같은 기준으로 앞뒤 공백을 빼고 유니코드 문자 수를 센다. */
export function invalidTarget(row: MappingRow): boolean {
  const name = row.target.trim();
  return !row.skip && (!name || Array.from(name).length > 100 || /[\p{Cc}\p{Cs}]/u.test(name));
}

/** 서버 계약의 mapping: 바꾼 것만 담고, 건너뛰기는 null */
export function mappingOf(rows: MappingRows): Record<string, string | null> {
  const out: Record<string, string | null> = Object.create(null);
  for (const [source, row] of Object.entries(rows)) {
    if (row.skip) out[source] = null;
    else if (row.target.trim() && row.target.trim() !== source) out[source] = row.target.trim();
  }
  return out;
}

/** 같은 새 이름으로 합쳐지는 원래 이름들 (두 개 이상일 때만) */
export function mergedGroups(rows: MappingRows): Record<string, string[]> {
  const groups: Record<string, string[]> = Object.create(null);
  for (const [source, row] of Object.entries(rows)) {
    if (row.skip) continue;
    const target = (row.target.trim() || source).toLocaleLowerCase();
    (groups[target] ??= []).push(source);
  }
  return Object.fromEntries(Object.entries(groups).filter(([, v]) => v.length > 1));
}

/** 미리보기를 한 옵션과 지금 옵션이 같은가. 다르면 서버가 미리보기 번호를 거절하므로 다시 미리보기를 한다. */
export function sameOptions(a: LabelImportOptions, b: LabelImportOptions): boolean {
  return (
    a.format === b.format &&
    a.reviewed === b.reviewed &&
    a.duplicatePolicy === b.duplicatePolicy &&
    Boolean(a.reviewEmpty) === Boolean(b.reviewEmpty) &&
    Boolean(a.firstCornerAtHead) === Boolean(b.firstCornerAtHead) &&
    JSON.stringify(Object.entries(a.mapping).sort()) ===
      JSON.stringify(Object.entries(b.mapping).sort())
  );
}
