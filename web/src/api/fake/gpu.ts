import { AllowedFolderInUse, ApiError } from '../types';
import { gpu } from '../../messages.line';
import { admin } from '../../messages.admin';
import {
  folderNameKey,
  folderNameProblem,
  folderDestination,
} from '../../domain/serverFolderNames';
import { friendlyMessage } from '../errors';
import type {
  AllowedFolder,
  GpuApi,
  GPUInventory,
  GPUSettings,
  QueueJob,
  RegisteredFolder,
} from '../gpu';

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** 가짜 서버 GPU 두 장. 첫 장은 학습 작업이 쓰고 둘째 장은 제품 밖 프로세스가 쓴다 (모두 합성 값). */
export function createFakeGpu(
  speedUp: number,
  unavailable: boolean,
  hidden = false,
  deviceOff = false,
  copyFolderHeld = false,
): GpuApi {
  // 설정을 저장하지 않은 서버는 동시 학습 수의 기본값을 GPU 수로 준다
  let settings: GPUSettings = { allowedGpuIndices: null, maxConcurrentJobs: 2 };
  const GPU_COUNT = 2;
  // 합성 등록 폴더 (경로는 예시다)
  const ROOTS = ['/srv/modu/line'];
  let folders: RegisteredFolder[] = [
    {
      id: 'f-line2',
      name: '2라인 입고',
      input: '/srv/modu/line/line2/incoming',
      output: '/srv/modu/line/line2/sorted',
      issues: {},
    },
  ];
  // 이전 버전에서 등록해 관리자가 아직 확인하지 않은 복사 폴더 (record=copy-folder-held)
  if (copyFolderHeld)
    folders.push({
      id: 'f-line3',
      name: '3라인 입고',
      input: '/srv/modu/line/line3/incoming',
      output: '/srv/modu/line/line3/sorted',
      outputMark: 'unconfirmed',
      issues: {
        output:
          "이전 버전에서 등록한 판정별 복사 폴더입니다. 공유 폴더가 연결되어 있는지 확인한 뒤 '복사 폴더 확인'을 누르십시오. 확인하기 전에는 이 폴더에 사본을 새로 넣지 않습니다.",
      },
    });
  // 관리자가 화면에서 추가한 허용 경로 (설치 설정의 ROOTS는 고정)
  let allowed: AllowedFolder[] = [];
  const within = (path: string, root: string) => path === root || path.startsWith(`${root}/`);
  const allRoots = () => [...ROOTS, ...allowed.map((row) => row.path)];
  const folderError = (code: string, message: string) => new ApiError(code, message);
  function checkNames(row: RegisteredFolder, previous?: RegisteredFolder) {
    const others = folders.filter((other) => other !== previous);
    const problem = folderNameProblem(row.name) || folderNameProblem(row.outputName ?? '');
    if (problem) throw folderError('invalid_folder_name', admin.folders[problem]);
    if (others.some((other) => folderNameKey(other.name) === folderNameKey(row.name)))
      throw folderError('folder_name_taken', admin.folders.duplicateName);
    const label = folderDestination(row);
    if (
      label &&
      others.some((other) => folderNameKey(folderDestination(other) ?? '') === folderNameKey(label))
    )
      throw folderError('folder_output_name_taken', admin.folders.duplicateDestination);
  }
  const inventory = (): GPUInventory => ({
    devices: [
      {
        index: 0,
        logicalIndex: hidden ? null : 0,
        uuid: 'GPU-00000000-0000-0000-0000-000000000000',
        name: 'Example GPU 24 GiB',
        totalMiB: 24564,
        freeMiB: 9120,
        heldBy: ['job_demo_train_0001'],
        heldByProjects: { job_demo_train_0001: 'demo' },
        externalProcess: false,
      },
      {
        index: 1,
        logicalIndex: hidden ? null : 1,
        uuid: 'GPU-11111111-1111-1111-1111-111111111111',
        name: 'Example GPU 24 GiB',
        totalMiB: 24564,
        freeMiB: 20310,
        heldBy: [],
        heldByProjects: {},
        externalProcess: true,
      },
    ],
    settings: { ...settings, gpuCount: GPU_COUNT, defaultConcurrency: GPU_COUNT },
    training: deviceOff
      ? {
          state: 'unavailable',
          preference: 'cuda',
          visibleDevices: 0,
          message: '서버가 설정된 GPU를 쓸 수 없어 학습을 시작할 수 없습니다.',
          action:
            '관리자는 서버에서 GPU 드라이버와 장치 상태를 확인하고, 서버 시작 설정의 장치 지정을 점검한 뒤 서버를 다시 시작하십시오.',
        }
      : { state: 'ok', preference: 'cuda', visibleDevices: 2 },
  });
  // 합성 대기열: 실행 중 하나와 이유가 다른 대기 둘
  const queue: QueueJob[] = [
    {
      id: 'job_demo_train_0001',
      projectId: 'demo',
      projectName: '합성 부품 검사',
      kind: 'training',
      state: 'running',
      gpuIndex: 0,
      waitReason: null,
      position: null,
    },
    {
      id: 'job_demo_train_0002',
      projectId: 'demo2',
      projectName: '합성 라벨 검사',
      kind: 'training',
      state: 'queued',
      gpuIndex: null,
      waitReason: 'insufficient_gpu_memory',
      position: 1,
    },
    {
      id: 'job_demo_train_0003',
      projectId: 'demo',
      projectName: '합성 부품 검사',
      kind: 'training',
      state: 'queued',
      gpuIndex: null,
      waitReason: 'no_free_gpu',
      position: 2,
    },
  ];
  return {
    async getServerQueue() {
      // 서버의 대기열은 스케줄러 원장을 읽으므로 GPU 상태를 읽지 못해도 조회된다
      await sleep(80 / speedUp);
      return { items: queue.map((j) => ({ ...j })), unconfirmedReservations: [] };
    },
    async releaseReservation() {
      throw new ApiError('reservation_changed', gpu.reservation.changed);
    },
    async getGpus() {
      await sleep(80 / speedUp);
      if (unavailable)
        throw new ApiError(
          'gpu_inventory_unavailable',
          friendlyMessage('gpu_inventory_unavailable', ''),
        );
      return inventory();
    },
    async setGpuSettings(next) {
      await sleep(80 / speedUp);
      const list = next.allowedGpuIndices ?? [];
      if (new Set(list).size !== list.length || list.some((i) => i < 0))
        throw new ApiError('invalid_gpu_indices', friendlyMessage('invalid_gpu_indices', ''));
      settings = next;
      return settings;
    },
    async listServerFolders() {
      await sleep(80 / speedUp);
      return {
        items: folders.map((f) => ({ ...f })),
        roots: allRoots(),
        orderRevision: JSON.stringify([folders, allowed]),
        changeable: true,
        allowedFolders: [
          ...ROOTS.map((path) => ({ id: null, path, fixed: true, writable: true, issue: null })),
          ...allowed.map((row) => ({ ...row })),
        ],
      };
    },
    async addAllowedFolder({ path }) {
      await sleep(120 / speedUp);
      if (!path.startsWith('/') || path.split('/').includes('..'))
        throw folderError('invalid_folder_path', '상위 폴더 이동 없이 절대 경로를 입력하십시오.');
      const clean = '/' + path.split('/').filter(Boolean).join('/');
      if (clean === '/' || ['/etc', '/usr', '/proc', '/sys', '/dev'].some((s) => within(clean, s)))
        throw folderError(
          'allowed_folder_system',
          '운영체제 폴더이거나 운영체제 폴더를 포함하는 경로는 허용할 수 없습니다.',
        );
      for (const root of allRoots()) {
        if (within(clean, root))
          throw folderError(
            'allowed_folder_covered',
            `이미 허용한 경로 '${root}' 안에 있습니다. 따로 허용할 필요가 없습니다.`,
          );
        if (within(root, clean))
          throw folderError(
            'allowed_folder_widens',
            `허용한 경로 '${root}'를 포함하므로 허용 범위를 넓히게 됩니다. 그 경로와 겹치지 않는 폴더를 지정하십시오.`,
          );
      }
      const row: AllowedFolder = {
        id: `r-${Date.now().toString(36)}`,
        path: clean,
        fixed: false,
        addedBy: 'admin',
        addedAt: new Date().toISOString(),
        writable: true,
        issue: null,
      };
      allowed = [...allowed, row].sort((a, b) => a.path.localeCompare(b.path));
      return { ...row };
    },
    async removeAllowedFolder(id) {
      await sleep(80 / speedUp);
      const row = allowed.find((r) => r.id === id);
      if (!row) throw folderError('not_found', '허용한 경로를 찾을 수 없습니다.');
      const users = folders
        .filter((f) => [f.input, f.output].some((path) => path && within(path, row.path)))
        .map((f) => f.name);
      if (users.length)
        throw new AllowedFolderInUse(
          `이 경로를 쓰는 등록 폴더가 있어 허용을 해제하지 않았습니다. 등록 폴더: ${users.map((n) => `'${n}'`).join(', ')}.`,
          users,
          [],
        );
      allowed = allowed.filter((r) => r.id !== id);
    },
    async addServerFolder(body) {
      await sleep(120 / speedUp);
      const name = body.name.trim();
      for (const path of [body.input, body.output].filter(Boolean) as string[]) {
        if (!path.startsWith('/') || path.split('/').includes('..'))
          throw folderError('invalid_folder_path', '상위 폴더 이동 없이 절대 경로를 입력하십시오.');
        if (!allRoots().some((r) => within(path, r)))
          throw folderError(
            'folder_outside_roots',
            '허용한 경로 안의 폴더를 선택하십시오. 등록할 수 있는 경로는 관리 → 서버 폴더에서 추가합니다.',
          );
      }
      const row: RegisteredFolder = {
        id: `f-${Date.now().toString(36)}`,
        name,
        input: body.input,
        output: body.output ?? null,
        outputName: body.output ? body.outputName : null,
        issues: {},
      };
      checkNames(row);
      folders = [...folders, row].sort((a, b) => a.name.localeCompare(b.name));
      return { ...row };
    },
    async renameServerFolder(id, name, outputName) {
      await sleep(80 / speedUp);
      const row = folders.find((f) => f.id === id);
      if (!row) throw folderError('not_found', '등록 폴더를 찾을 수 없습니다.');
      const next = {
        ...row,
        name: name.trim(),
        outputName: row.output && outputName !== undefined ? outputName : row.outputName,
      };
      checkNames(next, row);
      Object.assign(row, next);
      return { ...row };
    },
    async confirmServerFolder(id) {
      await sleep(80 / speedUp);
      const row = folders.find((f) => f.id === id);
      if (!row) throw folderError('not_found', '등록 폴더를 찾을 수 없습니다.');
      const issues = { ...row.issues };
      delete issues.output;
      Object.assign(row, { issues, outputMark: 'confirmed' });
      return { ...row };
    },
    async releaseServerFolder(id) {
      await sleep(80 / speedUp);
      folders = folders.filter((f) => f.id !== id);
    },
    async removeServerFolder(id) {
      await sleep(80 / speedUp);
      folders = folders.filter((f) => f.id !== id);
    },
  };
}
