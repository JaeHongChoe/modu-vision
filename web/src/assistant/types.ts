import type { SuspensionReason } from '../api/anomaly';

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
  /** call·result: 인자 이름 목록 (값은 서버가 넘기지 않는다) */
  fields?: string[];
  /** 지금까지 쓴 토큰 */
  usage?: number;
  /** result: 서버가 걸러 준 결과. 실패한 호출에는 없고 status만 있다. */
  result?: Record<string, unknown>;
  /** result(실패)·error: HTTP 상태, 공급자 오류 등 알 수 없으면 null */
  status?: number | null;
  /** question·approval·files */
  requestId?: string;
  /** files: 도우미가 요청한 사진의 쓰임 */
  purpose?: 'import_photos' | 'predict';
  /** attached: 사용자가 첨부한 묶음 수 */
  count?: number;
  /** progress: 같은 작업의 진행을 한 줄로 갱신하는 키 (작업 ID) */
  progressId?: string;
  /** result: 별칭(label_…)·사진 ID → 화면에 보일 실제 이름 */
  displayNames?: Record<string, string>;
  /** Server-declared tool and decision for approval events. */
  tool?: string;
  approved?: boolean;
  /** approval */
  target?: {
    project_id?: string;
    projectName?: string;
    photo_id?: string;
    job_id?: string;
    model_id?: string;
    enabled?: boolean;
    reason?: SuspensionReason;
    threshold?: number;
    label?: string;
    normalLabel?: string | null;
    ids?: string[];
    jid?: string;
    kid?: string;
    revision?: number;
    mode?: 'team' | 'assigned';
    username?: string;
    previousRole?: string | null;
    nextRole?: string | null;
    losingUsers?: string[];
    gainingUsers?: string[];
    url?: string | null;
    previousUrl?: string | null;
    decisionId?: string;
    item?: string;
    action?: string;
  };
  projectPhotoCount?: number | null;
  projectModelCount?: number | null;
  recoverable?: boolean | null;
  digest?: string;
  answer?: string;
}

export interface EventsPage {
  project: string | null;
  state: RunState;
  message: string;
  events: ServerEvent[];
  /** 질문을 기다리는 동안에만 온다: 실제 이름표 → 도우미에게 보이는 별칭 */
  labelChoices: Record<string, string>;
  cursor: number;
}

export interface RunSummary {
  id: string;
  project: string | null;
  state: RunState;
}

export interface AssistantSettings {
  model: string;
  allow_filenames: boolean;
  steps: number;
  tokens: number;
  seconds: number;
  configured: boolean;
  models: string[];
}

export interface SettingsInput {
  /** 비워 두면 저장된 키를 그대로 둔다. 서버는 키를 다시 돌려주지 않는다. */
  key?: string;
  model: string;
  allow_filenames: boolean;
  steps: number;
  tokens: number;
  seconds: number;
}

/** GET /assistant/status: 로그인한 누구나 도우미를 쓸 수 있는지 미리 안다. */
export interface AssistantStatus {
  configured: boolean;
  provider: 'openai' | 'subscription' | null;
  model: string | null;
}

/** POST /assistant/settings/test: 공급자가 실제로 보낸 짧은 답 */
export interface ConnectionTestResult {
  provider: string;
  model: string;
  answer: string;
  tokens: number | null;
}

export interface UsageRow {
  runs: number;
  tokens: number;
}
/** GET /assistant/usage: 관리자는 전체, 구성원은 자신의 실행 */
export interface AssistantUsage {
  byUser: (UsageRow & { user: string })[];
  byProject: (UsageRow & { project: string | null })[];
  items: (UsageRow & { user: string; project: string | null })[];
}

export interface UploadInput {
  purpose: 'import_photos' | 'predict';
  project?: string | undefined;
  /** import_photos: 상대경로가 붙은 파일 묶음 하나. predict: 파일 하나 */
  files: { file: File; path: string }[];
  onProgress?: (loaded: number, total: number) => void;
  signal?: AbortSignal;
}

export interface AssistantApi {
  /** 이 구현이 알려 주는 사용자 역할. 서버 로그인이 있으면 화면은 로그인 정보를 우선한다. */
  readonly demoAdministrator?: boolean;
  listRuns(project?: string): Promise<RunSummary[]>;
  startRun(input: { message: string; project?: string | undefined; handles: string[] }): Promise<{
    id: string;
  }>;
  /** after 이후의 사건 한 쪽(최대 250개) */
  events(runId: string, after: number): Promise<EventsPage>;
  answer(runId: string, requestId: string, answer: string): Promise<void>;
  approve(runId: string, requestId: string, approve: boolean): Promise<void>;
  /** files 사건에 답한다: 올린 사진의 핸들을 실행에 붙이면 실행이 이어진다. */
  attachFiles(runId: string, requestId: string, handles: string[]): Promise<void>;
  cancel(runId: string): Promise<void>;
  upload(input: UploadInput): Promise<string>;
  getSettings(): Promise<AssistantSettings>;
  saveSettings(input: SettingsInput): Promise<void>;
  status(): Promise<AssistantStatus>;
  /** 관리자 전용. 키가 없으면 ApiError http-503, 공급자 오류는 http-502 */
  testConnection(): Promise<ConnectionTestResult>;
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
  | 'inspection_results'
  | 'inspection_image'
  | 'review_inspection'
  | 'inspection_csv'
  | 'copy_inspection'
  | 'download_model_package'
  | 'training_preflight'
  | 'candidate_training_estimate'
  | 'describe_model'
  | 'undo_inspection'
  | 'mask_labelme';
