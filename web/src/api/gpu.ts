import type {
  AllowedFolder,
  FolderRegistry,
  GPUDevice,
  GPUInventory,
  GPUSettings,
  HomeProject,
  HomeSummary,
  QueueJob,
  QueueReservation,
  QueueReleaseResult,
  ServerQueue,
  RegisteredFolder,
  TrainingDeviceState,
} from './generated';

/** 서버 GPU 상태와 관리자 설정. 서버 계약: docs/rebuild/api-v2.md "GPU" (GET /server/gpus, PUT /server/gpus/settings). */
export type {
  AllowedFolder,
  FolderRegistry,
  GPUDevice,
  GPUInventory,
  GPUSettings,
  HomeProject,
  HomeSummary,
  QueueJob,
  QueueReservation,
  RegisteredFolder,
};

export interface HomeOverview {
  items: HomeProject[];
  /** 학습을 시작할 수 없게 하는 장치 문제. 문제가 없으면 null */
  trainingDevice: TrainingDeviceState | null;
  storageWarning?: HomeSummary['storageWarning'];
  /** 세는 동안 설정이 계속 바뀌어 요약에서 빠진 프로젝트. 이전 서버와 빠진 것이 없을 때는 없다 */
  uncounted?: HomeSummary['uncounted'];
  /** 시작하지 못했거나 읽을 수 없는 프로젝트와 읽을 수 없는 검사가 있는 프로젝트. 이전 서버에는 없다 */
  stoppedProjects?: HomeSummary['stoppedProjects'];
}

/** 학습 작업이 대기하는 이유 (서버가 대기 중인 작업의 waitReason으로 준다) */
export type WaitReason =
  | 'uncertain_reservation'
  | 'no_free_gpu'
  | 'insufficient_gpu_memory'
  | 'gpu_concurrency_limit'
  | 'gpu_inventory_unavailable';

export interface GpuApi {
  getGpus(): Promise<GPUInventory>;
  /** 관리자 전용. 서버의 모든 프로젝트에 걸친 학습 작업(실행 중·대기 중)과 대기 이유·순번 */
  getServerQueue(): Promise<Pick<ServerQueue, 'items' | 'unconfirmedReservations'>>;
  releaseReservation(item: QueueReservation, reason: string): Promise<QueueReleaseResult>;
  /** 관리자 전용. allowedGpuIndices가 null이면 보이는 장치를 모두 쓰고, 빈 목록이면 GPU 접수를 멈춘다. */
  setGpuSettings(settings: GPUSettings, previous?: GPUSettings): Promise<GPUSettings>;
  /** 관리자 전용. 검사·감시에 쓰는 서버 등록 폴더와 등록할 수 있는 경로의 뿌리 (docs/rebuild/api-v2.md "서버 폴더 등록") */
  listServerFolders(): Promise<FolderRegistry>;
  /**
   * 관리자 전용. 서버가 읽을 수 있는 경로를 다시 시작 없이 추가한다. 로그인한 관리자는 비밀번호를 다시 보낸다.
   * 서버가 심볼릭 링크를 실제 경로로 바꿔 저장하므로 응답의 path가 입력과 다를 수 있다.
   */
  addAllowedFolder(body: {
    path: string;
    password: string;
    orderRevision: string;
    pendingId?: string;
  }): Promise<AllowedFolder>;
  /** 관리자 전용. 그 경로를 쓰는 등록 폴더나 실행 중인 검사가 있으면 AllowedFolderInUse로 거절된다. */
  removeAllowedFolder(id: string): Promise<void>;
  /** 관리자 전용. 입력(필수)·출력(선택)은 서버의 절대 경로다. 서버가 경로를 열어 확인한다. */
  addServerFolder(body: {
    name: string;
    input: string;
    output?: string | null;
    outputName?: string | null;
  }): Promise<RegisteredFolder>;
  /** 관리자 전용. 실시간 검사가 쓰는 중이면 409 folder_in_use */
  renameServerFolder(
    id: string,
    name: string,
    outputName?: string | null,
    revision?: string | null,
  ): Promise<RegisteredFolder>;
  /** 관리자 전용. 판정별 복사 폴더의 경로에 연결된 것이 등록한 폴더라고 확인한다. 서버가 폴더에 확인 파일을 넣는다. */
  confirmServerFolder(
    id: string,
    revision?: string | null,
    directory?: string,
  ): Promise<RegisteredFolder>;
  /** 관리자 전용. 등록만 해제하고 실제 폴더와 파일은 그대로 둔다. */
  removeServerFolder(id: string, revision?: string | null): Promise<void>;
  /**
   * 관리자 전용. 합격 폴더에 사본이 남은 등록을, 비밀번호와 처리 내용을 적어 해제한다.
   * 그 사이 목록이 바뀌었으면 새 목록이 든 WithdrawnCopiesRemain으로 거절된다.
   */
  releaseServerFolder(
    id: string,
    body: { password: string; statement: string; copies: string },
    revision?: string | null,
  ): Promise<void>;
  /**
   * 첫 화면 요약 (프로젝트마다 단계·다음 할 일·남은 재검)과, 설정된 GPU를 쓸 수 없을 때의 학습 장치 상태.
   * 서버가 주지 않으면 없다.
   */
  getHome?(signal?: AbortSignal): Promise<HomeOverview>;
}
