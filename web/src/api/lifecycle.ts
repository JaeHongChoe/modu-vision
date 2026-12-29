import type {
  PhotoReindex,
  PhotoReindexPreview,
  PhotoVerification,
  TransferProgress,
  ArchivedInspection,
  DeletedModel,
  DiskReport,
  ServerDiskReport,
  Operations,
  ReportStatus,
  RejectHolds,
  RemovalSummary,
} from './generated';

/** 모델·검사 보관과 디스크, 보고서. 서버 계약: docs/rebuild/api-v2.md "모델·검사 보관과 디스크", "모델 결과·현장 검사 보고서". */

/** 서버가 선언한 응답 타입(생성). 화면의 타입이 달라지면 contract.test-d.ts가 실패한다. */
export type { DeletedModel, DiskReport };

export type Retention = Operations['PUT /api/v2/projects/{project_id}/retention']['body'];
/** GET의 응답: 보관 정책과, 기존 사진 원본을 보관 저장소로 옮기는 백그라운드 진행 (관리자) */
export type RetentionStatus = Retention & { originalTransfer?: TransferProgress };
export type { PhotoReindex, PhotoReindexPreview, PhotoVerification, TransferProgress };

export type InspectionArchive = ArchivedInspection;

export type ReportJob = ReportStatus;
export type ReportState = ReportStatus['state'];
export type ReportFormat = 'html' | 'xlsx' | 'csv';

export type ReportTarget =
  | { kind: 'model'; modelId: string }
  | { kind: 'inspection'; runId: string }
  | { kind: 'evaluation'; sheetId: string };

export const isActiveReport = (s: ReportState): boolean => s === 'accepted' || s === 'running';

export interface LifecycleApi {
  removalSummary?(projectId: string): Promise<RemovalSummary>;
  removalHolds(projectId: string, run?: string): Promise<RejectHolds | null>;
  /** 관리자 전용. 사용 중·진행 중·보관 전 검사가 참조하면 ApiError('model_active' | 'model_job_active' | 'model_inspection_reference') */
  deleteModel(
    projectId: string,
    modelId: string,
    cleanupOf?: string,
    seen?: { name: string | null; note: string | null },
  ): Promise<DeletedModel>;
  getInspectionArchive(projectId: string, runId: string): Promise<InspectionArchive>;
  archiveInspection(projectId: string, runId: string): Promise<InspectionArchive>;
  deleteInspection(
    projectId: string,
    runId: string,
    cleanupOf?: string,
    expectedReviewCount?: number,
  ): Promise<InspectionArchive>;
  getProjectDisk(projectId: string): Promise<DiskReport>;
  /** 관리자 전용 */
  getServerDisk(): Promise<ServerDiskReport>;
  getRetention(projectId: string): Promise<RetentionStatus>;
  setRetention(
    projectId: string,
    retention: Retention,
    previous?: number | null,
  ): Promise<Retention>;
  /** 관리자: 사진 폴더와 색인이 같은지 확인한다 (파일을 바꾸지 않는다) */
  verifyPhotos(projectId: string): Promise<PhotoVerification>;
  /** 관리자에게만 변경 수량과 대조 값을 보낸다. */
  previewPhotoReindex(projectId: string): Promise<PhotoReindexPreview>;
  /** 확인한 사진과 색인이 그대로일 때만 다시 만든다. 바뀐 사진은 새 번호를 받는다. */
  reindexPhotos(projectId: string, revision: string): Promise<PhotoReindex>;
}

export interface ReportsApi {
  startReport(projectId: string, target: ReportTarget): Promise<ReportJob>;
  getReport(projectId: string, jobId: string): Promise<ReportJob>;
  downloadReport(
    projectId: string,
    jobId: string,
    format: ReportFormat,
  ): Promise<{ blob: Blob; filename: string }>;
}
