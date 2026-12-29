import type {
  Assignable,
  DataSnapshot,
  DataSnapshotBody,
  ExcludedPage,
  ExcludedPhoto,
  PersonCount,
  PhotoAssigned,
  PhotoFacets,
  PhotoFilter,
  PhotoInfoChange,
  PhotoInfoChanged,
  PhotoInfoCsvResult,
  PhotoSelection,
  PhotoSelectionSummary,
  PhotosRestored,
} from './generated';
import type { Photo } from './types';

/**
 * 자료 정리: 사진 이름 검색, 태그, 촬영 정보(LOT·카메라·촬영 일시) 필터, 이름 붙인 저장한 시점.
 * 서버 계약: backend/api/v2/photo_tags.py. 정리는 학습·평가·판정에 쓰이지 않는다.
 */

export type {
  Assignable,
  DataSnapshot,
  DataSnapshotBody,
  ExcludedPage,
  ExcludedPhoto,
  PersonCount,
  PhotoAssigned,
  PhotoFacets,
  PhotoFilter,
  PhotoInfoChange,
  PhotoInfoChanged,
  PhotoInfoCsvResult,
  PhotoSelection,
  PhotoSelectionSummary,
  PhotosRestored,
};

/**
 * 칸 방식(분류·양품 기준)에서 조건에 맞는 사진의 칸별 수. 열쇠는 서버가 아는 이름표(이름 또는 역할, 가짜 어댑터는
 * 이름표 id)이고 이름표 없음은 ''이다. 화면의 칸으로는 domain/organize의 binOf로 바꾼다 (PhotoMatch.labelOf와 같다).
 */
export interface BinCounts {
  total: number;
  matched: number;
  selectionRevision?: string;
  bins: Record<string, number>;
}

/** 조건에 맞는 사진. ids는 사진 목록 순서이고, labelOf는 서버가 아는 이름표(분류·양품 기준)다. */
export interface PhotoMatch {
  /** 프로젝트의 전체 사진 수 */
  total: number;
  matched: number;
  /** 사진 수가 같아도 대상이 달라지면 바뀐다. 값이 없는 이전 서버에서는 조건 일괄 작업을 열지 않는다. */
  selectionRevision?: string;
  ids: string[];
  /** 사진 id → 이름표 이름 또는 역할(good·defect). 없으면 null */
  labelOf: Record<string, string | null>;
  /** 칸 방식(분류·양품 기준)일 때 맞는 사진 모두의 화면 모양. 검출·분할은 빈 객체다. */
  photos: Record<string, Photo>;
}

export interface OrganizeApi {
  facets(projectId: string): Promise<PhotoFacets>;
  /** withPhotos면 맞는 사진 모두의 화면 모양을 이어 받는다 (분류 칸). */
  search(
    projectId: string,
    filter: PhotoFilter,
    options: { withPhotos: boolean; signal?: AbortSignal },
  ): Promise<PhotoMatch>;
  /** 칸 방식: 칸마다 맞는 사진 수만 센다 (사진은 칸마다 binPhotos로 앞에서부터 받는다). */
  countBins(projectId: string, filter: PhotoFilter): Promise<BinCounts>;
  /** 칸 하나에서 조건에 맞는 사진을 앞에서부터 count장까지 */
  binPhotos(projectId: string, filter: PhotoFilter, bin: string, count: number): Promise<Photo[]>;
  /** 칸 하나에서 조건에 맞는 사진 번호 모두 (칸 전체 선택) */
  binIds(projectId: string, filter: PhotoFilter, bin: string): Promise<string[]>;
  summary(
    projectId: string,
    selection: PhotoSelection,
    proposed?: Record<string, string | null>,
  ): Promise<PhotoSelectionSummary>;
  applyInfo(projectId: string, change: PhotoInfoChange): Promise<PhotoInfoChanged>;
  /** apply가 거짓이면 미리 보기만 한다. */
  importInfoCsv(
    projectId: string,
    file: File,
    apply: boolean,
    previewToken?: string,
  ): Promise<PhotoInfoCsvResult>;
  listSnapshots(projectId: string): Promise<DataSnapshot[]>;
  /** 지금 사진과의 차이(diff)를 함께 준다 */
  snapshot(projectId: string, snapshotId: string): Promise<DataSnapshot>;
  createSnapshot(projectId: string, body: DataSnapshotBody): Promise<DataSnapshot>;
  deleteSnapshot(projectId: string, snapshotId: string): Promise<void>;
  exportSnapshot(projectId: string, snapshotId: string): Promise<{ blob: Blob; filename: string }>;
  /** 사진을 맡길 수 있는 사람 (팀 서버만). 단일 사용자 설치는 null */
  people(projectId: string): Promise<Assignable[] | null>;
  /** 고른 사진(또는 조건에 맞는 사진)을 한 사람에게 맡기거나(person) 맡김을 푼다(null). 이전 맡김을 돌려준다. */
  assign(
    projectId: string,
    selection: PhotoSelection,
    person: string | null,
    prepareUndo?: boolean,
    expectedAssigned?: number,
  ): Promise<PhotoAssigned>;
  /** 다른 담당자가 바꾼 사진이 있으면 전체 되돌리기를 중단한다. */
  undoAssignment(projectId: string, undoRevision: string): Promise<PhotoAssigned>;
  /** 사진을 제외한다 (학습·평가·수에서 빠지고, 되돌릴 수 있다). */
  exclude(
    projectId: string,
    selection: PhotoSelection,
  ): Promise<{ excluded: string[]; revisions: Record<string, number> }>;
  restore(
    projectId: string,
    ids: string[],
    revisions?: Record<string, number>,
  ): Promise<PhotosRestored>;
  listExcluded(projectId: string, cursor: string | null): Promise<ExcludedPage>;
  /** 제외한 사진을 영구 삭제한다 (되돌릴 수 없다). */
  purgeExcluded(
    projectId: string,
    ids: string[],
    revisions?: Record<string, number>,
  ): Promise<{ deleted: string[] }>;
}
