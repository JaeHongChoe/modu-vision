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
  expectedNormalLabel?: string;
  format: LabelFormat;
  /** 참이면 가져온 이름표를 사람이 확인한 것으로 기록한다. 거짓이면 검토를 기다린다. */
  reviewed: boolean;
  /** 표시가 비어 있는 기록까지 불량 없음으로 별도 확인했다. */
  reviewEmpty?: boolean;
  /** 화면은 중복을 제외하고, 기존 사진에 붙이거나 별도로 추가할 때 다시 미리본다. */
  duplicatePolicy?: 'skip' | 'attach' | 'add';
  /** 원래 이름 → 새 이름. 같은 새 이름이면 합치고, null이면 건너뛴다. */
  mapping: Record<string, string | null>;
  /**
   * 방향 있음 프로젝트의 DOTA·YOLO OBB: 첫 꼭짓점이 머리 쪽이라는 작성 규약을 확인했을 때만 참.
   * 점 순서만으로 머리를 정하지 않는다. 없으면 방향을 모름으로 가져온다.
   */
  firstCornerAtHead?: boolean;
  /** 기존 사진에 이미 있는 이름표를 파일의 것으로 바꾼다. 사람이 확인한 이름표는 replaceConfirmed까지 있어야 바꾼다. */
  replaceExisting?: boolean;
  replaceConfirmed?: boolean;
  /** 읽을 수 없는 줄이 있는 이름표 파일과 그 사진을 뺀다. */
  leaveOutFaulty?: boolean;
}

/** 등록 폴더 한 곳의 바로 아래: 종류로 쓸 하위 폴더가 몇 개인지. null이면 지금 읽을 수 없다. */
export interface LabelFolderInfo {
  name: string;
  subfolders: number | null;
  photos?: boolean;
  more?: boolean;
}

export type LabelSource =
  | { kind: 'upload'; files: File[] }
  /** 서버에 등록된 입력 폴더의 이름 */
  | { kind: 'folder'; folder: string; folderMark?: string | undefined };

/** 프로젝트 등록 전 서버 점검 결과. 미리보기용 원본은 임시 보관한다. 서버가 선언한 타입(생성) */
export type { LabelPreview };

export interface LabelImportResult {
  state: 'done' | 'failed' | 'stopped';
  added: number;
  skipped: { name: string; reason: string }[];
  /** 모델이 놓친 불량으로 기록된 사진과 같아 기록된 이름표나 표시로 받은 수 */
  recordedDefects?: number;
}

export interface LabelExportFile {
  blob: Blob;
  filename: string;
  /** 방향 정보가 있어 뺀 사진 수. 이름은 압축 파일 안의 '제외한 사진.txt'에 있다. */
  leftOut?: number;
}

export interface ExchangeApi {
  previewLabels(
    projectId: string,
    source: LabelSource,
    options: LabelImportOptions,
    signal?: AbortSignal,
  ): Promise<LabelPreview>;
  /** 분류에서 등록 폴더를 고르기 전에 하위 폴더가 있는지 알린다. */
  labelFolders(projectId: string): Promise<LabelFolderInfo[]>;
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
  exportLabels(
    projectId: string,
    format: LabelExportFormat,
    omitWorkerNames?: boolean,
  ): Promise<LabelExportFile>;
}
