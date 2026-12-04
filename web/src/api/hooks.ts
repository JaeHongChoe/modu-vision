import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import type { OverrideInput } from './anomaly';
import { common, detection, segmentation } from '../messages';
import { useApi } from './context';
import { keepLoadedSharing, useDatasetMore } from './datasetHooks';
import {
  isActiveRun,
  type DecisionGuard,
  type InspectionArchiveFilter,
  type InspectionSource,
  type InspectionVerdict,
} from './inspection';
import type { MaskEdit, MaskExportFormat } from './segmentation';
import { isActiveSearch, type AdvancedOptions, type SearchInput } from './training';
import { ApiError } from './types';
import type {
  Annotation,
  Photo,
  Dataset,
  ImportInput,
  JudgeInput,
  Speed,
  Step,
  TrainingOptions,
  WrongAction,
  CreateProjectInput,
  TrainingJob,
  EvaluationStage,
  Reevaluation,
  FieldSettings,
} from './types';

/** 화면이 읽는 모든 서버 데이터는 이 파일의 훅을 거친다. */
export const keys = {
  projects: ['projects'] as const,
  sample: ['sample'] as const,
  project: (id: string) => ['project', id] as const,
  dataset: (id: string) => ['dataset', id] as const,
  plan: (id: string, speed: Speed) => ['plan', id, speed] as const,
  job: (id: string) => ['job', id] as const,
  results: (id: string) => ['results', id] as const,
  samples: (id: string) => ['samples', id] as const,
  catalogue: (id: string) => ['catalogue', id] as const,
  models: (id: string) => ['models', id] as const,
  search: (id: string, search: string) => ['search', id, search] as const,
  inspectionFolders: (id: string) => ['inspectionFolders', id] as const,
  inspections: (id: string) => ['inspections', id] as const,
  inspection: (id: string, run: string) => ['inspection', id, run] as const,
  inspectionRows: (id: string, run: string, verdict: string) =>
    ['inspectionRows', id, run, verdict] as const,
};

export function useAnomalyGroup(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ photoId, groupKey }: { photoId: string; groupKey: string | null }) => {
      if (!api.setAnomalyGroup) throw new ApiError('not-available', common.soon);
      return api.setAnomalyGroup(projectId, photoId, groupKey);
    },
    onSuccess: (dataset) => {
      qc.setQueryData(keys.dataset(projectId), dataset);
      return qc.invalidateQueries({ queryKey: ['plan', projectId] });
    },
  });
}

type AnomalyChange = { threshold: number | null } | { modelId: string; override: OverrideInput };

export function useAnomalyChange(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (change: AnomalyChange) => {
      if ('override' in change && api.setAnomalyOverride)
        return api.setAnomalyOverride(projectId, change.modelId, change.override);
      if ('threshold' in change && api.setAnomalyThreshold)
        return api.setAnomalyThreshold(projectId, change.threshold);
      throw new ApiError('not-available', common.soon);
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      return qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

/** 담당자: 목표 미검률·확인할 양품 비율. 저장 뒤 결과(자동 합격 근거)를 다시 읽는다. */
export function usePassTargets(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (targets: { missRateTarget?: number; targetReviewShare?: number }) => {
      if (!api.setPassTargets) throw new ApiError('not-available', common.soon);
      return api.setPassTargets(projectId, targets);
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      return qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

/** 현장 근거 설정 (표본 비율·양품만 시작). 서버가 제공하지 않으면 읽지 않는다. */
export function useFieldSettings(projectId: string) {
  const api = useApi();
  return useQuery({
    queryKey: ['fieldSettings', projectId],
    queryFn: () => api.getFieldSettings!(projectId),
    enabled: !!api.getFieldSettings,
  });
}

export function useSaveFieldSettings(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (settings: FieldSettings) => {
      if (!api.setFieldSettings) throw new ApiError('not-available', common.soon);
      return api.setFieldSettings(projectId, settings);
    },
    onSuccess: (saved) => qc.setQueryData(['fieldSettings', projectId], saved),
    onSettled: () => {
      // 양품만 시작 방식은 지금 허용 여부를 바꾼다.
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
      void qc.invalidateQueries({ queryKey: ['home'] });
    },
  });
}

/**
 * 이 계정의 남은 허용량. 서버가 제공하지 않으면 조회하지 않는다 (data가 undefined).
 * 올리기·학습을 시작한 뒤 다시 읽도록 1분마다, 그리고 창에 돌아올 때 새로 읽는다.
 */
export function useAllowances() {
  const api = useApi();
  return useQuery({
    queryKey: ['allowances'],
    queryFn: () => api.getAllowances!(),
    enabled: !!api.getAllowances,
    refetchInterval: 60_000,
    retry: false,
  });
}

/** 판정 기준(reviewThreshold)을 바꾼다. null이면 서버 기본값. 결과는 모델의 기존 점수로 다시 계산된다. */
export function useReviewThreshold(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (threshold: number | null) => {
      if (!api.setAnomalyThreshold) throw new ApiError('not-available', common.soon);
      return api.setAnomalyThreshold(projectId, threshold);
    },
    // 거절(다른 곳에서 먼저 바뀜)돼도 최신 기준을 다시 읽는다.
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      return qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

/* ---------- 프로젝트 ---------- */
export function useProjects() {
  const api = useApi();
  return useQuery({ queryKey: keys.projects, queryFn: () => api.listProjects() });
}

export function useSampleInfo() {
  const api = useApi();
  return useQuery({ queryKey: keys.sample, queryFn: () => api.getSampleInfo() });
}

export function useCreateProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateProjectInput) => api.createProject(input),
    onSuccess: (p) => {
      qc.setQueryData(keys.project(p.id), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useRenameProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; name: string }) => api.renameProject(v.id, v.name),
    onSuccess: (p) => {
      qc.setQueryData(keys.project(p.id), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useDeleteProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteProject(id),
    onSuccess: (_r, id) => {
      qc.removeQueries({ queryKey: keys.project(id) });
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useSetNormalLabel(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (label: string | null) => api.setNormalLabel(projectId, label),
    onSuccess: (p) => {
      qc.setQueryData(keys.project(projectId), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

export function useSetDirectionEnabled(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (enabled: boolean) => api.setDirectionEnabled(projectId, enabled),
    onSuccess: (p) => {
      qc.setQueryData(keys.project(projectId), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useCreateSampleProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.createSampleProject(),
    onSuccess: (p) => qc.setQueryData(keys.project(p.id), p),
  });
}

export function useProject(id: string | undefined) {
  const api = useApi();
  return useQuery({
    queryKey: keys.project(id ?? ''),
    queryFn: () => api.getProject(id as string),
    enabled: id !== undefined,
  });
}

export function useMarkStep(id: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (step: Step) => api.markStep(id, step),
    onSuccess: (p) => qc.setQueryData(keys.project(id), p),
  });
}

/* ---------- 사진과 이름표 ---------- */
export function useDataset(projectId: string, targetPhoto?: string) {
  const api = useApi();
  const query = useQuery({
    queryKey: keys.dataset(projectId),
    queryFn: () => api.getDataset(projectId, targetPhoto),
    // 검출·분할: 첫 쪽만 다시 읽어도 받아 둔 뒤쪽 사진을 이어 둔다 (datasetHooks)
    structuralSharing: keepLoadedSharing,
  });
  useDatasetMore(projectId, query.data);
  return query;
}

function useDatasetMutation<V>(projectId: string, fn: (v: V) => Promise<Dataset>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (d) => {
      qc.setQueryData(keys.dataset(projectId), d);
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
    },
  });
}

export function useImportPhotos(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: ImportInput) => api.importPhotos(projectId, input),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
  });
}

/** 서버가 칸을 쪽으로 나눠 주면 한 칸의 사진을 더 받는다 (더 보기, 칸 전체 선택). */
export function useLoadBin(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ bin, count }: { bin: string; count: number | 'all' }) => {
      if (!api.loadBin) return null;
      return api.loadBin(projectId, bin, count);
    },
    onSuccess: (d) => {
      if (d) qc.setQueryData(keys.dataset(projectId), d);
    },
  });
}

export function useMovePhotos(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: {
      ids: string[];
      target: string;
      onProgress?: (done: number, total: number) => void;
    }) => api.movePhotos(projectId, v.ids, v.target, v.onProgress),
    onSuccess: (d) => {
      qc.setQueryData(keys.dataset(projectId), d);
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
    },
    // 서버는 모두 옮기거나 하나도 옮기지 않는다. 실패해도 화면이 서버와 같도록 다시 읽는다.
    onError: () => void qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
  });
}

export function useRemovePhotos(projectId: string) {
  const api = useApi();
  return useDatasetMutation(projectId, (ids: string[]) => api.removePhotos(projectId, ids));
}

export function useRemoveDuplicates(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.removeDuplicates(projectId),
    onSuccess: (r) => qc.setQueryData(keys.dataset(projectId), r.dataset),
  });
}

export function useAddLabel(projectId: string) {
  const api = useApi();
  return useDatasetMutation(projectId, (name: string) => api.addLabel(projectId, name));
}

export function useRenameLabel(projectId: string) {
  const api = useApi();
  return useDatasetMutation(projectId, (v: { labelId: string; name: string }) =>
    api.renameLabel(projectId, v.labelId, v.name),
  );
}

export function useDeleteLabel(projectId: string) {
  const api = useApi();
  return useDatasetMutation(projectId, (labelId: string) => api.deleteLabel(projectId, labelId));
}

export function useSaveAnnotation(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  const key = keys.dataset(projectId);
  return useMutation({
    mutationFn: async ({ photo, annotation }: { photo: Photo; annotation: Annotation }) => {
      await qc.cancelQueries({ queryKey: key });
      try {
        return await api.saveAnnotation(projectId, photo, annotation);
      } catch (error) {
        if (!(error instanceof ApiError) || error.code !== 'revision_conflict') throw error;
        try {
          const latest = await api.getDataset(projectId);
          qc.setQueryData(key, latest);
        } catch {
          throw new ApiError('annotation_reload_failed', detection.reloadFailed);
        }
        throw new ApiError('revision_conflict', detection.conflict);
      }
    },
    onSuccess: ({ annotation, readiness }, { photo }) => {
      qc.setQueryData<Dataset>(key, (previous) =>
        previous?.kind === 'detection'
          ? {
              ...previous,
              readiness,
              annotations: { ...previous.annotations, [photo.id]: annotation },
            }
          : previous,
      );
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
      // 사전 박스 검수는 사진의 최신 리비전으로 보낸다.
      void qc.invalidateQueries({ queryKey: ['prelabelPhoto', projectId, photo.id] });
    },
  });
}

/* ---------- 만들기 ---------- */
export function useTrainingPlan(projectId: string, speed: Speed) {
  const api = useApi();
  return useQuery({
    queryKey: keys.plan(projectId, speed),
    queryFn: () => api.getTrainingPlan(projectId, speed),
    placeholderData: keepPreviousData,
  });
}

export function useStartTraining(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (options: TrainingOptions) => api.startTraining(projectId, options),
    onSuccess: (job) => {
      qc.setQueryData(keys.job(job.id), job);
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    },
  });
}

function refreshProject(qc: QueryClient, projectId: string) {
  void qc.invalidateQueries({ queryKey: keys.project(projectId) });
  void qc.invalidateQueries({ queryKey: keys.projects });
}

/** 만들기 작업의 진행. 어댑터의 watch를 구독해 쿼리 캐시에 흘려 넣는다. */
export function useTrainingJob(jobId: string | undefined) {
  const api = useApi();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: keys.job(jobId ?? 'none'),
    queryFn: () => api.getTrainingJob(jobId as string),
    enabled: jobId !== undefined,
    staleTime: Infinity,
  });
  useEffect(() => {
    if (!jobId) return;
    return api.watchTrainingJob(jobId, (job: TrainingJob) => {
      qc.setQueryData(keys.job(jobId), job);
      if (job.status !== 'running' && job.status !== 'stopping') refreshProject(qc, job.projectId);
    });
  }, [api, qc, jobId]);
  return query;
}

export function useCancelTraining(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.cancelTrainingJob(jobId),
    onSuccess: (job) => {
      qc.setQueryData(keys.job(job.id), job);
      refreshProject(qc, projectId);
    },
  });
}

/* ---------- 결과 ---------- */
export function useResults(projectId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: keys.results(projectId),
    queryFn: () => api.getResults(projectId),
    enabled,
  });
}

export function useResolveWrongPhoto(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { wrongId: string; action: WrongAction }) =>
      api.resolveWrongPhoto(projectId, v.wrongId, v.action),
    onSuccess: (r) => qc.setQueryData(keys.results(projectId), r),
  });
}

export function useTestSamples(projectId: string) {
  const api = useApi();
  return useQuery({
    queryKey: keys.samples(projectId),
    queryFn: () => api.listTestSamples(projectId),
  });
}

export function useJudgePhoto(projectId: string) {
  const api = useApi();
  return useMutation({ mutationFn: (input: JudgeInput) => api.judgePhoto(projectId, input) });
}

/** 축 정렬이 된 사진의 수평 정렬 크롭. 같은 사진에는 한 번만 요청한다. */
export function useAlignedCrop(projectId: string, input: JudgeInput | null, enabled: boolean) {
  const api = useApi();
  const f = input?.file;
  return useQuery({
    queryKey: ['alignedCrop', projectId, input?.sampleId, f?.name, f?.size, f?.lastModified],
    queryFn: () => api.alignedCrop(projectId, input as JudgeInput),
    enabled: enabled && input !== null,
    staleTime: Infinity,
    retry: false,
  });
}

/* ---------- 영역 분할 ---------- */
export function useSaveMask(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  const key = keys.dataset(projectId);
  return useMutation({
    mutationFn: async ({ photoId, edit }: { photoId: string; edit: MaskEdit }) => {
      await qc.cancelQueries({ queryKey: key });
      try {
        return await api.saveMask(projectId, photoId, edit);
      } catch (error) {
        if (!(error instanceof ApiError) || error.code !== 'revision_conflict') throw error;
        try {
          qc.setQueryData(key, await api.getDataset(projectId));
        } catch {
          throw new ApiError('mask_reload_failed', segmentation.reloadFailed);
        }
        throw new ApiError('revision_conflict', segmentation.conflict);
      }
    },
    onSuccess: ({ mask, readiness }, { photoId }) => {
      qc.setQueryData<Dataset>(key, (previous) =>
        previous?.kind === 'segmentation'
          ? { ...previous, readiness, masks: { ...previous.masks, [photoId]: mask } }
          : previous,
      );
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

/* ---------- 폴더 검사 ---------- */
export function useInspectionFolders(projectId: string) {
  const api = useApi();
  return useQuery({
    queryKey: keys.inspectionFolders(projectId),
    queryFn: () => api.getInspectionFolders(projectId),
  });
}

export function useInspections(projectId: string, archive: InspectionArchiveFilter = 'available') {
  const api = useApi();
  return useQuery({
    queryKey: [...keys.inspections(projectId), archive],
    queryFn: () => api.listInspections(projectId, archive),
    refetchInterval: (q) => (q.state.data?.some((r) => isActiveRun(r.state)) ? 1000 : false),
  });
}

export function useStartInspection(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (source: InspectionSource) => api.startInspection(projectId, source),
    onSuccess: (run) => {
      qc.setQueryData(keys.inspection(projectId, run.id), run);
      void qc.invalidateQueries({ queryKey: keys.inspections(projectId) });
    },
  });
}

/** 검사 하나의 진행. 진행 중이면 1초마다 서버에 묻는다. */
export function useInspection(projectId: string, runId: string | undefined) {
  const api = useApi();
  return useQuery({
    queryKey: keys.inspection(projectId, runId ?? 'none'),
    queryFn: () => api.getInspection(projectId, runId as string),
    enabled: runId !== undefined,
    refetchInterval: (q) => (q.state.data && !isActiveRun(q.state.data.state) ? false : 1000),
  });
}

export function useCancelInspection(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => api.cancelInspection(projectId, runId),
    onSuccess: (run) => {
      qc.setQueryData(keys.inspection(projectId, run.id), run);
      void qc.invalidateQueries({ queryKey: keys.inspections(projectId) });
    },
  });
}

/** 검사 결과 목록. 판정으로 거르고, 쪽마다 이어 받는다. 진행 중에는 새로 기록된 행도 받는다. */
export function useInspectionRows(
  projectId: string,
  runId: string | undefined,
  verdict: InspectionVerdict | undefined,
  /** defect: 서버가 불량 가능성 순서로 쪽을 나눈다 (쪽 경계와 무관하게 순서가 맞다) */
  order: 'id' | 'defect' = 'id',
) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: [...keys.inspectionRows(projectId, runId ?? 'none', verdict ?? 'all'), order],
    queryFn: ({ pageParam }) =>
      api.listInspectionRows(projectId, runId as string, {
        ...(verdict ? { verdict } : {}),
        ...(order === 'defect' ? { order } : {}),
        after: pageParam,
        limit: ROW_PAGE,
      }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    enabled: runId !== undefined,
  });
}

export const ROW_PAGE = 100;

/**
 * 검사 사진의 확정·되돌리기는 현장 근거를 바꾼다 (자동 합격까지 남은 수, 표본, 다시 닫힘과 알림).
 * 프로젝트 상세·결과·첫 화면 요약을 새로 읽는다.
 */
function invalidateEvidence(qc: ReturnType<typeof useQueryClient>, projectId: string) {
  void qc.invalidateQueries({ queryKey: keys.project(projectId) });
  void qc.invalidateQueries({ queryKey: keys.results(projectId) });
  void qc.invalidateQueries({ queryKey: ['home'] });
}

export function useDecideInspection(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { rowId: number; decision: string; guard: DecisionGuard }) =>
      api.decideInspection(projectId, runId, v.rowId, v.decision, v.guard),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.inspection(projectId, runId) });
      void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, runId] });
      void qc.invalidateQueries({ queryKey: keys.inspections(projectId) });
      invalidateEvidence(qc, projectId);
    },
  });
}

export function useUndoInspection(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { rowId: number; guard: DecisionGuard }) =>
      api.undoInspection(projectId, runId, v.rowId, v.guard),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.inspection(projectId, runId) });
      void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, runId] });
      void qc.invalidateQueries({ queryKey: keys.inspections(projectId) });
      invalidateEvidence(qc, projectId);
    },
  });
}

/** 검사 사진 주소와 결과 파일 주소. 결과 파일은 `version`이 바뀔 때만 다시 만든다. */
export function useInspectionUrls(projectId: string, runId: string, version: string) {
  const api = useApi();
  const csv = useMemo(() => {
    void version;
    return api.inspectionCsvUrl(projectId, runId);
  }, [api, projectId, runId, version]);
  const image = useCallback(
    (rowId: number, overlay: boolean, size?: number) =>
      api.inspectionImageUrl(projectId, runId, rowId, overlay, size),
    [api, projectId, runId],
  );
  return { csv, image };
}

export function useCopyInspection(projectId: string, runId: string) {
  const api = useApi();
  return useMutation({
    mutationFn: (folder: string) => api.copyInspection(projectId, runId, folder),
  });
}

/** 사진 한 장의 라벨을 PNG 또는 LabelMe JSON으로 내려받는다. */
export function useExportMask(projectId: string) {
  const api = useApi();
  return useMutation({
    mutationFn: (v: { photoId: string; format: MaskExportFormat }) =>
      api.exportMask(projectId, v.photoId, v.format),
  });
}

/* ---------- 모델 패키지 ---------- */
export function useBuildModelPackage(projectId: string) {
  const api = useApi();
  return useMutation({
    mutationFn: (signal?: AbortSignal) => api.buildModelPackage(projectId, signal),
  });
}

/* ---------- 고급 학습 · 모델 · 후보 시험 ---------- */
export function useTrainingCatalogue(projectId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: keys.catalogue(projectId),
    queryFn: () => api.getTrainingCatalogue(projectId),
    enabled,
    staleTime: 60_000,
  });
}

export function useModels(projectId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: keys.models(projectId),
    queryFn: () => api.listModels(projectId),
    enabled,
  });
}

/** 학습을 시작하기 전의 GPU 메모리 점검 (학습을 접수하지 않는다) */
export function usePreflightTraining(projectId: string) {
  const api = useApi();
  return useMutation({
    mutationFn: (v: { speed: Speed; advanced?: AdvancedOptions }) =>
      api.preflightTraining(projectId, v.speed, v.advanced),
  });
}

/** 후보 시험의 후보 하나가 걸릴 시간 어림 */
export function useCandidateEstimates(projectId: string, candidates: AdvancedOptions[] | null) {
  const api = useApi();
  return useQueries({
    queries: (candidates ?? []).map((options) => ({
      queryKey: ['candidateEstimate', projectId, options] as const,
      queryFn: () => api.estimateCandidate(projectId, options),
      staleTime: 60_000,
    })),
  });
}

/** 모델에 이름·메모를 붙인다 */
export function useDescribeModel(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { modelId: string; name: string | null; note: string | null }) =>
      api.describeModel(projectId, v.modelId, { name: v.name, note: v.note }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.models(projectId) }),
  });
}

export function useSetActiveModel(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (modelId: string) => api.setActiveModel(projectId, modelId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
      void qc.invalidateQueries({ queryKey: ['inspectionFolders', projectId] });
    },
  });
}

/** 후보 시험 하나의 진행. 진행 중이면 2초마다 서버에 묻고, 끝나면 모델 목록과 프로젝트를 다시 읽는다. */
export function useSearch(projectId: string, searchId: string | null | undefined) {
  const api = useApi();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: keys.search(projectId, searchId ?? 'none'),
    queryFn: () => api.getSearch(projectId, searchId as string),
    enabled: Boolean(searchId),
    refetchInterval: (q) => (q.state.data && !isActiveSearch(q.state.data.state) ? false : 2000),
  });
  const state = query.data?.state;
  useEffect(() => {
    if (state && !isActiveSearch(state)) {
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    }
  }, [qc, projectId, state]);
  return query;
}

export function useStartSearch(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { input: SearchInput; key: string }) =>
      api.startSearch(projectId, v.input, v.key),
    onSuccess: (job) => {
      qc.setQueryData(keys.search(projectId, job.id), job);
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    },
  });
}

export function useCancelSearch(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (searchId: string) => api.cancelSearch(projectId, searchId),
    onSuccess: (job) => qc.setQueryData(keys.search(projectId, job.id), job),
  });
}

/** 모델 비교. 서버가 작업으로 넘기면(202) stage가 기다림·채점 중을 알린다. */
export function useCompareModels(projectId: string) {
  const api = useApi();
  const [stage, setStage] = useState<EvaluationStage | null>(null);
  const mutation = useMutation({
    mutationFn: (ids: string[]) => api.compareModels(projectId, ids, setStage),
    onSettled: () => setStage(null),
  });
  return { ...mutation, stage };
}

/**
 * 학습 중인 모델·사용 중인 모델의 학습 자료와 지금 사진·이름표의 차이.
 * 학습 중에는 고치는 대로 늘어나므로 pollMs마다 다시 묻는다.
 */
export function useInputChanges(projectId: string, enabled = true, pollMs?: number) {
  const api = useApi();
  return useQuery({
    queryKey: ['inputChanges', projectId],
    queryFn: () => (api.getInputChanges as NonNullable<typeof api.getInputChanges>)(projectId),
    enabled: enabled && Boolean(api.getInputChanges),
    staleTime: 0,
    ...(pollMs ? { refetchInterval: pollMs } : {}),
  });
}

/** 현재 이름표로 다시 평가한 기록 (최신 순) */
export function useReevaluations(projectId: string, modelId: string | null, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: ['reevaluations', projectId, modelId ?? 'none'],
    queryFn: () => api.evaluations!.list(projectId, modelId as string),
    enabled: enabled && Boolean(api.evaluations && modelId),
  });
}

/** 현재 이름표로 다시 평가. 큰 프로젝트는 작업으로 넘어가므로 stage로 기다림·채점 중을 알린다. */
export function useReevaluate(projectId: string, modelId: string | null) {
  const api = useApi();
  const qc = useQueryClient();
  const [stage, setStage] = useState<EvaluationStage | null>(null);
  const mutation = useMutation({
    mutationFn: () => api.evaluations!.run(projectId, modelId as string, setStage),
    onSuccess: (item) =>
      qc.setQueryData<Reevaluation[]>(['reevaluations', projectId, modelId ?? 'none'], (old) => [
        item,
        ...(old ?? []).filter((x) => x.id !== item.id),
      ]),
    onSettled: () => setStage(null),
  });
  return { ...mutation, stage };
}
