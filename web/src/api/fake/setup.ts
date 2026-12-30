import { ApiError } from '../types';
import { browserDay } from '../../domain/operationTime';
import { pretrained as M } from '../../messages.adminSetup';
import type {
  AdminSummary,
  BackupControls,
  BackupOverview,
  BackupRecord,
  CopyReports,
  CopyRetention,
  PendingUpload,
  PretrainedFile,
  PretrainedFiles,
  SetupApi,
  UpgradeComparisons,
  UpgradeReadiness,
} from '../setup';

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const GB = 1024 ** 3;
const MB = 1024 ** 2;

/**
 * 가짜 서버가 승인 대상으로 아는 파일의 내용. 실제 가중치가 아니라 합성 문자열이며, 시험은 이 내용으로 만든 파일을 올린다.
 * 서버처럼 전체 SHA-256을 계산해 비교한다 (내용이 한 글자라도 다르면 거절).
 */
export const FAKE_PRETRAINED_CONTENT: Record<string, string> = {
  yolox_tiny: 'modu-vision synthetic pretrained fixture: detection\n'.repeat(4000),
  segnext_t: 'modu-vision synthetic pretrained fixture: segmentation\n'.repeat(4000),
};

async function sha256(data: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

const fail = (code: string, message: string) => new ApiError(code, message);

/** 서버가 보고서의 notices에 싣는 문장 (backend/upgrade_comparison.py). 프로젝트 이름은 서버처럼 문장 안에 있다. */
export const FAKE_UPGRADE_NOTICES: readonly string[] = [
  '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.',
  '2공장 조립 라인 외관 검사(체결 부품 앞면과 뒷면) · 판정 기록을 다시 집계해 확인한 양품 12,480개와 검출한 불량 317개를 현장 근거에서 제외했습니다.',
  '2공장 포장 라인 인쇄 검사(상자 옆면과 윗면) · 판정 기록이 부족해 현장 근거에서 제외한 양품과 불량 수를 알 수 없습니다. 판정 기록과 백업을 확인하십시오.',
];

export function createFakeSetup(opts: {
  speedUp: number;
  noPretrained: boolean;
  diskFull: boolean;
  team: boolean;
  copyFolderHeld?: boolean;
  /** 운영 현황의 사본 알림에 남은 사본의 수. 서버의 관리 요약도 같은 수를 센다 (server_setup._copy_notices) */
  copyNotices?: () => number;
  upgradeBlocked?: boolean;
  /** 대조 보고서의 notices. 없으면 이 항목이 생기기 전의 보고서처럼 싣지 않는다. */
  upgradeNotices?: readonly string[];
  copiesQuestion?: boolean;
  unreadable?: boolean;
  operating?: () => Array<{ projectId: string; projectName: string; modelId: string }>;
}): SetupApi {
  const at = (hoursAgo: number) => new Date(Date.now() - hoursAgo * 3_600_000).toISOString();
  const tomorrow3 = () => new Date(Date.parse(browserDay().end) + 3 * 3_600_000).toISOString();
  const digests: Record<string, string> = {};
  const ready = Promise.all(
    Object.entries(FAKE_PRETRAINED_CONTENT).map(async ([recipe, text]) => {
      digests[recipe] = await sha256(new TextEncoder().encode(text).buffer as ArrayBuffer);
    }),
  );
  const approved = (recipe: string): Partial<PretrainedFile> => ({
    state: 'approved',
    sizeBytes: FAKE_PRETRAINED_CONTENT[recipe]!.length,
    licenceNote:
      '모델 코드와 가중치, 학습 자료의 사용 조건을 각각 확인했습니다. 내부 시험용 기록입니다(예시).',
    approvedAt: at(30),
    approvedBy: '관리자',
    approvedVia: 'upload',
  });
  const files: Record<string, Partial<PretrainedFile>> = {
    yolox_tiny: opts.noPretrained ? { state: 'missing' } : approved('yolox_tiny'),
    segnext_t: opts.noPretrained ? { state: 'missing' } : approved('segnext_t'),
  };
  const uploads = new Map<string, { meta: PendingUpload; data: Uint8Array }>();
  const history: BackupRecord[] = [
    {
      result: 'succeeded',
      kind: 'scheduled',
      startedAt: at(5.02),
      finishedAt: at(5),
      durationSeconds: 17.2,
      sizeBytes: 157 * MB,
      archive: '20261212T030000000000000Z.tar.gz',
      archiveSha256: '4c1d0f5e'.repeat(8),
      projects: 4,
      photos: 2016,
      models: 6,
      decisions: 350,
    },
    {
      result: 'succeeded',
      kind: 'manual',
      startedAt: at(26.01),
      finishedAt: at(26),
      durationSeconds: 15.8,
      sizeBytes: 149 * MB,
      archive: 'before-line2.tar.gz',
      projects: 4,
      photos: 1980,
      models: 5,
      decisions: 288,
    },
  ];

  const view = (recipe: string, task: 'detection' | 'segmentation'): PretrainedFile => ({
    recipe,
    task,
    model: task === 'detection' ? 'YOLOX-Tiny' : 'SegNeXt-T (MSCAN-T)',
    fileName: task === 'detection' ? 'yolox_tiny_8x8.pth' : 'mscan_t_20230227-119e8c9f.pth',
    sha256: digests[recipe] ?? '',
    publisher: task === 'detection' ? 'OpenVINO' : 'OpenMMLab',
    notice:
      task === 'detection'
        ? '원본 YOLOX Apache-2.0. 이 PyTorch 파일의 직접 재배포 고지는 확인되지 않았습니다.'
        : 'SegNeXt 컬렉션 Apache-2.0. 백본 파일의 직접 재배포 고지는 확인되지 않았습니다.',
    source:
      task === 'detection'
        ? 'https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth'
        : 'https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth',
    licence:
      task === 'detection'
        ? '원본 YOLOX 코드 Apache-2.0. 이 파일 자체의 이용 허락은 게시되지 않았고 COCO로 학습한 파일입니다. 상업 현장에 쓰기 전에 법률 검토가 필요합니다.'
        : 'SegNeXt 코드와 모델 모음 Apache-2.0. 백본 파일 자체의 이용 허락은 따로 게시되지 않았고 ImageNet-1K로 학습한 파일입니다. 상업 현장에 쓰기 전에 법률 검토가 필요합니다.',
    licenceUrl:
      task === 'detection'
        ? 'https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE'
        : 'https://github.com/open-mmlab/mmsegmentation/blob/main/LICENSE',
    sourcePage:
      task === 'detection'
        ? 'https://github.com/open-edge-platform/training_extensions'
        : 'https://github.com/open-mmlab/mmsegmentation/tree/main/projects/segnext',
    state: 'missing',
    pendingUpload:
      [...uploads.values()].reverse().find((u) => u.meta.recipe === recipe)?.meta ?? null,
    ...files[recipe],
  });
  const list = async (): Promise<PretrainedFiles> => {
    await ready;
    return {
      enabled: true,
      installDir: '/srv/modu/data/state/getitune-weights',
      items: [view('yolox_tiny', 'detection'), view('segnext_t', 'segmentation')],
    };
  };
  const note = (text: string) => {
    if (!text.trim() || text.trim().length > 1000)
      throw fail('licence_note_required', '라이선스와 승인 근거를 1~1,000자로 입력하십시오.');
    return text.trim();
  };
  const backups = (): BackupOverview => ({
    teamInstall: opts.team,
    lastSuccessAt: history.find((h) => h.result === 'succeeded')?.finishedAt ?? null,
    schedule: opts.team ? 'active' : 'inactive',
    nextRunAt: opts.team ? tomorrow3() : null,
    intervalSeconds: opts.team ? 86400 : null,
    alertAfterSeconds: opts.team ? 93600 : 0,
    scheduledFailureAt: null,
    issues: [],
    lastArchive: history[0]?.archive ?? null,
    lastArchiveSha256: history[0]?.archiveSha256 ?? null,
    sameFileSystem: true,
    upgradeKeep: 3,
    history: opts.team ? history : [],
    files: opts.team
      ? {
          count: history.length,
          bytes: history.reduce((sum, h) => sum + (h.sizeBytes ?? 0), 0),
          keptCount: history.filter((h) => h.kind === 'manual').length,
          keptBytes: history.reduce(
            (sum, h) => sum + (h.kind === 'manual' ? (h.sizeBytes ?? 0) : 0),
            0,
          ),
          nextFits: !opts.diskFull,
          upgradesToRemove: [],
          ...(opts.unreadable && {
            withoutRecord: [
              {
                name: 'before-upgrade-20261102T010000Z.tar.gz',
                folder: 'backups',
                bytes: 41_300_000_000,
              },
            ],
            damaged: [
              {
                name: '20261219T180000000000000Z.tar.gz',
                folder: 'backups/scheduled',
                bytes: 42_100_000_000,
              },
            ],
          }),
        }
      : null,
  });

  // 업그레이드 대조: 서버처럼 막힌 보고서만 승인할 수 있고, 고정한 검사는 프로젝트마다 하나다.
  const pins = new Map<string, { runId: string; pinnedAt: string }>();
  let approval: { by: string; at: string; reason: string } | null = null;
  const upgrades = (): UpgradeComparisons => {
    const operating = opts.team ? (opts.operating?.() ?? []) : [];
    const blocked = Boolean(opts.upgradeBlocked);
    const target = operating[0];
    return {
      teamInstall: opts.team,
      recentPhotos: 100,
      notPassedPhotos: 100,
      references: operating.map((row) => {
        const pin = pins.get(row.projectId);
        return pin ? { ...row, ...pin, photos: 40, pinnedBy: '관리자', readable: true } : row;
      }),
      reports: target
        ? [
            {
              id: '20261220T010000000000Z-4f1c2ab09d3e',
              release: '4f1c2ab09d3e5b7a4f1c2ab09d3e5b7a4f1c2ab0',
              at: at(50),
              result: blocked ? 'blocked' : 'passed',
              outcome: blocked ? 'returned' : 'opened',
              models: [
                {
                  ...target,
                  basis: 'recent',
                  photos: 120,
                  notPassed: 31,
                  judged: 120,
                  unchanged: blocked ? 117 : 118,
                  heldCandidates: 14,
                  newPass: blocked ? 1 : 0,
                  lostPass: 2,
                  changed: 0,
                  notCompared: 0,
                  neitherJudged: 0,
                  scoreMoved: 9,
                  scoreMovedMost: 0.0132,
                },
              ],
              findings: blocked
                ? [
                    {
                      kind: 'new_pass',
                      projectName: target.projectName,
                      photoName: 'sample-0412.png',
                      before: '불합격',
                      after: '합격',
                    },
                  ]
                : [],
              findingsTotal: blocked ? 1 : 0,
              photos: [
                {
                  kind: 'lost_pass',
                  projectName: target.projectName,
                  photoName: 'sample-0388.png',
                  before: '합격',
                  after: '재검',
                  scoreBefore: 0.9612,
                  scoreAfter: 0.9488,
                },
              ],
              photosTotal: blocked ? 3 : 2,
              unreadRecords: opts.unreadable
                ? [
                    {
                      projectId: target.projectId,
                      projectName: target.projectName,
                      total: 12,
                      records: Array.from(
                        { length: 12 },
                        (_, n) => `${'7c1e4ab2'.repeat(4)}-${n + 1}`,
                      ),
                    },
                  ]
                : [],
              approval,
              ...(opts.upgradeNotices && { notices: [...opts.upgradeNotices] }),
            },
          ]
        : [],
      unreadable: 0,
      kept:
        opts.team && !blocked
          ? {
              previous: '9b07e1d4c2a69b07e1d4c2a69b07e1d4c2a69b07',
              release: '4f1c2ab09d3e5b7a4f1c2ab09d3e5b7a4f1c2ab0',
              keptAt: at(51),
              openedAt: at(50),
              expiresAt: at(50 - 14 * 24),
              command:
                'MV_DATA=/srv/modu/data /srv/modu/app/deploy/upgrade --return /srv/modu/app /srv/modu/app/deploy/teamctl',
            }
          : null,
    };
  };

  // 서버 관리 작업. 가짜 서버의 비밀번호는 비어 있지 않으면 맞는 것으로 본다.
  const confirmed = (password: string) => {
    if (!password) throw fail('reauthentication_required', '비밀번호를 다시 입력하십시오.');
  };
  let keepSaved: { count: number; at: string } | null = null;
  let daysSaved: { days: number; at: string; included: number | null } | null = null;
  const EXISTING_COPIES = 1284;
  // 한 번에 지울 사본이 많아 멈춘 정리. 확인하면 다음에 읽을 때 지운 결과를 보인다.
  const REMOVAL = { count: 1_250, total: 1_260, until: Date.now() / 1000 - 90 * 86400 };
  let removal: 'asked' | 'confirmed' | 'done' | null = opts.copiesQuestion ? 'asked' : null;
  const reports = (): CopyReports => {
    const now = Date.now() / 1000;
    const waits = removal === 'asked' || removal === 'confirmed';
    return {
      items: [
        {
          folderId: 'inspection-output',
          name: '검사 결과 보관',
          output: '/srv/inspection/sorted',
          checkedAt: now - 1200,
          days: 90,
          removed: removal === 'done' ? REMOVAL.count : 0,
          removedTotal: removal === 'done' ? REMOVAL.count : 0,
          ...(removal === 'done' ? { removedAt: now } : {}),
          left: removal
            ? { not_expired: 10, ...(waits ? { unconfirmed: REMOVAL.count } : {}) }
            : {},
          unrecorded: 0,
          unrecordedAt: now - 1200,
          unrecordedFolders: [],
          ...(opts.unreadable && {
            waiting: { '.modu-expired-89cb84e3': '재검/cam2-000103.png' },
          }),
          question: waits
            ? {
                ...REMOVAL,
                serverTime: now - 1200,
                newestAt: now - 366 * 86400,
                confirmedAt: removal === 'confirmed' ? now : null,
              }
            : null,
        },
      ],
    };
  };
  let drill: BackupControls['drill'] = null;
  let drillTimer: ReturnType<typeof setTimeout> | undefined;
  let check: UpgradeReadiness['check'] = null;
  const controls = (): BackupControls => ({
    start: {
      blockedBy: !opts.team ? 'no_team' : opts.diskFull ? 'disk_nearly_full' : null,
      expectedBytes: history[0]?.sizeBytes ?? null,
      expectedSeconds: history[0]?.durationSeconds ?? null,
      runningWork: { training: 1, inspections: 0, other: 0 },
    },
    keep: {
      count: keepSaved?.count ?? 7,
      source: keepSaved ? 'saved' : 'environment',
      environmentCount: 7,
      savedAt: keepSaved?.at ?? null,
      savedBy: keepSaved ? '관리자' : null,
      changeable: opts.team,
    },
    drill,
    scheduleCommands: [],
  });
  const copies = (): CopyRetention => ({
    days: daysSaved?.days ?? 0,
    source: daysSaved ? 'saved' : 'environment',
    environmentDays: 0,
    savedAt: daysSaved?.at ?? null,
    savedBy: daysSaved ? '관리자' : null,
    appliesAfter: daysSaved?.days && daysSaved.included === null ? daysSaved.at : null,
    includedCopies: daysSaved?.included ?? null,
    countedAt: at(0),
    existingCopies: EXISTING_COPIES,
    uncoveredCopies: daysSaved?.days && daysSaved.included !== null ? 0 : EXISTING_COPIES,
  });
  const readiness = (): UpgradeReadiness => ({
    checkout: true,
    folder: '/srv/modu/app',
    dataFolder: '/srv/modu/data',
    runningRevision: '0123456789abcdef0123456789abcdef01234567',
    installedRevision: '0123456789abcdef0123456789abcdef01234567',
    localChanges: 0,
    freeBytes: (opts.diskFull ? 8 : 312) * GB,
    minimumFreeBytes: 20 * GB,
    lastBackupAt: history[0]?.finishedAt ?? null,
    lastBackupBytes: history[0]?.sizeBytes ?? null,
    runningWork: { training: 1, inspections: 0, other: 0 },
    maintenanceRunning: false,
    rollbackPrevious: null,
    rollbackArchive: null,
    check,
    commands: {
      pauseSchedule: 'systemctl --user stop modu-team-backup.timer',
      resumeSchedule: 'systemctl --user start modu-team-backup.timer',
      upgrade: 'cd /srv/modu/app\nexport MV_RELEASE=새_커밋_SHA\n',
      rollback: null,
      restore: 'cd /srv/modu/app\nexport MV_BACKUP_NAME=scheduled/예시.tar.gz\n',
      bundleCheck: 'sha256sum modu-vision-*.tar.gz\n',
    },
  });

  return {
    async getUpgradeComparisons() {
      await sleep(60 / opts.speedUp);
      return upgrades();
    },
    async approveUpgradeComparison(_reportId, reason, password) {
      await sleep(60 / opts.speedUp);
      if (password === 'wrong')
        throw fail('reauthentication_failed', '비밀번호가 맞지 않습니다. 다시 입력하십시오.');
      approval = { by: '관리자', at: new Date().toISOString(), reason };
      return upgrades();
    },
    async setUpgradeReference(projectId, runId) {
      await sleep(60 / opts.speedUp);
      if (runId) pins.set(projectId, { runId, pinnedAt: new Date().toISOString() });
      else pins.delete(projectId);
      return upgrades();
    },
    async getPretrainedFiles() {
      await sleep(60 / opts.speedUp);
      return list();
    },
    async uploadPretrained(recipe, file, onProgress, signal) {
      await ready;
      if (!(recipe in FAKE_PRETRAINED_CONTENT))
        throw fail('not_found', '지원하는 레시피의 사전 학습 파일이 아닙니다.');
      const resumable = [...uploads.values()].find(
        (u) =>
          u.meta.recipe === recipe &&
          u.meta.fileName === file.name &&
          u.meta.sizeBytes === file.size,
      );
      const upload = resumable ?? {
        meta: {
          uploadId: `u${Date.now().toString(16)}`,
          recipe,
          fileName: file.name,
          sizeBytes: file.size,
          receivedBytes: 0,
          chunkBytes: Math.max(4096, Math.ceil(file.size / 12)),
          startedAt: new Date().toISOString(),
        },
        data: new Uint8Array(file.size),
      };
      uploads.set(upload.meta.uploadId, upload);
      onProgress(upload.meta);
      while (upload.meta.receivedBytes < upload.meta.sizeBytes) {
        if (signal?.aborted) throw new ApiError('aborted', '');
        await sleep(180 / opts.speedUp);
        const start = upload.meta.receivedBytes;
        const end = Math.min(start + upload.meta.chunkBytes, file.size);
        upload.data.set(new Uint8Array(await file.slice(start, end).arrayBuffer()), start);
        upload.meta = { ...upload.meta, receivedBytes: end };
        onProgress(upload.meta);
      }
      return upload.meta;
    },
    async completePretrainedUpload(uploadId, licenceNote) {
      await sleep(200 / opts.speedUp);
      const upload = uploads.get(uploadId);
      if (!upload) throw fail('not_found', '업로드를 찾을 수 없습니다. 파일을 다시 선택하십시오.');
      const text = note(licenceNote);
      const actual = await sha256(upload.data.buffer as ArrayBuffer);
      const expected = digests[upload.meta.recipe]!;
      if (files[upload.meta.recipe]?.state === 'approved') {
        uploads.delete(uploadId);
        throw fail('approval_changed', M.approvalChanged);
      }
      if (actual !== expected) {
        uploads.delete(uploadId);
        throw fail(
          'hash_mismatch',
          `받은 파일의 SHA-256(${actual.slice(0, 12)}…)이 승인 대상 파일(${expected.slice(0, 12)}…)과 다릅니다. 게시자의 원본 파일인지 확인하십시오. 받은 파일은 지웠습니다.`,
        );
      }
      uploads.delete(uploadId);
      files[upload.meta.recipe] = {
        state: 'approved',
        sizeBytes: upload.meta.sizeBytes,
        licenceNote: text,
        approvedAt: new Date().toISOString(),
        approvedBy: '관리자',
        approvedVia: 'upload',
      };
      return list();
    },
    async cancelPretrainedUpload(uploadId) {
      await sleep(60 / opts.speedUp);
      uploads.delete(uploadId);
    },
    async approveInstalledPretrained(recipe, licenceNote) {
      await sleep(200 / opts.speedUp);
      const text = note(licenceNote);
      if (files[recipe]?.state === 'approved') throw fail('approval_changed', M.approvalChanged);
      if (files[recipe]?.state === 'missing')
        throw fail(
          'file_missing',
          `설치 폴더에 ${view(recipe, recipe === 'yolox_tiny' ? 'detection' : 'segmentation').fileName} 파일이 없습니다. 파일을 복사한 뒤 다시 확인하십시오.`,
        );
      files[recipe] = {
        ...files[recipe],
        state: 'approved',
        licenceNote: text,
        approvedAt: new Date().toISOString(),
        approvedBy: '관리자',
        approvedVia: 'server_path',
      };
      return list();
    },
    async getHeldWork() {
      return { count: 0, freeAt: null, projects: [], unread: 0 };
    },
    async getAdminSummary(): Promise<AdminSummary> {
      await sleep(80 / opts.speedUp);
      const items = (await list()).items;
      const copyNotices = (opts.copyFolderHeld ? 3 : 0) + (opts.copyNotices?.() ?? 0);
      return {
        users: opts.team
          ? { total: 6, active: 5, administrators: 1, disabled: 1, passwordChangeRequired: 1 }
          : null,
        storage: {
          totalBytes: 500 * GB,
          freeBytes: (opts.diskFull ? 8 : 312) * GB,
          minimumFreeBytes: 20 * GB,
          lowSpace: opts.diskFull,
          copyQuestions:
            removal === 'asked'
              ? [{ name: '검사 결과 보관', output: '/srv/inspection/sorted', ...REMOVAL }]
              : [],
        },
        backup: backups(),
        alerts: {
          storageIssues: [
            ...(opts.diskFull ? ['low_disk_space'] : []),
            ...(removal === 'asked' ? ['copies_confirm'] : []),
          ],
          failedAlerts: 0,
          stoppedInputs: 0,
          projectsWithIssues: copyNotices ? 1 : 0,
          projectsChecked: 4,
          ...(opts.copyFolderHeld && { copyFolders: ['2라인 입고'] }),
          ...(copyNotices > 0 && {
            copyNotices,
            affectedProjects: [{ id: 'recent-screw', name: '나사 상단 검사' }],
          }),
        },
        pretrained: {
          enabled: true,
          total: items.length,
          approved: items.filter((i) => i.state === 'approved').length,
          states: Object.fromEntries(items.map((i) => [i.task, i.state])),
        },
      };
    },
    async getBackups() {
      await sleep(60 / opts.speedUp);
      return backups();
    },
    async getBackupControls() {
      await sleep(60 / opts.speedUp);
      return controls();
    },
    async startBackup(password, acceptInterruption) {
      await sleep(120 / opts.speedUp);
      confirmed(password);
      if (!acceptInterruption) throw fail('work_running', '실행 중인 학습이 있습니다.');
      setTimeout(() => {
        history.unshift({
          ...history[0]!,
          kind: 'scheduled',
          startedAt: at(0.005),
          finishedAt: at(0),
          archive: '20261222T060000000000000Z.tar.gz',
          requestedBy: '관리자',
        });
      }, 2500 / opts.speedUp);
      return controls();
    },
    async setBackupKeep(password, count) {
      await sleep(120 / opts.speedUp);
      confirmed(password);
      keepSaved = count === null ? null : { count, at: at(0) };
      return controls();
    },
    async startBackupDrill(password) {
      await sleep(120 / opts.speedUp);
      confirmed(password);
      const started = {
        startedAt: at(0),
        by: '관리자',
        archive: history[0]!.archive!,
        archiveBytes: history[0]!.sizeBytes ?? null,
        latest: true,
        backupAt: history[0]!.finishedAt ?? null,
      };
      drill = { ...started, state: 'running' };
      drillTimer = setTimeout(() => {
        drill = {
          ...started,
          state: 'succeeded',
          finishedAt: at(0),
          durationSeconds: 21.4,
          projects: 4,
          photos: 2016,
          models: 6,
          decisions: 350,
          photosVerified: true,
          decisionFilesVerified: true,
          recordCompared: true,
        };
      }, 4000 / opts.speedUp);
      return controls();
    },
    async cancelBackupDrill() {
      await sleep(60 / opts.speedUp);
      clearTimeout(drillTimer);
      if (drill) drill = { ...drill, state: 'cancelled', finishedAt: at(0) };
      return controls();
    },
    async getCopyRetention() {
      await sleep(60 / opts.speedUp);
      return copies();
    },
    async setCopyRetention(password, days, earlier) {
      await sleep(120 / opts.speedUp);
      confirmed(password);
      const included = earlier.includeEarlier ? earlier.earlierCopies : null;
      daysSaved = days === null ? null : { days, at: at(0), included };
      return copies();
    },
    async getUpgradeReadiness() {
      await sleep(60 / opts.speedUp);
      return readiness();
    },
    async runUpgradeCheck() {
      await sleep(120 / opts.speedUp);
      check = {
        state: 'succeeded',
        startedAt: at(0),
        finishedAt: at(0),
        by: '관리자',
        revision: '0123456789abcdef0123456789abcdef01234567',
        needsAcknowledgement: false,
        lines: [],
        omitted: 0,
      };
      return readiness();
    },
    async getCopyReports() {
      await sleep(60 / opts.speedUp);
      const now = reports();
      if (removal === 'confirmed') removal = 'done';
      return now;
    },
    async confirmCopyRemoval(password, seen) {
      await sleep(120 / opts.speedUp);
      if (opts.team) confirmed(password);
      if (removal !== 'asked' || seen.count !== REMOVAL.count)
        throw fail('copy_removal_not_waiting', '확인을 기다리는 사본 정리가 없습니다.');
      removal = 'confirmed';
      return reports();
    },
  };
}
