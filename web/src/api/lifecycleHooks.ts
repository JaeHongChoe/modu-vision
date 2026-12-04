import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { keys, useProject } from './hooks';
import { useSiteApi } from './siteHooks';
import { isActiveReport, type ReportFormat, type ReportTarget, type Retention } from './lifecycle';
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

export function useDeleteModel(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (modelId: string) => site.deleteModel(projectId, modelId),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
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

export function useArchiveActions(projectId: string, runId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  const done = () => {
    void qc.invalidateQueries({ queryKey: lifeKeys.archive(projectId, runId) });
    void qc.invalidateQueries({ queryKey: lifeKeys.projectDisk(projectId) });
    void qc.invalidateQueries({ queryKey: ['inspections', projectId] });
  };
  return {
    archive: useMutation({
      mutationFn: () => site.archiveInspection(projectId, runId),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: () => site.deleteInspection(projectId, runId),
      onSuccess: done,
    }),
  };
}

export function useProjectDisk(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: lifeKeys.projectDisk(projectId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getProjectDisk(projectId as string),
    enabled: Boolean(site && projectId),
  });
}

export function useServerDisk(enabled = true) {
  const site = useApi().site;
  return useQuery({
    queryKey: lifeKeys.serverDisk,
    queryFn: () => (site as NonNullable<typeof site>).getServerDisk(),
    enabled: Boolean(site) && enabled,
  });
}

export function useRetention(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: lifeKeys.retention(projectId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getRetention(projectId as string),
    enabled: Boolean(site && projectId),
    // 기존 사진 원본을 옮기는 동안 진행을 다시 읽는다
    refetchInterval: (q) => (q.state.data?.originalTransfer?.state === 'running' ? 3000 : false),
  });
}

/** 관리자: 사진 폴더와 색인 확인 */
export function useVerifyPhotos(projectId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: () => site.verifyPhotos(projectId) });
}

/** 관리자: 사진 폴더로 색인 다시 만들기 */
export function useReindexPhotos(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => site.reindexPhotos(projectId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['dataset', projectId] });
      void qc.invalidateQueries({ queryKey: lifeKeys.retention(projectId) });
    },
  });
}

export function useSetRetention(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (retention: Retention) => site.setRetention(projectId, retention),
    onSuccess: (value) => qc.setQueryData(lifeKeys.retention(projectId), value),
  });
}

export function useStartReport(projectId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: (target: ReportTarget) => site.startReport(projectId, target) });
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

export function useDownloadReport(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: ({ jobId, format }: { jobId: string; format: ReportFormat }) =>
      site.downloadReport(projectId, jobId, format),
  });
}
