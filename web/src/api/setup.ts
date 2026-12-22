import type {
  AdminSummary,
  BackupOverview,
  BackupRecord,
  PendingUpload,
  PretrainedFile,
  PretrainedFiles,
  UpgradeComparisons,
} from './generated';

/**
 * 관리자 설정: 검출·분할의 승인된 사전 학습 파일(올리기·서버 경로 등록), 관리 요약, 백업 기록.
 * 서버 계약: GET /server/pretrained, POST /server/pretrained/{recipe}/uploads,
 * PUT /server/pretrained/uploads/{id}?offset=, POST …/complete, POST /server/pretrained/{recipe}/approval,
 * GET /server/admin-summary, GET /server/backups, GET /server/upgrade-comparisons,
 * POST /server/upgrade-comparisons/{id}/approval, PUT /projects/{id}/upgrade-reference.
 */
export type {
  AdminSummary,
  BackupOverview,
  BackupRecord,
  PendingUpload,
  PretrainedFile,
  PretrainedFiles,
  UpgradeComparisons,
};

export type PretrainedRecipe = 'yolox_tiny' | 'segnext_t';

export interface UploadProgress {
  receivedBytes: number;
  sizeBytes: number;
}

export interface SetupApi {
  /** 누구나 읽는다. 관리자가 아니면 설치 폴더·업로드·승인 근거는 비어 온다. */
  getPretrainedFiles(): Promise<PretrainedFiles>;
  /**
   * 관리자 전용. 파일을 조각으로 올린다. 같은 레시피의 끝나지 않은 업로드가 같은 이름·크기이면 이어서 올린다.
   * 끝까지 받으면 멈추고, 승인은 completePretrainedUpload로 따로 한다(라이선스 검토 기록이 필요하다).
   */
  uploadPretrained(
    recipe: string,
    file: File,
    onProgress: (p: UploadProgress) => void,
    signal?: AbortSignal,
  ): Promise<PendingUpload>;
  /** 관리자 전용. 서버가 전체 SHA-256을 다시 계산해 승인 대상과 같을 때만 설치하고 승인 기록을 남긴다. */
  completePretrainedUpload(uploadId: string, licenceNote: string): Promise<PretrainedFiles>;
  cancelPretrainedUpload(uploadId: string): Promise<void>;
  /** 관리자 전용. 설치 폴더에 직접 복사한 파일을 전체 해시로 확인하고 승인 기록을 남긴다. */
  approveInstalledPretrained(recipe: string, licenceNote: string): Promise<PretrainedFiles>;
  getAdminSummary(alertOffset?: number): Promise<AdminSummary>;
  getBackups(): Promise<BackupOverview>;
  /** 관리자 전용. 업그레이드 전후 판정 대조 보고서, 대조에 쓸 기준 자료, 되돌리기용 사본. */
  getUpgradeComparisons(): Promise<UpgradeComparisons>;
  /** 관리자 전용. 전환을 막은 보고서의 항목만 승인한다. 비밀번호를 다시 확인한다. */
  approveUpgradeComparison(
    reportId: string,
    reason: string,
    password: string,
  ): Promise<UpgradeComparisons>;
  /** 관리자 전용. runId가 null이면 최근 판정한 사진으로 되돌린다. */
  setUpgradeReference(projectId: string, runId: string | null): Promise<UpgradeComparisons>;
}
