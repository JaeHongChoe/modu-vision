import type {
  FolderRegistry,
  GPUDevice,
  GPUInventory,
  GPUSettings,
  HomeProject,
  HomeSummary,
  QueueJob,
  RegisteredFolder,
} from './generated';

/** 서버 GPU 상태와 관리자 설정. 서버 계약: docs/rebuild/api-v2.md "GPU" (GET /server/gpus, PUT /server/gpus/settings). */
export type {
  FolderRegistry,
  GPUDevice,
  GPUInventory,
  GPUSettings,
  HomeProject,
  HomeSummary,
  QueueJob,
  RegisteredFolder,
};

/** 학습 작업이 대기하는 이유 (서버가 대기 중인 작업의 waitReason으로 준다) */
export type WaitReason =
  'no_free_gpu' | 'insufficient_gpu_memory' | 'gpu_concurrency_limit' | 'gpu_inventory_unavailable';

export interface GpuApi {
  getGpus(): Promise<GPUInventory>;
  /** 관리자 전용. 서버의 모든 프로젝트에 걸친 학습 작업(실행 중·대기 중)과 대기 이유·순번 */
  getServerQueue(): Promise<QueueJob[]>;
  /** 관리자 전용. allowedGpuIndices가 null이면 보이는 장치를 모두 쓰고, 빈 목록이면 GPU 접수를 멈춘다. */
  setGpuSettings(settings: GPUSettings): Promise<GPUSettings>;
  /** 관리자 전용. 검사·감시에 쓰는 서버 등록 폴더와 등록할 수 있는 경로의 뿌리 (docs/rebuild/api-v2.md "서버 폴더 등록") */
  listServerFolders(): Promise<FolderRegistry>;
  /** 관리자 전용. 입력(필수)·출력(선택)은 서버의 절대 경로다. 서버가 경로를 열어 확인한다. */
  addServerFolder(body: {
    name: string;
    input: string;
    output?: string | null;
  }): Promise<RegisteredFolder>;
  /** 관리자 전용. 실시간 검사가 쓰는 중이면 409 folder_in_use */
  renameServerFolder(id: string, name: string): Promise<RegisteredFolder>;
  /** 관리자 전용. 등록만 해제하고 실제 폴더와 파일은 그대로 둔다. */
  removeServerFolder(id: string): Promise<void>;
  /** 첫 화면 요약 (프로젝트마다 단계·다음 할 일·남은 재검). 서버가 주지 않으면 없다. */
  getHome?(): Promise<HomeProject[]>;
}
