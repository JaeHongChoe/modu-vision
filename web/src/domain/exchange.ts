import type {
  LabelExportFormat,
  LabelFormat,
  LabelImportOptions,
  LabelPreview,
} from '../api/exchange';
import type { TaskKind } from '../api/types';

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

/** 첫 꼭짓점이 머리 쪽이라는 규약을 선언할 수 있는 형식 (방향 있음 프로젝트) */
export const hasHeadCorner = (f: LabelFormat): boolean => f === 'dota' || f === 'yolo_obb';

/** 검출 프로젝트가 내보낼 수 있는 형식. 회전 형식은 모든 박스가 회전 박스여야 한다. */
export function exportFormatsFor(task: TaskKind): LabelExportFormat[] {
  return task === 'location' ? ['coco', 'yolo', 'yolo_obb', 'dota', 'labelme'] : ['coco', 'yolo'];
}

export interface MappingRow {
  /** 건너뛰기 */
  skip: boolean;
  /** 새 이름. 원래 이름과 같으면 그대로 가져온다. */
  target: string;
}

export type MappingRows = Record<string, MappingRow>;

/** 미리보기에 나온 이름표마다 그대로 가져오는 행을 만든다. */
export function rowsFromPreview(preview: LabelPreview, prior: MappingRows = {}): MappingRows {
  return Object.fromEntries(
    Object.keys(preview.labelsPerClass).map((name) => [
      name,
      prior[name] ?? { skip: false, target: name },
    ]),
  );
}

/** 서버 계약의 mapping: 바꾼 것만 담고, 건너뛰기는 null */
export function mappingOf(rows: MappingRows): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [source, row] of Object.entries(rows)) {
    if (row.skip) out[source] = null;
    else if (row.target.trim() && row.target.trim() !== source) out[source] = row.target.trim();
  }
  return out;
}

/** 같은 새 이름으로 합쳐지는 원래 이름들 (두 개 이상일 때만) */
export function mergedGroups(rows: MappingRows): Record<string, string[]> {
  const groups: Record<string, string[]> = {};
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
    Boolean(a.firstCornerAtHead) === Boolean(b.firstCornerAtHead) &&
    JSON.stringify(Object.entries(a.mapping).sort()) ===
      JSON.stringify(Object.entries(b.mapping).sort())
  );
}
