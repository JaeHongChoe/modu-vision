import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { keys } from './hooks';
import { useSiteApi } from './siteHooks';
import type {
  DecisionExportFormat,
  DecisionQuery,
  RegionChoice,
  WatchAction,
  WatchRequest,
} from './line';

export function useReviewRegion(projectId: string, runId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: {
      rowId: number;
      index: number;
      decision: RegionChoice;
      evidenceHash: string;
    }) => site.reviewRegion(projectId, runId, v.rowId, v.index, v.decision, v.evidenceHash),
    // 근거가 바뀌어 거절되어도(409) 최신 상태를 다시 읽는다.
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.inspection(projectId, runId) });
      void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, runId] });
    },
  });
}

export function useStartWatch(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (options: WatchRequest) => site.startWatch(projectId, options),
    onSuccess: (run) => {
      qc.setQueryData(keys.inspection(projectId, run.id), run);
      void qc.invalidateQueries({ queryKey: keys.inspections(projectId) });
    },
  });
}

export function useControlWatch(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { runId: string; action: WatchAction }) =>
      site.controlWatch(projectId, v.runId, v.action),
    onSuccess: (run) => {
      qc.setQueryData(keys.inspection(projectId, run.id), run);
      void qc.invalidateQueries({ queryKey: keys.inspections(projectId) });
    },
  });
}

export function useInferenceKeys(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['inferenceKeys', projectId ?? 'none'],
    queryFn: () => (site as NonNullable<typeof site>).listInferenceKeys(projectId as string),
    enabled: Boolean(site && projectId),
  });
}

export function useCreateInferenceKey(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => site.createInferenceKey(projectId),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['inferenceKeys', projectId] }),
  });
}

export function useRevokeInferenceKey(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (keyId: string) => site.revokeInferenceKey(projectId, keyId),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['inferenceKeys', projectId] }),
  });
}

/** 결정 기록 한 쪽. 시간 범위와 쪽 시작(after)이 같으면 같은 결과다. */
export function useDecisions(projectId: string | undefined, query: DecisionQuery) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['decisions', projectId ?? 'none', query],
    queryFn: () => (site as NonNullable<typeof site>).listDecisions(projectId as string, query),
    enabled: Boolean(site && projectId),
    placeholderData: keepPreviousData,
  });
}

export function useExportDecisions(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (v: { query: DecisionQuery; format: DecisionExportFormat }) =>
      site.exportDecisions(projectId, v.query, v.format),
  });
}

export function useSetWebhook(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (url: string | null) => site.setWebhook(projectId, url),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['webhook', projectId] }),
  });
}

/** 통보 설정과 전달 상태. 전달 시도가 쌓이므로 5초마다 다시 읽는다. */
export function useWebhook(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['webhook', projectId ?? 'none'],
    queryFn: () => (site as NonNullable<typeof site>).getWebhook(projectId as string),
    enabled: Boolean(site && projectId),
    refetchInterval: 5000,
  });
}

export function useTestWebhook(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => site.testWebhook(projectId),
    // 전달은 별도 작업자가 하므로 곧 상태를 다시 읽는다.
    onSuccess: () => {
      for (const ms of [500, 2500])
        setTimeout(() => void qc.invalidateQueries({ queryKey: ['webhook', projectId] }), ms);
    },
  });
}
