import type {
  AdminSummary,
  HeldWork,
  BackupControls,
  BackupOverview,
  BackupRecord,
  CopyReport,
  CopyReports,
  CopyRetention,
  PendingUpload,
  PretrainedFile,
  PretrainedFiles,
  UpgradeComparisons,
  UpgradeReadiness,
} from './generated';

/**
 * 관리자 설정: 검출·분할의 승인된 사전 학습 파일(올리기·서버 경로 등록), 관리 요약, 백업 기록.
 * 서버 계약: GET /server/pretrained, POST /server/pretrained/{recipe}/uploads,
 * PUT /server/pretrained/uploads/{id}?offset=, POST …/complete, POST /server/pretrained/{recipe}/approval,
 * GET /server/admin-summary, GET /server/backups, /server/backups/controls·start·keep·drill,
 * /server/copy-retention, GET /server/copy-reports, /server/upgrade-readiness, GET /server/upgrade-comparisons,
 * POST /server/upgrade-comparisons/{id}/approval, PUT /projects/{id}/upgrade-reference.
 */
export type {
  AdminSummary,
  HeldWork,
  BackupControls,
  BackupOverview,
  BackupRecord,
  CopyReport,
  CopyReports,
  CopyRetention,
  PendingUpload,
  PretrainedFile,
  PretrainedFiles,
  UpgradeComparisons,
  UpgradeReadiness,
};

export type PretrainedRecipe = 'yolox_tiny' | 'segnext_t';

export interface UploadProgress {
  receivedBytes: number;
  sizeBytes: number;
}

/** 이미 있는 출력 사본에 새 보관 기한을 적용할지에 대한 선택 */
/** 사본 삭제를 승인한 사람이 화면에서 본 폴더와 점검 */
export type SeenRemoval = { folderId: string; name: string; count: number; until: number };
export type SeenSetting = { value: number | null; source: 'environment' | 'saved' };

export type EarlierCopies =
  { includeEarlier: false } | { includeEarlier: true; earlierCopies: number; countedAt: string };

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
  /** 관리자 전용. 그 사람이 지금 맡고 있는 확인의 수와 모두 풀리는 시각. */
  getHeldWork(person: string): Promise<HeldWork>;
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
  setUpgradeReference(
    projectId: string,
    runId: string | null,
    expectedRunId?: string | null,
  ): Promise<UpgradeComparisons>;
  /** 아래는 모두 관리자 전용이며 비밀번호가 있는 요청은 서버가 본인 확인을 다시 한다. */
  getBackupControls(): Promise<BackupControls>;
  /** 예약 백업과 같은 작업을 시작한다. 응답한 뒤 서버가 멈춘다. */
  startBackup(password: string, acceptInterruption: boolean): Promise<BackupControls>;
  /** null이면 저장한 값을 지우고 서비스 환경 값을 쓴다. */
  setBackupKeep(
    password: string,
    count: number | null,
    seen?: SeenSetting,
  ): Promise<BackupControls>;
  startBackupDrill(password: string): Promise<BackupControls>;
  cancelBackupDrill(): Promise<BackupControls>;
  getCopyRetention(): Promise<CopyRetention>;
  /** `earlier`: 이미 있는 사본에도 적용할지. 적용하면 화면에서 확인한 사본 수와 센 시각을 함께 보낸다. */
  setCopyRetention(
    password: string,
    days: number | null,
    earlier: EarlierCopies,
    seen?: SeenSetting,
  ): Promise<CopyRetention>;
  getUpgradeReadiness(): Promise<UpgradeReadiness>;
  runUpgradeCheck(): Promise<UpgradeReadiness>;
  /** 관리자 전용. 출력 폴더마다 마지막 점검에서 지운 사본과 남긴 사본 */
  getCopyReports(): Promise<CopyReports>;
  /** 한 번에 지울 사본이 많아 멈춘 정리를 계속한다. `seen`: 화면에서 확인한 폴더와 점검 */
  confirmCopyRemoval(password: string, seen: SeenRemoval): Promise<CopyReports>;
}
