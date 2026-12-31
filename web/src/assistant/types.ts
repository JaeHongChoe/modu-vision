import type { SuspensionReason } from '../api/anomaly';
import type { AssistantSettingsView, PendingFiles, PendingTranscript } from '../api/generated';

/**
 * 도우미 서버(/api/v2/assistant)의 계약. 서버의 backend/assistant/{api,runtime}.py 가 기준이다.
 * 화면은 이 타입과 AssistantApi 인터페이스만 안다 (구현은 http.ts, fake.ts).
 */

export type RunState =
  | 'running'
  | 'question'
  | 'approval'
  | 'files'
  | 'done'
  | 'budget'
  | 'cancelled'
  | 'failed'
  | 'interrupted';

export const ACTIVE_STATES: readonly RunState[] = ['running', 'question', 'approval', 'files'];
export const isActive = (s: RunState | undefined): boolean =>
  s !== undefined && ACTIVE_STATES.includes(s);

export type EventType =
  | 'plan'
  | 'call'
  | 'result'
  | 'progress'
  | 'question'
  | 'approval'
  | 'files'
  | 'attached'
  | 'answer'
  | 'decision'
  | 'final'
  | 'error';

/** 서버가 돌려주는 사건. type과 text 외의 필드는 사건 종류마다 다르다. */
export interface ServerEvent {
  type: EventType;
  text: string;
  /** call·result: 호출한 HTTP 작업의 operationId (`이름_api_v2_경로_메서드`) */
  operationId?: string;
  /** 서버가 제공한 작업 목록의 한국어 제목 */
  operationTitle?: string;
  /** call·result: 인자 이름 목록 (값은 서버가 넘기지 않는다) */
  fields?: string[];
  /** 실행을 시작할 때는 미확인이다. 공급자가 보낸 0과 구별한다. */
  usage?: number | null;
  usageSource?: 'reported' | 'estimated' | 'missing' | 'legacy';
  /** result: 서버가 걸러 준 결과. 실패한 호출에는 없고 status만 있다. */
  result?: Record<string, unknown>;
  /** result(실패)·error: HTTP 상태, 공급자 오류 등 알 수 없으면 null */
  status?: number | null;
  /** question·approval·files */
  requestId?: string;
  /** files: 서버가 요청한 첨부 용도는 알려진 값인지 확인한 뒤 사용한다. */
  purpose?: string;
  /** attached: 사용자가 첨부한 묶음 수 */
  count?: number;
  /** error: 사람이 직접 처리할 화면. 서버가 보낸 값은 ownPage.ts에서 확인한 뒤에만 쓴다. */
  place?: unknown;
  /** progress: 같은 작업의 진행을 한 줄로 갱신하는 키 (작업 ID) */
  progressId?: string;
  /** result: 별칭(label_…)·사진 ID → 화면에 보일 실제 이름 */
  displayNames?: Record<string, string>;
  /** Server-declared tool and decision for approval events. */
  tool?: string;
  approved?: boolean;
  /** 도우미에게 반환하지 않고, 승인할 사람이 실제 요청과 비교할 수 있는 값. */
  writeValues?: unknown;
  /** 첨부한 창에서 이번 승인에만 표시한다. 과거 사건이나 도우미 입력에 넣지 않는다. */
  pendingFiles?: PendingFiles | null;
  /** 확정 요청을 받은 창에서만 보이며 승인·거절 뒤에는 남기지 않는다. */
  pendingTranscript?: PendingTranscript | null;
  /** approval */
  target?: {
    project_id?: string;
    projectName?: string;
    reindex?: unknown;
    removal?: unknown;
    projectCreatedAt?: string | null;
    classChange?: unknown;
    drawing?: unknown;
    cardPhotos?: unknown;
    destinationNormal?: boolean;
    writeChange?: unknown;
    modelLines?: string[];
    comparisonSplit?: 'test' | 'val';
    groupKey?: string | null;
    previousProject?: Record<string, unknown>;
    fieldSettings?: Record<string, unknown>;
    previousSettings?: Record<string, unknown>;
    requestedSettings?: Record<string, unknown>;
    nextSettings?: Record<string, unknown>;
    expectedSettings?: Record<string, unknown>;
    defaultedThresholds?: string[];
    otherSamplePercent?: number;
    waitingChecks?: unknown;
    checkChange?: unknown;
    sampleScope?: 'anomaly' | 'sorting' | 'inspection' | 'stored';
    name?: string;
    variant?: string | null;
    directionEnabled?: boolean;
    reviewThreshold?: number | null;
    defaultReviewThreshold?: number | null;
    targetReviewShare?: number | null;
    missRateTarget?: number | null;
    photo_id?: string;
    photoNames?: Record<string, string>;
    job_id?: string;
    job?: unknown;
    model_id?: string;
    trial?: boolean;
    inspectionPhotoCount?: number;
    folder?: string;
    inputRevision?: string;
    outputRevision?: string;
    outputName?: string;
    bundleId?: string;
    publication?: 'settled' | 'rename' | 'marker';
    quietSeconds?: number;
    maxAttempts?: number;
    temporaryPattern?: string;
    expectedIntervalSeconds?: number;
    defaultIntervalSeconds?: number;
    copyTo?: string;
    inspection?: Record<string, unknown>;
    applying?: boolean;
    labelPreview?: unknown;
    reviewed?: boolean;
    mapping?: Record<string, string | null>;
    firstCornerAtHead?: boolean;
    format?: string;
    enabled?: boolean;
    reason?: SuspensionReason;
    threshold?: number;
    label?: string;
    normalLabel?: string | null;
    ids?: string[];
    jid?: string;
    pid?: number;
    index?: number;
    decision_id?: string;
    review?: Record<string, unknown>;
    recordDigest?: string | null;
    policyRevision?: string | null;
    decision?: string;
    verdict?: string | null;
    override?: boolean;
    closureReason?: string | null;
    evidenceHash?: string;
    kid?: string;
    lineKey?: { name: string | null; monitor: boolean; revoked: boolean };
    revision?: number | null;
    transcriptRegions?: number;
    replacesTranscript?: boolean;
    mode?: 'team' | 'assigned';
    previousMode?: 'team' | 'assigned';
    previousDefaultRole?: string;
    defaultRole?: string | null;
    nextDefaultRole?: string;
    affectedDefaultUsers?: string[];
    losingAccess?: string[];
    username?: string;
    userId?: string;
    role?: string | null;
    ownerAssignment?: boolean;
    scope?: string;
    allowedGpuIndices?: number[] | null;
    maxConcurrentJobs?: number;
    current?: { allowedGpuIndices?: number[] | null; maxConcurrentJobs?: number };
    previousRole?: string | null;
    nextRole?: string | null;
    losingUsers?: string[];
    gainingUsers?: string[];
    url?: string | null;
    previousUrl?: string | null;
    pendingCount?: number;
    failedCount?: number;
    decisionId?: string;
    item?: string;
    action?: string;
    /** 확인할 일의 항목: 사진, 목록, 지금 맡은 사람과 전문가에게 물은 질문 (review_preview.py) */
    reviewItem?: unknown;
  };
  projectPhotoCount?: number | null;
  projectModelCount?: number | null;
  recoverable?: boolean | null;
  loss?: string | null;
  digest?: string;
  answer?: string;
  /** 완료 문구와 별도로 서버에서 확인한 요청 범위. requested도 작업 완료를 뜻하지 않는다. */
  replyKind?: 'read_only' | 'requested' | 'unconfirmed';
  /** final: 도구 호출을 지원하지 않는 사내 설치 모델이 도구 없이 만든 답 */
  toolless?: boolean;
  /** result·error: 실패 원인이나 처리 결과가 확인되지 않았음을 나타내는 코드 */
  reason?: string;
}

export interface RemovalReceipt {
  secondChecks?: number | null;
  undecided?: number | null;
  undeliveredCorrections?: number | null;
  correctionMessage?: string;
  correctionIds?: string[];
  unverifiedDecisionIds?: string[];
  project: string;
  complete: boolean;
}

export interface EventsPage {
  /** 실행을 시작할 때 서버가 선택한 연결. 종료된 기록에는 보내지 않는다. */
  connection?: string;
  project: string | null;
  state: RunState;
  message: string;
  events: ServerEvent[];
  pendingFiles?: PendingFiles | null;
  pendingTranscript?: PendingTranscript | null;
  /** 질문을 기다리는 동안에만 온다: 실제 이름표 → 도우미에게 보이는 별칭 */
  labelChoices: Record<string, string>;
  cursor: number;
}

export interface RunSummary {
  id: string;
  project: string | null;
  state: RunState;
  preview?: string | null;
  projectName?: string | null;
  startedAt?: number | null;
}

export interface AssistantSettings extends AssistantSettingsView {
  /** 화면에서 확인한 저장 상태. 사내 모델이나 회사 키를 교체해도 바뀐다. */
  revision?: string;
  /** 개인 구독은 각 사용자의 연결이며 관리자가 설정하는 공급자가 아니다. */
  provider: Provider;
}

export type Provider = 'openai' | 'local';

export interface SettingsInput {
  revision?: string;
  /** 비워 두면 저장된 키를 그대로 둔다. 서버는 키를 다시 돌려주지 않는다. */
  key?: string;
  model: string;
  allow_filenames: boolean;
  steps: number;
  tokens: number;
  seconds: number;
  provider: Provider;
  local_url: string | null;
  local_model: string | null;
  /** 비워 두면 저장된 키를 그대로 둔다 */
  local_key?: string;
  /** 현재 설정의 키를 새 주소로 보내는 데 동의한 이번 저장에만 사용한다. */
  reuse_local_key?: boolean;
  local_ca: string | null;
}

/** GET /assistant/status: 로그인한 누구나 도우미를 쓸 수 있는지 미리 안다. */
export interface AssistantStatus {
  /** 주소·계정을 노출하지 않고 화면에서 확인한 연결과 실제 전송처를 대조한다. */
  connection?: string;
  filenamesAllowed?: boolean;
  configured: boolean;
  provider: 'openai' | 'subscription' | 'local' | null;
  model: string | null;
  /** 사내 설치 모델만: 마지막 연결 시험의 도구 호출 지원 여부 */
  toolCalling?: boolean | null;
}

/** POST /assistant/settings/test: 공급자가 실제로 보낸 짧은 답 */
export interface ConnectionTestResult {
  revision?: string;
  provider: string;
  model: string;
  answer: string;
  tokens: number | null;
  tokensEstimated?: boolean;
  /** 사내 설치 모델만 */
  toolCalling?: boolean | null;
  models?: string[] | null;
  /** 표시할 수 있는 모델이 50개를 넘는 경우, 선택 가능한 이름의 총수 */
  modelsTotal?: number | null;
}

export interface UsageRow {
  runs: number;
  tokens: number;
  /** 세 수는 서로 겹치지 않는다. 나머지는 공급자가 직접 보낸 사용량이 있는 실행이다. */
  missingRuns?: number;
  estimatedRuns?: number;
  legacyRuns?: number;
}
/** GET /assistant/usage: 관리자는 전체, 구성원은 자신의 실행 */
export interface AssistantUsage {
  byUser: (UsageRow & { user: string })[];
  byProject: (UsageRow & { project: string | null })[];
  items: (UsageRow & { user: string; project: string | null })[];
}

export const UPLOAD_PURPOSES = [
  'import_photos',
  'import_labels',
  'inspect_uploaded',
  'predict',
  'crop',
] as const;
export type UploadPurpose = (typeof UPLOAD_PURPOSES)[number];
export function requestedPurpose(event: ServerEvent): UploadPurpose | null {
  if (!event.requestId?.trim()) return null;
  return UPLOAD_PURPOSES.find((p) => p === event.purpose) ?? null;
}

export interface UploadInput {
  purpose: UploadPurpose;
  project?: string | undefined;
  /** 가져오기에 상대경로를 함께 보낸다. 묶음 검사는 파일명만, 판정과 축 정렬은 한 장만 보낸다. */
  files: { file: File; path: string }[];
  onProgress?: (loaded: number, total: number) => void;
  signal?: AbortSignal;
}

export interface AssistantApi {
  /** 이 구현이 알려 주는 사용자 역할. 서버 로그인이 있으면 화면은 로그인 정보를 우선한다. */
  readonly demoAdministrator?: boolean;
  listRuns(project?: string, page?: { offset: number; limit: number }): Promise<RunSummary[]>;
  startRun(input: {
    message: string;
    project?: string | undefined;
    handles: string[];
    expectedConnection?: string;
  }): Promise<{
    id: string;
  }>;
  /** after 이후의 사건 한 쪽(최대 250개) */
  events(runId: string, after: number): Promise<EventsPage>;
  answer(runId: string, requestId: string, answer: string): Promise<void>;
  approve(
    runId: string,
    requestId: string,
    approve: boolean,
    visibleMs?: number,
  ): Promise<void | RemovalReceipt>;
  /** files 사건에 답한다: 올린 사진의 핸들을 실행에 붙이면 실행이 이어진다. */
  attachFiles(runId: string, requestId: string, handles: string[]): Promise<void>;
  cancel(runId: string): Promise<void>;
  upload(input: UploadInput): Promise<string>;
  getSettings(): Promise<AssistantSettings>;
  saveSettings(input: SettingsInput): Promise<string | void>;
  /** 저장된 사내 설치 모델의 키를 지운다 (관리자 전용) */
  removeLocalKey(revision?: string): Promise<string | void>;
  status(): Promise<AssistantStatus>;
  /** 관리자 전용. 키가 없으면 ApiError http-503, 공급자 오류는 http-502 */
  testConnection(revision?: string): Promise<ConnectionTestResult>;
  usage(): Promise<AssistantUsage>;
}

/** 서버가 도구 이름으로 쓰는 이름들 (backend/assistant/runtime.py TITLES) */
export type ToolName =
  | 'list_projects'
  | 'create_project'
  | 'get_project'
  | 'patch_project'
  | 'delete_project'
  | 'import_photos'
  | 'list_photos'
  | 'photo_thumbnail'
  | 'patch_photo'
  | 'bulk_move'
  | 'delete_photo'
  | 'delete_photos'
  | 'create_label'
  | 'rename_label'
  | 'delete_label'
  | 'start_training'
  | 'get_job'
  | 'cancel_job'
  | 'model_results'
  | 'predict'
  | 'put_annotation'
  | 'detection_original'
  | 'put_mask'
  | 'get_mask'
  | 'mask_overlay'
  | 'inspection_folders'
  | 'inspect_uploaded'
  | 'inspect_folder'
  | 'list_inspections'
  | 'inspection_status'
  | 'cancel_inspection'
  | 'start_watch'
  | 'watch_control'
  | 'archive_inspection'
  | 'delete_inspection'
  | 'inspection_results'
  | 'inspection_image'
  | 'review_inspection'
  | 'review_region'
  | 'confirm_line'
  | 'inspection_csv'
  | 'copy_inspection'
  | 'download_model_package'
  | 'training_preflight'
  | 'candidate_training_estimate'
  | 'describe_model'
  | 'undo_inspection'
  | 'mask_labelme';
