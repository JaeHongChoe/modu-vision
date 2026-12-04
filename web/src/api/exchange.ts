import type { LabelPreview } from './generated';

/** 이름표 가져오기·내보내기. 서버 계약: docs/rebuild/api-v2.md "외부 이름표 교환". */

export type LabelFormat =
  | 'coco'
  | 'yolo'
  | 'voc'
  | 'folders'
  | 'labelme'
  /** 회전 박스(검출): DOTA 텍스트(꼭짓점 4개), 정규화한 꼭짓점 4개의 YOLO */
  | 'dota'
  | 'yolo_obb';
export type LabelExportFormat = 'coco' | 'yolo' | 'yolo_obb' | 'dota' | 'labelme';

export interface LabelImportOptions {
  format: LabelFormat;
  /** 참이면 가져온 이름표를 사람이 확인한 것으로 기록한다. 거짓이면 검토를 기다린다. */
  reviewed: boolean;
  /** 원래 이름 → 새 이름. 같은 새 이름이면 합치고, null이면 건너뛴다. */
  mapping: Record<string, string | null>;
  /**
   * 방향 있음 프로젝트의 DOTA·YOLO OBB: 첫 꼭짓점이 머리 쪽이라는 작성 규약을 확인했을 때만 참.
   * 점 순서만으로 머리를 정하지 않는다. 없으면 방향을 모름으로 가져온다.
   */
  firstCornerAtHead?: boolean;
}

export type LabelSource =
  | { kind: 'upload'; files: File[] }
  /** 서버에 등록된 입력 폴더의 이름 */
  | { kind: 'folder'; folder: string };

/** 아무것도 저장하지 않은 채 서버가 돌려주는 점검 결과 (dry run). 서버가 선언한 타입(생성) */
export type { LabelPreview };

export interface LabelImportResult {
  state: 'done' | 'failed' | 'stopped';
  added: number;
  skipped: { name: string; reason: string }[];
}

export interface LabelExportFile {
  blob: Blob;
  filename: string;
}

export interface ExchangeApi {
  previewLabels(
    projectId: string,
    source: LabelSource,
    options: LabelImportOptions,
    signal?: AbortSignal,
  ): Promise<LabelPreview>;
  /** 미리보기와 같은 자료·옵션으로 저장한다. onJob으로 받은 번호로 cancelLabelImport를 부를 수 있다. */
  importLabels(
    projectId: string,
    source: LabelSource,
    options: LabelImportOptions,
    previewToken: string,
    onJob: (jobId: string) => void,
    signal?: AbortSignal,
  ): Promise<LabelImportResult>;
  cancelLabelImport(projectId: string, jobId: string): Promise<void>;
  exportLabels(projectId: string, format: LabelExportFormat): Promise<LabelExportFile>;
}
