import { useEffect } from 'react';
import { ApiError } from './types';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import {
  keys,
  useProject,
  useInspection,
  shareInspectionData,
  refreshInspectionPolicy,
} from './hooks';
import { inspectionReportRevision, modelReportRevision } from './reportRevision';
import { useSiteApi } from './siteHooks';
import {
  isActiveReport,
  type InspectionArchive,
  type PhotoReindexPreview,
  type ReportFormat,
  type ReportTarget,
  type Retention,
  type RetentionStatus,
} from './lifecycle';
import { diskRead, useRefreshAtMidnight } from './siteRefresh';
import { useWithdrawalStatus } from './withdrawalHooks';
import { useAccount } from '../screens/TeamSession';

/** 관리자 전용 동작을 보일지. 팀 로그인이 없는 구성은 서버가 판단하므로 보이고, 팀 로그인은 관리자만 본다. */
export function useCanAdminister(): boolean {
  const user = useAccount();
  const simulated = useApi().capabilities.simulatedAdministrator;
  return user ? !!user.administrator : (simulated ?? true);
}

export function useProjectManager(id: string) {
  return useProject(id).data?.access?.actions.includes('manage') ?? false;
}

const lifeKeys = {
  archive: (p: string, r: string) => ['archive', p, r] as const,
  projectDisk: (p: string) => ['disk', p] as const,
  serverDisk: ['serverDisk'] as const,
  retention: (p: string) => ['retention', p] as const,
  report: (p: string, j: string) => ['report', p, j] as const,
};

export function useDeleteModel(projectId: string, cleanupOf?: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (item: string | { id: string; name: string | null; note: string | null }) =>
      typeof item === 'string'
        ? site.deleteModel(projectId, item, cleanupOf)
        : site.deleteModel(projectId, item.id, undefined, item),
    onSettled: () => {
      void refreshInspectionPolicy(qc, projectId);
      void qc.invalidateQueries({ queryKey: keys.projects });
      void qc.invalidateQueries({ queryKey: ['trainings', projectId] });
      void qc.invalidateQueries({ queryKey: ['deleted-model', projectId] });
      void qc.invalidateQueries({ queryKey: lifeKeys.projectDisk(projectId) });
    },
  });
}

export function useInspectionArchive(projectId: string, runId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: lifeKeys.archive(projectId, runId),
    queryFn: () => (site as NonNullable<typeof site>).getInspectionArchive(projectId, runId),
    enabled: Boolean(site),
  });
}

/** 삭제 시각은 검사 파일과 별개로 남습니다. 다른 창에서 삭제한 경우에도 기록을 다시 읽습니다. */
export function useInspectionRecord(projectId: string, runId: string) {
  const site = useApi().site;
  const archive = useInspectionArchive(projectId, runId);
  const deleted = archive.data?.deletedAt ? archive.data : null;
  const query = useInspection(projectId, deleted ? undefined : runId);
  // 합격 취소의 경고는 검사와 함께 묻고, 검사는 그 답을 기다리지 않는다.
  useWithdrawalStatus(projectId, { opening: true, enabled: !deleted });
  const missing = query.error instanceof ApiError && query.error.code === 'not_found';
  const refresh = archive.refetch;
  useEffect(() => {
    if (site && missing) void refresh();
  }, [site, missing, refresh, runId, projectId]);
  return { query, deleted, checking: missing && archive.isFetching };
}

export function useArchiveActions(
  projectId: string,
  runId: string,
  cleanupOf?: string,
  onMoreReviews?: (count: number) => void,
) {
  const site = useSiteApi();
  const qc = useQueryClient();
  const api = useApi();
  const archiveKey = lifeKeys.archive(projectId, runId);
  const done = (receipt: InspectionArchive | undefined) => {
    if (receipt?.id === runId) {
      // 삭제 전 요청이 늦게 도착해도 삭제 기록을 덮어쓰지 못하게 합니다.
      void qc.cancelQueries({ queryKey: archiveKey });
      qc.setQueryData(archiveKey, receipt);
    } else {
      // 파일 정리 실패나 응답 중단 전에 삭제 시각이 이미 기록됐을 수 있습니다.
      void qc.invalidateQueries({ queryKey: archiveKey });
    }
    void qc.invalidateQueries({ queryKey: lifeKeys.projectDisk(projectId) });
    void qc.invalidateQueries({ queryKey: ['inspections', projectId] });
  };
  return {
    archive: useMutation({
      mutationFn: () => site.archiveInspection(projectId, runId),
      onSettled: done,
    }),
    remove: useMutation({
      mutationFn: (count: number | void) =>
        site.deleteInspection(projectId, runId, cleanupOf, count ?? undefined),
      onError: async (error) => {
        if (!(error instanceof ApiError && error.code === 'open_reviews_increased')) return;
        const queryKey = keys.inspection(projectId, runId);
        await qc.cancelQueries({ queryKey });
        const current = await qc
          .fetchQuery({
            queryKey,
            queryFn: () => api.getInspection(projectId, runId),
            staleTime: 0,
          })
          .catch(() => null);
        if (current) onMoreReviews?.(current.reviewCount);
      },
      onSettled: done,
    }),
  };
}

export function useProjectDisk(projectId: string | undefined) {
  const site = useApi().site;
  const query = useQuery({
    queryKey: lifeKeys.projectDisk(projectId ?? 'none'),
    ...diskRead,
    queryFn: () => (site as NonNullable<typeof site>).getProjectDisk(projectId as string),
    enabled: Boolean(site && projectId),
  });
  useRefreshAtMidnight(query.refetch, Boolean(site && projectId));
  return query;
}

export function useServerDisk(enabled = true) {
  const site = useApi().site;
  const query = useQuery({
    queryKey: lifeKeys.serverDisk,
    ...diskRead,
    queryFn: () => (site as NonNullable<typeof site>).getServerDisk(),
    enabled: Boolean(site) && enabled,
  });
  useRefreshAtMidnight(query.refetch, Boolean(site) && enabled);
  return query;
}

export function useRetention(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: lifeKeys.retention(projectId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getRetention(projectId as string),
    enabled: Boolean(site && projectId),
    // 기존 사진 원본을 옮기는 동안 진행을 다시 읽는다
    refetchInterval: (q) => {
      const state = q.state.data?.originalTransfer?.state;
      return state === 'running' || state === 'queued' ? 3000 : false;
    },
  });
}

/** 관리자: 사진 폴더와 색인 확인 */
export function useVerifyPhotos(projectId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: () => site.verifyPhotos(projectId) });
}

export function usePreviewPhotoReindex(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      const plan = await site.previewPhotoReindex(projectId);
      if (plan?.projectName === name) return plan;
      // 이름이 바뀌면 새 이름을 확인하고 미리 보기를 다시 요청해야 합니다.
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      return undefined;
    },
  });
}

/** 관리자: 사진 폴더로 색인 다시 만들기 */
export function useReindexPhotos(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (plan: PhotoReindexPreview) => site.reindexPhotos(projectId, plan.revision),
    onSettled: () => {
      // 전체 목록을 다시 읽는 동안 오래된 이름으로 작업하지 않도록 대상부터 갱신합니다.
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: keys.projects, refetchType: 'none' });
      void qc.invalidateQueries({ queryKey: lifeKeys.serverDisk });
      for (const key of [
        'dataset',
        'results',
        'models',
        'organize',
        'search',
        'plan',
        'disk',
        'retention',
      ])
        void qc.invalidateQueries({ queryKey: [key, projectId] });
    },
  });
}

export function useSetRetention(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ retention, previous }: { retention: Retention; previous: number | null }) =>
      site.setRetention(projectId, retention, previous),
    onSuccess: async (value) => {
      // PUT returns the policy only. A transfer poll begun before the write must not undo it.
      const queryKey = lifeKeys.retention(projectId);
      await qc.cancelQueries({ queryKey });
      qc.setQueryData<RetentionStatus>(queryKey, (old) => ({ ...old, ...value }));
    },
  });
}

/** 검사 화면이 이미 읽은 요약을 구독한다. 인쇄 직전에는 다른 담당자의 변경도 다시 확인한다. */
export function useReportSource(projectId: string, target: ReportTarget) {
  const api = useApi();
  const project = useProject(projectId);
  const runId = target.kind === 'inspection' ? target.runId : '';
  const run = useQuery({
    queryKey: keys.inspection(projectId, runId),
    queryFn: () => api.getInspection(projectId, runId),
    enabled: false,
    structuralSharing: shareInspectionData,
  });
  // 저장한 평가표는 바뀌지 않으므로 보고서의 근거도 바뀌지 않는다.
  if (target.kind === 'evaluation')
    return {
      project: project.data,
      revision: target.sheetId,
      refresh: () => Promise.resolve(target.sheetId),
    };
  return {
    project: project.data,
    revision:
      target.kind === 'model'
        ? modelReportRevision(project.data)
        : inspectionReportRevision(run.data),
    refresh: async () =>
      target.kind === 'model'
        ? modelReportRevision((await project.refetch({ throwOnError: true })).data)
        : inspectionReportRevision((await run.refetch({ throwOnError: true })).data),
  };
}

export function useStartReport(projectId: string, refresh: () => Promise<string | null>) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: async (target: ReportTarget) => {
      const revision = await refresh();
      const job = await site.startReport(projectId, target);
      return { id: job.id, revision };
    },
  });
}

export function useReport(projectId: string, jobId: string | null) {
  const site = useApi().site;
  return useQuery({
    queryKey: lifeKeys.report(projectId, jobId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getReport(projectId, jobId as string),
    enabled: Boolean(site && jobId),
    refetchInterval: (q) => (q.state.data && isActiveReport(q.state.data.state) ? 1500 : false),
  });
}

export function useDownloadReport(projectId: string, current: () => Promise<boolean>) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: async ({ jobId, format }: { jobId: string; format: ReportFormat }) =>
      (await current()) ? site.downloadReport(projectId, jobId, format) : null,
  });
}

/** 한 번 누를 때 한 번만 읽는다. 열린 확인 창의 경고는 다시 연결해도 그대로 둔다. */
export function useRemovalSummary() {
  const site = useApi().site;
  return useMutation({
    mutationFn: async (p: {
      id: string;
      name: string;
      photoCount?: number;
      latestModelId?: string | null;
    }) =>
      site?.removalSummary
        ? site.removalSummary(p.id)
        : {
            name: p.name,
            photos: p.photoCount ?? 0,
            excluded: 0,
            models: p.latestModelId ? 1 : 0,
            holds: site ? await site.removalHolds(p.id) : null,
          },
    retry: false,
  });
}

export function useRemovalHolds() {
  const site = useApi().site;
  return useMutation({
    mutationFn: async ({ projectId, run }: { projectId: string; run?: string }) =>
      site ? site.removalHolds(projectId, run) : null,
    networkMode: 'always',
    retry: false,
  });
}
