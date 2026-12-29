import { ApiError } from '../types';
import type {
  AdminSummary,
  HeldWork,
  BackupControls,
  BackupOverview,
  CopyReports,
  CopyRetention,
  PendingUpload,
  PretrainedFiles,
  SetupApi,
  UpgradeComparisons,
  UpgradeReadiness,
} from '../setup';
import type { Http } from './client';
import { pretrained as M } from '../../messages.adminSetup';

const enc = encodeURIComponent;

/** 끊긴 조각은 몇 번 다시 보낸다. 그래도 안 되면 멈추고, 같은 파일을 다시 고르면 받은 곳부터 이어 간다. */
const RETRIES = 4;

function validUpload(upload: PendingUpload, recipe: string) {
  return (
    !!upload &&
    upload.recipe === recipe &&
    typeof upload.uploadId === 'string' &&
    /^[A-Za-z0-9_-]+$/.test(upload.uploadId) &&
    typeof upload.fileName === 'string' &&
    upload.fileName.length > 0 &&
    Number.isSafeInteger(upload.sizeBytes) &&
    upload.sizeBytes > 0 &&
    upload.sizeBytes <= 4 * 1024 ** 3 &&
    Number.isSafeInteger(upload.receivedBytes) &&
    upload.receivedBytes >= 0 &&
    upload.receivedBytes <= upload.sizeBytes &&
    Number.isSafeInteger(upload.chunkBytes) &&
    upload.chunkBytes > 0 &&
    upload.chunkBytes <= 8 * 1024 ** 2 &&
    typeof upload.startedAt === 'string' &&
    Number.isFinite(Date.parse(upload.startedAt))
  );
}

function unknownPosition(): never {
  throw new ApiError('upload_unconfirmed', M.uploadUnknown);
}

function checkedProgress(next: PendingUpload, previous: PendingUpload, sent: boolean) {
  // 전송이 성공했다면 방금 보낸 크기만큼 정확히 늘어야 한다. 재조회는 다른 브라우저에서 이어 보낸 부분도 반영한다.
  const end = Math.min(previous.receivedBytes + previous.chunkBytes, previous.sizeBytes);
  if (
    !validUpload(next, previous.recipe) ||
    next.uploadId !== previous.uploadId ||
    next.fileName !== previous.fileName ||
    next.sizeBytes !== previous.sizeBytes ||
    next.chunkBytes !== previous.chunkBytes ||
    next.startedAt !== previous.startedAt ||
    (sent ? next.receivedBytes !== end : next.receivedBytes < previous.receivedBytes)
  )
    unknownPosition();
  return next;
}

export function createHttpSetup(http: Http): SetupApi {
  const json = <T>(path: string, method: string, body?: unknown) =>
    http.json<T>(path, {
      method,
      ...(body === undefined
        ? {}
        : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    });

  async function sendChunk(
    upload: PendingUpload,
    file: File,
    signal?: AbortSignal,
  ): Promise<PendingUpload> {
    const end = Math.min(upload.receivedBytes + upload.chunkBytes, upload.sizeBytes);
    return http.json<PendingUpload>(
      `/server/pretrained/uploads/${enc(upload.uploadId)}?offset=${upload.receivedBytes}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: file.slice(upload.receivedBytes, end),
        ...(signal ? { signal } : {}),
      },
    );
  }

  return {
    async getPretrainedFiles() {
      const files = await http.get<PretrainedFiles>('/server/pretrained');
      const seen = new Set<string>();
      if (typeof files?.enabled !== 'boolean' || !Array.isArray(files.items) || !files.items.length)
        throw new ApiError('pretrained_unconfirmed', M.failed);
      for (const item of files.items) {
        if (
          !item ||
          typeof item.recipe !== 'string' ||
          !item.recipe ||
          seen.has(item.recipe) ||
          !['detection', 'segmentation'].includes(item.task) ||
          !['missing', 'invalid', 'unapproved', 'approved'].includes(item.state) ||
          typeof item.fileName !== 'string' ||
          !item.fileName ||
          typeof item.sha256 !== 'string' ||
          !/^[a-f0-9]{64}$/.test(item.sha256) ||
          (item.sizeBytes != null &&
            (!Number.isSafeInteger(item.sizeBytes) || item.sizeBytes < 0)) ||
          (item.state === 'approved' && (!item.sizeBytes || item.pendingUpload != null)) ||
          (item.pendingUpload != null && !validUpload(item.pendingUpload, item.recipe))
        )
          throw new ApiError('pretrained_unconfirmed', M.failed);
        seen.add(item.recipe);
      }
      return files;
    },

    async uploadPretrained(recipe, file, onProgress, signal) {
      const files = await http.get<PretrainedFiles>('/server/pretrained');
      if (!Array.isArray(files?.items)) unknownPosition();
      const targets = files.items.filter((i) => i?.recipe === recipe);
      if (targets.length !== 1) unknownPosition();
      const pending = targets[0]!.pendingUpload;
      if (pending != null && !validUpload(pending, recipe)) unknownPosition();
      const resume = pending?.fileName === file.name && pending.sizeBytes === file.size;
      let upload = resume
        ? pending
        : await json<PendingUpload>(`/server/pretrained/${enc(recipe)}/uploads`, 'POST', {
            fileName: file.name,
            sizeBytes: file.size,
          });
      if (
        !validUpload(upload, recipe) ||
        upload.fileName !== file.name ||
        upload.sizeBytes !== file.size ||
        (!resume && (upload.receivedBytes !== 0 || upload.uploadId === pending?.uploadId))
      )
        unknownPosition();
      onProgress(upload);
      let failures = 0;
      while (upload.receivedBytes < upload.sizeBytes) {
        if (signal?.aborted) throw new ApiError('aborted', '');
        try {
          upload = checkedProgress(await sendChunk(upload, file, signal), upload, true);
          failures = 0;
        } catch (e) {
          if (signal?.aborted) throw new ApiError('aborted', '');
          if (!(e instanceof ApiError)) throw e;
          // 서버가 받은 위치와 어긋나거나 연결이 끊기면 서버의 위치를 다시 읽어 그곳부터 보낸다.
          const resumable = e.code === 'offset_mismatch' || e.code === 'unreachable';
          if (!resumable || ++failures > RETRIES) throw e;
          upload = checkedProgress(
            await http.get<PendingUpload>(`/server/pretrained/uploads/${enc(upload.uploadId)}`),
            upload,
            false,
          );
        }
        onProgress(upload);
      }
      return upload;
    },

    completePretrainedUpload: (uploadId, licenceNote) =>
      json<PretrainedFiles>(`/server/pretrained/uploads/${enc(uploadId)}/complete`, 'POST', {
        licenceNote,
        ifUnapproved: true,
      }),
    async cancelPretrainedUpload(uploadId) {
      await http.deleteEmpty(`/server/pretrained/uploads/${enc(uploadId)}`);
    },
    approveInstalledPretrained: (recipe, licenceNote) =>
      json<PretrainedFiles>(`/server/pretrained/${enc(recipe)}/approval`, 'POST', {
        licenceNote,
        ifUnapproved: true,
      }),
    getAdminSummary: (alertOffset = 0) =>
      http.get<AdminSummary>(
        alertOffset ? `/server/admin-summary?alertOffset=${alertOffset}` : '/server/admin-summary',
      ),
    getHeldWork: (person) => http.get<HeldWork>(`/server/held-work?person=${enc(person)}`),
    getBackups: () => http.get<BackupOverview>('/server/backups'),
    getUpgradeComparisons: () => http.get<UpgradeComparisons>('/server/upgrade-comparisons'),
    approveUpgradeComparison: (reportId, reason, password) =>
      json<UpgradeComparisons>(`/server/upgrade-comparisons/${enc(reportId)}/approval`, 'POST', {
        reason,
        password,
      }),
    setUpgradeReference: (projectId, runId, expectedRunId) =>
      json<UpgradeComparisons>(`/projects/${enc(projectId)}/upgrade-reference`, 'PUT', {
        runId,
        expectedRunId,
      }),
    getBackupControls: () => http.get<BackupControls>('/server/backups/controls'),
    startBackup: (password, acceptInterruption) =>
      json<BackupControls>('/server/backups/start', 'POST', { password, acceptInterruption }),
    setBackupKeep: (password, count, seen) =>
      json<BackupControls>('/server/backups/keep', 'PUT', {
        password,
        count,
        expectedCount: seen?.value,
        expectedCountSource: seen?.source,
      }),
    startBackupDrill: (password) =>
      json<BackupControls>('/server/backups/drill', 'POST', { password }),
    cancelBackupDrill: () => json<BackupControls>('/server/backups/drill', 'DELETE'),
    getCopyRetention: () => http.get<CopyRetention>('/server/copy-retention'),
    setCopyRetention: (password, days, earlier, seen) =>
      json<CopyRetention>('/server/copy-retention', 'PUT', {
        password,
        days,
        ...earlier,
        expectedDays: seen?.value,
        expectedDaysSource: seen?.source,
      }),
    getUpgradeReadiness: () => http.get<UpgradeReadiness>('/server/upgrade-readiness'),
    runUpgradeCheck: () =>
      http.create<UpgradeReadiness>('업그레이드 사전 점검이', '/server/upgrade-readiness/check'),
    getCopyReports: () => http.get<CopyReports>('/server/copy-reports'),
    confirmCopyRemoval: (password, { folderId, name, count, until }) =>
      json<CopyReports>('/server/copy-reports/confirm', 'POST', {
        password,
        folderId,
        name,
        count,
        until,
      }),
  };
}
