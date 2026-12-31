import { useMutationWithError } from './saveMutation';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { storeWrite, useInfiniteQuery, useMutation, useQuery } from './cacheWrite';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import { ApiError } from './types';
import type {
  AdminSummary,
  BackupControls,
  CopyRetention,
  EarlierCopies,
  SeenRemoval,
  SeenSetting,
  PretrainedFile,
  UploadProgress,
} from './setup';
import { approvalReceipt, currentApproval, type FileAction } from './pretrained';
import { pretrained as M } from '../messages.adminSetup';

export const setupKeys = {
  pretrained: ['pretrainedFiles'] as const,
  summary: ['adminSummary'] as const,
  backups: ['serverBackups'] as const,
  upgrades: ['upgradeComparisons'] as const,
  controls: ['backupControls'] as const,
  copies: ['copyRetention'] as const,
  upgrade: ['upgradeReadiness'] as const,
  copyReports: ['copyReports'] as const,
};

/** 검출·분할의 승인된 사전 학습 파일 상태. 서버가 제공하지 않으면(가짜 어댑터 밖의 옛 서버) 읽지 않는다. */
export function usePretrainedFiles(enabled = true) {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.pretrained,
    queryFn: () => (site as NonNullable<typeof site>).getPretrainedFiles(),
    enabled: Boolean(site) && enabled,
    retry: false,
  });
}

export class SummaryListChanged extends Error {}

type AlertPage = { offset: number; digest?: string | null };

/** 관리 요약: 사용자·저장 공간·백업·알림·사전 학습 파일. 30초마다 다시 읽는다. */
export function useAdminSummary() {
  const site = useApi().site;
  return useInfiniteQuery({
    queryKey: setupKeys.summary,
    initialPageParam: { offset: 0 } as AlertPage,
    queryFn: async ({ pageParam }) => {
      const { offset, digest } = pageParam;
      const data = await (site as NonNullable<typeof site>).getAdminSummary(offset);
      // 확인했던 프로젝트가 빠지거나 뒤로 밀리면 합계도 확정할 수 없다.
      if (offset && (!digest || data.alerts.beforeDigest !== digest))
        throw new SummaryListChanged();
      return data;
    },
    getNextPageParam: (last, _pages, { offset }) =>
      last.alerts.nextOffset != null && last.alerts.nextOffset > offset
        ? { offset: last.alerts.nextOffset, digest: last.alerts.nextDigest }
        : undefined,
    enabled: Boolean(site),
    retry: false,
    select: ({ pages }) => combineSummary(pages),
    refetchInterval: 30_000,
  });
}

// 서버 정보는 한 번만 표시한다. 프로젝트별 항목만 합산하고, 읽지 못한 프로젝트는 별도로 남긴다.
function combineSummary(pages: AdminSummary[]): AdminSummary {
  const first = pages[0]!;
  if (pages.length === 1) return first;
  const list = pages.map((page) => page.alerts);
  const projectIdsByAlert: Record<string, string[]> = {};
  for (const page of list) {
    for (const [kind, ids] of Object.entries(page.projectIdsByAlert ?? {}))
      (projectIdsByAlert[kind] ??= []).push(...ids);
  }
  const unavailable = list.flatMap((page) => page.unavailableProjects ?? []);
  const total = (
    field:
      | 'retryingAlerts'
      | 'heldAlerts'
      | 'heldNotices'
      | 'suspendedRejectProjects'
      | 'blockedMailProjects'
      | 'failedAlerts'
      | 'stoppedInputs'
      | 'copyNotices'
      | 'stoppedProjects'
      | 'projectsChecked'
      | 'projectsWithIssues',
  ) => list.reduce((n, page) => n + (page[field] ?? 0), 0);
  const nextOffset = list.at(-1)?.nextOffset ?? null;
  return {
    ...first,
    alerts: {
      ...first.alerts,
      projectsChecked: total('projectsChecked'),
      projectsWithIssues: total('projectsWithIssues'),
      stoppedInputs: total('stoppedInputs'),
      copyNotices: total('copyNotices'),
      stoppedProjects: total('stoppedProjects'),
      // 한 폴더를 여러 프로젝트가 쓴다. 쪽마다 이름이 오므로 한 번씩만 센다.
      copyFolders: [...new Set(list.flatMap((page) => page.copyFolders ?? []))],
      copiesWaiting: list.flatMap((page) => page.copiesWaiting ?? []),
      failedAlerts: total('failedAlerts'),
      retryingAlerts: total('retryingAlerts'),
      heldAlerts: total('heldAlerts'),
      heldNotices: total('heldNotices'),
      suspendedRejectProjects: total('suspendedRejectProjects'),
      blockedMailProjects: total('blockedMailProjects'),
      projectIdsByAlert: list.every((page) => page.projectIdsByAlert)
        ? projectIdsByAlert
        : undefined,
      affectedProjects: list.flatMap((page) => page.affectedProjects ?? []),
      unavailableProjects: unavailable,
      unreadableFolders: list.at(-1)?.unreadableFolders ?? 0,
      nextDigest: list.at(-1)?.nextDigest,
      nextOffset,
      incomplete:
        nextOffset !== null ||
        unavailable.length > 0 ||
        list.some((page) => page.incomplete && page.nextOffset == null),
    },
  };
}

export function useBackups() {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.backups,
    queryFn: () => (site as NonNullable<typeof site>).getBackups(),
    enabled: Boolean(site),
    refetchInterval: 60_000,
  });
}

export function useUpgradeComparisons() {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.upgrades,
    queryFn: () => (site as NonNullable<typeof site>).getUpgradeComparisons(),
    enabled: Boolean(site),
  });
}

export type UpgradeChange =
  | { kind: 'approve'; reportId: string; reason: string; password: string }
  | { kind: 'reference'; projectId: string; runId: string | null; expectedRunId: string | null };

/** 승인과 기준 자료 고정. 서버가 돌려준 상태를 그대로 표시한다. */
export function useUpgradeChange() {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    gcTime: 0,
    retry: false,
    mutationFn: (change: UpgradeChange) =>
      change.kind === 'approve'
        ? site.approveUpgradeComparison(change.reportId, change.reason, change.password)
        : site.setUpgradeReference(change.projectId, change.runId, change.expectedRunId),
    onSuccess: (data) => storeWrite(qc, setupKeys.upgrades, data),
    onError: () => void qc.invalidateQueries({ queryKey: setupKeys.upgrades }),
  });
}

/** 백업 시작 조건·보관 개수·복원 점검. ``fast``: 방금 시작한 백업이나 진행 중인 점검의 결과를 기다린다. */
export function useBackupControls(fast: boolean) {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.controls,
    queryFn: () => (site as NonNullable<typeof site>).getBackupControls(),
    enabled: Boolean(site),
    refetchInterval: (query) =>
      fast || query.state.data?.drill?.state === 'running' ? 3_000 : 60_000,
  });
}

export type BackupAction =
  | { kind: 'start'; password: string; accept: boolean }
  | { kind: 'keep'; password: string; count: number | null; seen: SeenSetting }
  | { kind: 'drill'; password: string }
  | { kind: 'cancelDrill' };

export function useBackupAction(onChanged?: (seen: SeenSetting) => void) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    gcTime: 0, // 비밀번호를 요청이 끝난 뒤 남기지 않는다
    retry: false,
    mutationFn: (action: BackupAction) => {
      if (action.kind === 'start') return site.startBackup(action.password, action.accept);
      if (action.kind === 'keep')
        return site.setBackupKeep(action.password, action.count, action.seen);
      if (action.kind === 'drill') return site.startBackupDrill(action.password);
      return site.cancelBackupDrill();
    },
    onSuccess: (controls) => storeWrite(qc, setupKeys.controls, controls),
    onError: async (error) => {
      await qc.invalidateQueries({ queryKey: setupKeys.controls });
      if (error instanceof ApiError && error.code === 'backup_keep_changed') {
        const keep = qc.getQueryData<BackupControls>(setupKeys.controls)?.keep;
        if (keep) onChanged?.({ value: keep.count ?? null, source: keep.source });
      }
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: setupKeys.backups }),
  });
}

export function useCopyRetention() {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.copies,
    queryFn: () => (site as NonNullable<typeof site>).getCopyRetention(),
    enabled: Boolean(site),
  });
}

export function useSetCopyRetention(onChanged?: (seen: SeenSetting) => void) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    gcTime: 0,
    retry: false,
    mutationFn: ({
      password,
      days,
      seen,
      earlier,
    }: {
      password: string;
      days: number | null;
      seen: SeenSetting;
      earlier: EarlierCopies;
    }) => site.setCopyRetention(password, days, earlier, seen),
    onSuccess: (setting) => {
      storeWrite(qc, setupKeys.copies, setting);
      void qc.invalidateQueries({ queryKey: setupKeys.copyReports });
    },
    onError: async (error) => {
      await qc.invalidateQueries({ queryKey: setupKeys.copies });
      if (error instanceof ApiError && error.code === 'copy_retention_changed') {
        const setting = qc.getQueryData<CopyRetention>(setupKeys.copies);
        if (setting) onChanged?.({ value: setting.days ?? null, source: setting.source });
      }
    },
  });
}

export function useUpgradeReadiness() {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.upgrade,
    queryFn: () => (site as NonNullable<typeof site>).getUpgradeReadiness(),
    enabled: Boolean(site),
    refetchInterval: (query) => (query.state.data?.check?.state === 'running' ? 2_000 : 60_000),
  });
}

export function useUpgradeCheck() {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: () => site.runUpgradeCheck(),
    onSuccess: (view) => storeWrite(qc, setupKeys.upgrade, view),
    onError: () => void qc.invalidateQueries({ queryKey: setupKeys.upgrade }),
  });
}

/** 서버는 한 시간마다 점검한다. */
export function useCopyReports() {
  const site = useApi().site;
  return useQuery({
    queryKey: setupKeys.copyReports,
    queryFn: () => (site as NonNullable<typeof site>).getCopyReports(),
    enabled: Boolean(site),
    // 확인한 정리는 곧바로 시작하므로 결과가 나올 때까지 자주 읽는다.
    refetchInterval: (query) =>
      query.state.data?.items.some((item) => item.question?.confirmedAt != null) ? 3_000 : 60_000,
  });
}

export function useConfirmCopyRemoval() {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    gcTime: 0,
    retry: false,
    mutationFn: ({ password, seen }: { password: string; seen: SeenRemoval }) =>
      site.confirmCopyRemoval(password, seen),
    onSuccess: (reports) => storeWrite(qc, setupKeys.copyReports, reports),
    // 그사이 폴더나 점검이 달라졌으면 새로 읽은 내용을 다시 확인하게 한다.
    onError: () => void qc.invalidateQueries({ queryKey: setupKeys.copyReports }),
  });
}

function useInvalidateSetup() {
  const qc = useQueryClient();
  return useCallback(() => {
    void qc.invalidateQueries({ queryKey: setupKeys.summary });
    // 학습 계획(처음부터 학습 안내)과 GPU 화면의 파일 상태도 바뀐다.
    void qc.invalidateQueries({ queryKey: ['gpus'] });
    void qc.invalidateQueries({ queryKey: ['plan'] });
    return qc.invalidateQueries({ queryKey: setupKeys.pretrained });
  }, [qc]);
}

/** 한 파일의 올리기·버리기·두 승인 경로는 같은 작업 상태를 공유한다. */
export function usePretrainedActions(item: PretrainedFile) {
  const site = useSiteApi();
  const refresh = useInvalidateSetup();
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  // A failed discard or selecting a file of the same name and size can leave these bytes in place.
  const [rejectedUpload, setRejectedUpload] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);
  const change = useMutationWithError({
    gcTime: 0,
    retry: false,
    mutationFn: async (request: FileAction) => {
      if (request.kind === 'discard') {
        await site.cancelPretrainedUpload(request.upload.uploadId);
        return { kind: 'discard', upload: request.upload } as const;
      }
      if (request.kind === 'approve') {
        const { upload, licenceNote } = request;
        const files = upload
          ? await site.completePretrainedUpload(upload.uploadId, licenceNote)
          : await site.approveInstalledPretrained(item.recipe, licenceNote);
        const receipt = approvalReceipt(files, item, request);
        if (!receipt) throw new ApiError('approval_unconfirmed', M.approvalUnknown);
        return { kind: 'approve', receipt } as const;
      }
      const controller = new AbortController();
      abort.current = controller;
      setProgress(null);
      try {
        const upload = await site.uploadPretrained(
          item.recipe,
          request.file,
          ({ receivedBytes, sizeBytes }) => setProgress({ receivedBytes, sizeBytes }),
          controller.signal,
        );
        return { kind: 'send', upload } as const;
      } finally {
        abort.current = null;
      }
    },
    onError: (error, request) => {
      if (
        request.kind === 'approve' &&
        request.upload &&
        error instanceof ApiError &&
        error.code === 'hash_mismatch'
      )
        setRejectedUpload(request.upload.uploadId);
    },
    onSettled: refresh,
  });
  const action = change.variables;
  const pending = item.pendingUpload;
  const result = change.data;
  const sending = change.isPending && action?.kind === 'send';
  const aborted =
    action?.kind === 'send' && change.error instanceof ApiError && change.error.code === 'aborted';
  const received =
    result?.kind === 'send' &&
    pending?.uploadId === result.upload.uploadId &&
    pending.fileName === result.upload.fileName &&
    pending.sizeBytes === result.upload.sizeBytes &&
    pending.receivedBytes === pending.sizeBytes;
  const approved = result?.kind === 'approve' && currentApproval(result.receipt, item);
  const disagreement =
    result?.kind === 'approve'
      ? !approved
      : result?.kind === 'discard'
        ? pending?.uploadId === result.upload.uploadId
        : result?.kind === 'send' && !received;
  return {
    change,
    action,
    sending,
    progress,
    received,
    approved,
    rejected: pending?.uploadId === rejectedUpload,
    // 멈춘 전송에 남은 부분이 있는지는 파일 목록을 받은 뒤에만 알 수 있다.
    paused: aborted && !change.isPending,
    problem: disagreement || (change.isError && !aborted),
    pause: () => abort.current?.abort(),
  };
}
