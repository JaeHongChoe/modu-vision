import { own } from './own';
import type {
  LabelExportFormat,
  LabelFolderInfo,
  LabelFormat,
  LabelImportOptions,
  LabelPreview,
} from '../api/exchange';
import type { TaskKind } from '../api/types';
import { labelIo as O } from '../messages.labelio';
import { searchText } from './searchText';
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

/** 검출에서 DOTA와 YOLO OBB만 모든 박스가 회전 박스여야 한다. LabelMe는 두 종류를 함께 기록한다. */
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
  /** 같게 보이는 다른 철자가 있어 사람이 정해야 하는 행. 빈 칸에서 시작하고, 입력한 이름은 그대로여도 보낸다. */
  lookalike?: boolean;
  /** 프로젝트에 없는 이름. 새 종류인지, 있는 종류와 같은지 사람이 정해야 하고, 정한 이름은 그대로여도 보낸다. */
  unknown?: boolean;
  /** unknown에서 새 종류를 골랐다: 이름을 고칠 수 있다 */
  fresh?: boolean;
}

export type MappingRows = Record<string, MappingRow>;

/**
 * 미리보기에 나온 이름표마다 그대로 가져오는 행을 만든다. 처음 나온 철자가 다른 철자와 같게 보이면
 * (미리보기의 classCollisions에서 다른 이름을 가리키면) 새 이름을 비워 두어 사람이 정하게 한다.
 */
export function rowsFromPreview(
  preview: Pick<LabelPreview, 'labelsPerClass' | 'sourceLabelsPerClass'> &
    Partial<Pick<LabelPreview, 'classCollisions' | 'newLabels'>>,
  prior: MappingRows = {},
): MappingRows {
  return Object.fromEntries(
    Object.keys(preview.sourceLabelsPerClass ?? preview.labelsPerClass).map((name) => {
      const other = own(preview.classCollisions, name);
      const fresh: MappingRow =
        other !== undefined && other !== name
          ? { skip: false, target: '', lookalike: true }
          : preview.newLabels?.includes(name)
            ? { skip: false, target: '', unknown: true }
            : { skip: false, target: name };
      return [name, (Object.hasOwn(prior, name) ? prior[name] : undefined) ?? fresh];
    }),
  );
}

/** 프로젝트에 없는 이름의 선택: 빈 값은 아직 정하지 않음, new는 새 종류, same:이름은 있는 종류 */
export const kindChoice = (row: MappingRow, kinds: readonly string[]): string =>
  row.fresh ? 'new' : kinds.includes(row.target) ? `same:${row.target}` : '';

export function chooseKind(row: MappingRow, source: string, choice: string): MappingRow {
  if (choice === 'new') return { ...row, fresh: true, target: source.trim() };
  return { ...row, fresh: false, target: choice.startsWith('same:') ? choice.slice(5) : '' };
}

/** 화면에 공백이 사라지지 않게, 이름표의 빈칸(전각 공백 등 포함)을 가운데점으로 보여 준다. */
export function visibleSpelling(name: string): string {
  return name.replace(/\s/gu, '·');
}

/** 서버와 같은 기준으로 앞뒤 공백을 빼고 유니코드 문자 수를 센다. 아직 정하지 않은 같게 보이는 철자는 오류가 아니다. */
export function invalidTarget(row: MappingRow): boolean {
  const name = row.target.trim();
  if (row.skip || ((row.lookalike || (row.unknown && !row.fresh)) && !row.target)) return false;
  return !name || labelTooLong(name) || /[\p{Cc}\p{Cs}]/u.test(name);
}

/** 서버 계약의 mapping: 바꾼 것만 담고, 건너뛰기는 null */
export function mappingOf(rows: MappingRows): Record<string, string | null> {
  const out: Record<string, string | null> = Object.create(null);
  for (const [source, row] of Object.entries(rows)) {
    const target = row.target.trim();
    // 앞뒤 공백만 다른 기본값은 보내지 않는다 (서버가 같은 이름으로 정리한다). 같게 보이는 철자는 정한 대로 보낸다.
    if (row.skip) out[source] = null;
    else if (target && (row.lookalike || row.unknown || target !== source.trim()))
      out[source] = target;
  }
  return out;
}

/** 같은 새 이름으로 합쳐지는 원래 이름들 (두 개 이상일 때만) */
export function mergedGroups(rows: MappingRows): Record<string, string[]> {
  const groups: Record<string, string[]> = Object.create(null);
  for (const [source, row] of Object.entries(rows)) {
    if (row.skip || (row.unknown && !row.target.trim())) continue;
    const target = searchText(row.target.trim() || source);
    (groups[target] ??= []).push(source);
  }
  return Object.fromEntries(Object.entries(groups).filter(([, v]) => v.length > 1));
}

/** 미리보기를 한 옵션과 지금 옵션이 같은가. 다르면 서버가 미리보기 번호를 거절하므로 다시 미리보기를 한다. */
export function sameOptions(a: LabelImportOptions, b: LabelImportOptions): boolean {
  return (
    a.expectedNormalLabel === b.expectedNormalLabel &&
    a.format === b.format &&
    a.reviewed === b.reviewed &&
    a.duplicatePolicy === b.duplicatePolicy &&
    Boolean(a.reviewEmpty) === Boolean(b.reviewEmpty) &&
    Boolean(a.replaceExisting) === Boolean(b.replaceExisting) &&
    Boolean(a.replaceConfirmed) === Boolean(b.replaceConfirmed) &&
    Boolean(a.leaveOutFaulty) === Boolean(b.leaveOutFaulty) &&
    Boolean(a.firstCornerAtHead) === Boolean(b.firstCornerAtHead) &&
    JSON.stringify(Object.entries(a.mapping).sort()) ===
      JSON.stringify(Object.entries(b.mapping).sort())
  );
}

/** 등록 폴더의 선택지. 분류에서는 종류로 쓸 하위 폴더가 있는 폴더가 먼저 온다. */
export function folderOptions(
  names: string[],
  known: LabelFolderInfo[] | undefined,
): { name: string; text: string }[] {
  const info = new Map((known ?? []).map((f) => [f.name, f]));
  const rows = names.map((name) => {
    const f = info.get(name);
    if (!f) return { name, text: name, last: 0 };
    if (f.subfolders === null) return { name, text: O.folderUnread(name), last: 2 };
    return f.subfolders
      ? { name, text: O.folderWith(name, f.subfolders, f.more ?? false), last: 0 }
      : { name, text: f.more ? name : O.folderWithout(name), last: f.more ? 0 : 1 };
  });
  return rows.sort((a, b) => a.last - b.last).map(({ name, text }) => ({ name, text }));
}

export const labelTooLong = (name: string) => Array.from(name.trim()).length > 100;
export const labelLimit = '이름표는 100자까지 입력할 수 있습니다. 이름을 줄이십시오.';

/** 같은 앞뒤가 겹칠 때도 서로 다른 종류를 구분한다. 저장과 접근성 이름은 원문을 쓴다. */
export function shortLabel(name: string, names: string[], compact = false) {
  const shorten = (value: string) => {
    const chars = Array.from(value);
    if (compact)
      return chars.length <= 5
        ? value
        : chars.slice(0, 2).join('') + '…' + chars.slice(-2).join('');
    // 서너 글자를 줄이려고 이름을 자르지 않는다.
    return chars.length <= 17 ? value : chars.slice(0, 8).join('') + '…' + chars.slice(-5).join('');
  };
  const brief = shorten(name);
  if (brief === name) return name;
  return names.some((other) => other !== name && shorten(other) === brief)
    ? '(' + (names.indexOf(name) + 1) + ') ' + brief
    : brief;
}
