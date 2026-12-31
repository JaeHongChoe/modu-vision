import { useOnePress } from './useOnePress';
import { useMutationWithError, useSaveMutation } from './saveMutation';
import { keepPreviousData, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation, useQuery, voidAfterWrite } from './cacheWrite';
import { ledgerFileName } from '../domain/ledgerFile';
import { useApi } from './context';
import { useFileDownload } from './fileDownload';
import { inspectionStartError, keys } from './hooks';
import type { InspectionChoice } from './inspection';
import { useSiteApi } from './siteHooks';
import type { Project, ProjectSummary } from './types';
import type {
  DecisionExportFormat,
  DecisionExportQuery,
  KeySettings,
  KeySummary,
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
      /** 화면이 보여 준 이 영역의 답. 서버의 답이 그사이 바뀌었으면 기록하지 않고 거절한다. */
      shown: RegionChoice | null;
    }) =>
      site.reviewRegion(projectId, runId, v.rowId, v.index, v.decision, v.evidenceHash, v.shown),
    // 근거가 바뀌어 거절되어도(409) 최신 상태를 다시 읽는다.
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.inspection(projectId, runId) });
      void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, runId] });
    },
  });
}

export function useStartWatch(projectId: string, expected: InspectionChoice) {
  const site = useSiteApi();
  const qc = useQueryClient();
  const press = useOnePress('실시간 검사가');
  const mutation = useMutationWithError({
    mutationFn: (options: WatchRequest) =>
      press.send(
        [projectId, expected, options],
        (act) => site.startWatch(projectId, options, expected, act),
        async () => {
          await qc.refetchQueries({ queryKey: keys.inspections(projectId) });
          return undefined;
        },
      ),
    onError: (error) => inspectionStartError(qc, projectId, error),
    onSuccess: (run) => {
      storeWrite(qc, keys.inspection(projectId, run.id), run);
      void voidAfterWrite(qc, keys.inspections(projectId), run.id);
    },
  });
  return { ...mutation, checking: press.checking };
}

export function useControlWatch(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { runId: string; action: WatchAction; expectedStop?: number }) =>
      site.controlWatch(projectId, v.runId, v.action, v.expectedStop),
    onError: (_, v) => qc.invalidateQueries({ queryKey: keys.inspection(projectId, v.runId) }),
    onSuccess: (run) => {
      storeWrite(qc, keys.inspection(projectId, run.id), run);
      void voidAfterWrite(qc, keys.inspections(projectId), run.id);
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
    // 발급 창을 닫거나 프로젝트를 떠난 뒤 키 원문을 변이 캐시에 남겨 두지 않는다.
    gcTime: 0,
    mutationFn: (settings: KeySettings) => site.createInferenceKey(projectId, settings),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['inferenceKeys', projectId] });
      void qc.invalidateQueries({ queryKey: ['operations-status', projectId] });
    },
  });
}

export function useConfigureInferenceKey(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: ({
      id,
      settings,
      revision,
    }: Pick<KeySummary, 'id' | 'revision'> & { settings: KeySettings }) =>
      site.configureInferenceKey(projectId, id, settings, revision),
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['inferenceKeys', projectId] }),
        qc.invalidateQueries({ queryKey: ['operations-status', projectId] }),
      ]);
    },
  });
}

export function useRevokeInferenceKey(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, revision }: Pick<KeySummary, 'id' | 'revision' | 'name'>) =>
      site.revokeInferenceKey(projectId, id, revision),
    onSuccess: (_, { id }) => {
      // 회수가 확정되면 새 목록을 기다리는 동안에도 종전의 사용 가능 상태를 표시하지 않는다.
      storeWrite<KeySummary[]>(qc, ['inferenceKeys', projectId], (list) =>
        list?.map((key) => (key.id === id ? { ...key, revoked: true } : key)),
      );
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['inferenceKeys', projectId] });
      void qc.invalidateQueries({ queryKey: ['operations-status', projectId] });
    },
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
  const qc = useQueryClient();
  return useFileDownload(
    async (v: { query: DecisionExportQuery; format: DecisionExportFormat; part: number }) => {
      const file = await site.exportDecisions(projectId, v.query, v.format);
      // 관리 화면은 프로젝트를 열지 않고 목록에서 고르므로, 이름이 목록에만 있을 수 있다.
      const name =
        qc.getQueryData<Project>(keys.project(projectId))?.name ??
        qc.getQueryData<ProjectSummary[]>(keys.projects)?.find((p) => p.id === projectId)?.name ??
        '';
      return { ...file, filename: ledgerFileName(name, v.query, v.format) };
    },
    ({ filename }, { part }) => decisionFileName(filename, part),
  );
}

/** 나누어 받는 파일은 둘째부터 번호를 붙인다. */
export const decisionFileName = (filename: string, part: number): string =>
  part === 1 ? filename : filename.replace(/(\.[^.]+)$/, `-${part}$1`);

export function useSetWebhook(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: ({
      url,
      revision,
      queueRevision,
    }: {
      url: string | null;
      revision?: string;
      queueRevision?: string;
    }) => site.setWebhook(projectId, url, revision, queueRevision),
    onSettled: () => qc.invalidateQueries({ queryKey: ['webhook', projectId] }),
  });
}

/** 통보 설정과 전송 상태. 전송 시도가 쌓이므로 5초마다 다시 읽는다. */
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
    mutationFn: (revision: string | undefined) => site.testWebhook(projectId, revision),
    // 전달은 별도 작업자가 하므로 곧 상태를 다시 읽는다.
    onSuccess: () => {
      for (const ms of [500, 2500])
        setTimeout(() => void qc.invalidateQueries({ queryKey: ['webhook', projectId] }), ms);
    },
  });
}
