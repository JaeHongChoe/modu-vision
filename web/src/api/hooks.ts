import { askAgainIn } from './keptFigures';
import { notInTime, PREPARATION_WAIT } from './recordPreparation';
import { refusalCode, useOnePress } from './useOnePress';
import { isUnknownOutcome } from './unknownOutcome';
import { decodeMask, maskSource } from '../components/maskImage';
import { sameMask } from '../domain/mask';
import {
  continues,
  isMaskStep,
  MaskRefusedLater,
  MaskStoredBefore,
  type MaskAttempt,
  type SavedMask,
} from './maskOutcome';
import type { RemovalSummary } from './generated';
import { useMutationWithError, useSaveMutation } from './saveMutation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  replaceEqualDeep,
  skipToken,
  useIsMutating,
  useQueryClient,
  type InfiniteData,
  type Query,
  type QueryClient,
  type QueryKey,
} from '@tanstack/react-query';
import {
  beginRequest,
  rereadAfterWrite,
  storeRead,
  storeRows,
  storeWrite,
  useInfiniteQuery,
  useMutation,
  useQueries,
  useQuery,
  useWaitingQuery,
  voidAfterWrite,
} from './cacheWrite';
import type { DuplicateChoice } from '../domain/dataset';
import { trainingInProgress } from '../domain/tasks';
import { REREAD_LIMIT_MS, within } from '../domain/within';
import type { OverrideInput } from './anomaly';
import type { DesignationInput } from './designation';
import { common, detection, segmentation, board } from '../messages';
import { useApi } from './context';
import { keepLoadedSharing, useDatasetMore } from './datasetHooks';
import { evaluationChartsKey } from './evaluationCharts';
import { dropRoutingForecast } from './routingForecast';
import {
  isOpenRun,
  sameInspectionChoice,
  type DecisionGuard,
  type InspectionArchiveFilter,
  type InspectionChoice,
  type InspectionRow,
  type InspectionRowPage,
  type InspectionRun,
  type InspectionSource,
  type InspectionVerdict,
} from './inspection';
import type { MaskEdit, MaskExportFormat } from './segmentation';
import {
  isActiveSearch,
  type AdvancedOptions,
  type ModelDescriptionPatch,
  type SearchInput,
} from './training';
import { ApiError } from './types';
import { isRevisionConflict, storageWarning } from './errors';
import { inspectionInterval } from './inspectionPolling';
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
  WrongPhoto,
  CreateProjectInput,
  TrainingJob,
  EvaluationStage,
  Reevaluation,
  FieldSettingsChange,
  PassTargetsChange,
  Project,
  ProjectSummary,
} from './types';

/** 화면이 읽는 모든 서버 데이터는 이 파일의 훅을 거친다. */
export const keys = {
  projects: ['projects'] as const,
  sample: ['sample'] as const,
  project: (id: string) => ['project', id] as const,
  dataset: (id: string) => ['dataset', id] as const,
  draftExamples: (id: string) => ['label-drafts', id, 'examples'] as const,
  labelClaim: (id: string) => ['review-queue', id, 'label-claim'] as const,
  photoMatches: (id: string) => ['organize', id, 'match'] as const,
  plan: (id: string, speed: Speed) => ['plan', id, speed] as const,
  job: (id: string) => ['job', id] as const,
  results: (id: string) => ['results', id] as const,
  resultsChecking: (id: string) => ['results-checking', id] as const,
  samples: (id: string) => ['samples', id] as const,
  catalogue: (id: string) => ['catalogue', id] as const,
  models: (id: string) => ['models', id] as const,
  modelTiming: (projectId: string, modelId: string) => ['modelTiming', projectId, modelId] as const,
  designations: (id: string) => ['designations', id] as const,
  designationPreview: (id: string, modelId: string) => ['designationPreview', id, modelId] as const,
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
  return useSaveMutation({
    mutationFn: ({
      photoId,
      groupKey,
      expectedGroupKey,
    }: {
      photoId: string;
      groupKey: string | null;
      expectedGroupKey: string | null;
    }) => {
      if (!api.setAnomalyGroup) throw new ApiError('not-available', common.soon);
      return api.setAnomalyGroup(projectId, photoId, groupKey, expectedGroupKey);
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'group_key_changed')
        void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
    },
    onSuccess: (dataset) => {
      storeWrite(qc, keys.dataset(projectId), dataset);
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
    },
  });
}

type AnomalyChange =
  | { threshold: number | null; expectedRevision?: string }
  | { modelId: string; override: OverrideInput };

export function useAnomalyChange(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: (change: AnomalyChange) => {
      if ('override' in change && api.setAnomalyOverride)
        return api.setAnomalyOverride(projectId, change.modelId, change.override);
      if ('threshold' in change && api.setAnomalyThreshold)
        return api.setAnomalyThreshold(projectId, change.threshold, change.expectedRevision);
      throw new ApiError('not-available', common.soon);
    },
    onSuccess: () => dropRoutingForecast(qc, projectId),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      return qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

/** 담당자: 놓친 불량 비율 목표·확인할 양품 비율. 저장 뒤 결과(자동 합격 근거)를 다시 읽는다. */
export function usePassTargets(projectId: string, revision: Project['policyRevision']) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (targets: PassTargetsChange) => {
      if (!api.setPassTargets) throw new ApiError('not-available', common.soon);
      return api.setPassTargets(projectId, targets, revision);
    },
    onSuccess: (project, { fieldSettings }) => {
      storeWrite(qc, keys.project(projectId), project);
      if (fieldSettings) {
        const { fieldAuditPercent, fieldPendingHours, goodOnlyStartingMode } = fieldSettings;
        storeWrite(qc, ['fieldSettings', projectId], {
          fieldAuditPercent,
          fieldPendingHours,
          goodOnlyStartingMode,
        });
      }
      void qc.invalidateQueries({ queryKey: ['home'] });
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
    },
  });
}

/** 충돌한 초안은 목표와 표본, 두 사람 확인 설정을 함께 읽은 뒤에만 교체한다. */
export function useReloadPassCriteria(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      Promise.all([
        api.getProject(projectId),
        api.getFieldSettings?.(projectId),
        api.projectAccess?.checkSettings?.(projectId),
      ]),
    onSuccess: ([project, field, second]) => {
      storeWrite(qc, keys.project(projectId), project);
      if (field) storeWrite(qc, ['fieldSettings', projectId], field);
      if (second) storeWrite(qc, ['access', projectId, 'second-check'], second);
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
    mutationFn: (settings: FieldSettingsChange) => {
      if (!api.setFieldSettings) throw new ApiError('not-available', common.soon);
      return api.setFieldSettings(projectId, settings);
    },
    onSuccess: (saved) => storeWrite(qc, ['fieldSettings', projectId], saved),
    onError: () => void qc.invalidateQueries({ queryKey: ['fieldSettings', projectId] }),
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

/**
 * 판정 기준(reviewThreshold)을 바꾼다. null이면 서버 기본값. 결과는 모델의 기존 점수로 다시 계산된다.
 * 서버가 답하면 바로 알린다. mutate에 넘긴 콜백은 새 결과를 다 읽은 뒤에 불리고, 그 사이 카드가 다시 만들어지면 불리지 않는다.
 */
export function useReviewThreshold(
  projectId: string,
  expectedRevision: string | undefined,
  tell: {
    saved: (threshold: number | null, refusal?: string) => void;
    failed: (error: Error) => void;
  },
) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (threshold: number | null) => {
      if (!api.setAnomalyThreshold) throw new ApiError('not-available', common.soon);
      return api.setAnomalyThreshold(projectId, threshold, expectedRevision);
    },
    onSuccess: (refusal, threshold) => {
      dropRoutingForecast(qc, projectId);
      tell.saved(threshold, refusal || undefined);
    },
    onError: (error) => tell.failed(error),
    // 거절(다른 곳에서 먼저 바뀜)돼도 최신 기준을 다시 읽는다. 그래프는 새 결과가 준비된 뒤에 읽는다.
    onSettled: async () => {
      void rereadAfterWrite(qc, keys.project(projectId));
      await rereadAfterWrite(qc, keys.results(projectId));
      void rereadAfterWrite(qc, keys.models(projectId));
      void qc.invalidateQueries({ queryKey: ['home'] });
      void qc.invalidateQueries({ queryKey: evaluationChartsKey(projectId) });
    },
  });
}

/* ---------- 프로젝트 ---------- */
const previewKey = ['today-first-projects'] as const;

/** 이번에 연 오늘 화면에만 첫 쪽을 알린다. 권한·관리 작업이 쓰는 전체 목록에 섞지 않는다. */
export function useFirstProjects() {
  const preview = useQuery<ProjectSummary[]>({
    queryKey: previewKey,
    queryFn: skipToken,
    gcTime: 0,
  });
  return preview.isFetchedAfterMount ? preview.data : undefined;
}

export function useProjects() {
  const api = useApi();
  const cache = useQueryClient();
  return useQuery<ProjectSummary[]>({
    queryKey: keys.projects,
    retry: (_, error) => notInTime(error),
    retryDelay: PREPARATION_WAIT,
    refetchInterval: ({ state }) => {
      const times = state.data?.map((p) => p.readAt) ?? [];
      if (times.some(Boolean)) return askAgainIn(15_000, times, state.dataUpdatedAt);
      // 오늘 요약이 없는 어댑터에서도 학습을 마치면 이어하기 줄을 바꾼다.
      return !api.site?.getHome &&
        state.data?.some((p) => {
          const training = p.lastTraining?.state;
          return training === 'queued' || training === 'running' || training === 'stopping';
        })
        ? 15_000
        : false;
    },
    queryFn: (context) => {
      if (!cache.getQueryState(previewKey)) return api.listProjects();
      const { signal } = context;
      return api.listProjects({
        signal,
        first: (rows) => {
          if (!signal.aborted) cache.setQueryData(previewKey, rows);
        },
      });
    },
  });
}

export function useSampleInfo() {
  const api = useApi();
  return useQuery({ queryKey: keys.sample, queryFn: () => api.getSampleInfo() });
}

export function useCreateProject() {
  const api = useApi();
  const qc = useQueryClient();
  const press = useOnePress('프로젝트 만들기가');
  const mutation = useMutation({
    mutationFn: (input: CreateProjectInput) =>
      press.send(
        input,
        ({ key }) => api.createProject(input, key),
        async () => {
          await qc.refetchQueries({ queryKey: keys.projects });
          return undefined;
        },
      ),
    onSuccess: (p) => {
      storeWrite(qc, keys.project(p.id), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
  return { ...mutation, checking: press.checking };
}

export function useRenameProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; name: string; expectedName: string }) =>
      api.renameProject(v.id, v.name, v.expectedName),
    onError: () => qc.invalidateQueries({ queryKey: keys.projects }),
    onSuccess: (p) => {
      storeWrite(qc, keys.project(p.id), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useDeleteProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, seen }: { id: string; seen: RemovalSummary }) => api.deleteProject(id, seen),
    onError: () => qc.invalidateQueries({ queryKey: keys.projects }),
    onSuccess: (_r, { id }) => {
      qc.removeQueries({ queryKey: keys.project(id) });
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useSetNormalLabel(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      label,
      revision,
      misses,
    }: {
      label: string | null;
      revision: string | null;
      misses?: number;
    }) => api.setNormalLabel(projectId, label, revision, misses),
    // 저장하지 못한 설정을 자동으로 다시 보내지 않는다. 다음 조작 전에 다른 창의 선택과 지금의 이름표를 읽는다.
    onError: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: keys.project(projectId) }),
        qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
      ]),
    onSuccess: (p) => {
      storeWrite(qc, keys.project(projectId), p);
      // 본 번호 그대로 저장했으므로 화면의 이름표는 저장한 뒤의 번호에서도 같다.
      storeWrite<Dataset>(qc, keys.dataset(projectId), (d) =>
        d?.kind === 'classification' && p.settingsRevision
          ? { ...d, settingsRevision: p.settingsRevision }
          : d,
      );
      void qc.invalidateQueries({ queryKey: keys.projects });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.designations(projectId) });
      void qc.invalidateQueries({ queryKey: ['inspectionRegion', projectId] });
      void qc.invalidateQueries({ queryKey: ['operations-status', projectId] });
    },
  });
}

export function useSetDirectionEnabled(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (enabled: boolean) => api.setDirectionEnabled(projectId, enabled),
    onError: () => qc.invalidateQueries({ queryKey: keys.project(projectId) }),
    onSuccess: (p) => {
      storeWrite(qc, keys.project(projectId), p);
      void qc.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

export function useCreateSampleProject() {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.createSampleProject(),
    onSuccess: (p) => storeWrite(qc, keys.project(p.id), p),
  });
}

export function useProject(
  id: string | undefined,
  options?: { retryStorageWarning?: boolean; watchModels?: boolean },
) {
  const api = useApi();
  return useQuery({
    queryKey: keys.project(id ?? ''),
    queryFn: () => api.getProject(id as string),
    enabled: id !== undefined,
    refetchInterval: (q) => {
      if (options?.retryStorageWarning && storageWarning(q.state.error)) return 2000;
      if (q.state.data?.passState === 'unknown') return 5000; // 평가가 끝나면 상태를 바로 보인다
      if (!options?.watchModels || !q.state.data) return false;
      return trainingInProgress(q.state.data) ? 5000 : 20_000;
    },
  });
}

export function useMarkStep(id: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (step: Step) => api.markStep(id, step),
    onSuccess: (p) => storeWrite(qc, keys.project(id), p),
  });
}

/* ---------- 사진과 이름표 ---------- */
export function useDataset(projectId: string, targetPhoto?: string, enabled = true) {
  return useEditorDataset(projectId, targetPhoto, enabled).query;
}

/** 등록 순서를 유지하며 한 쪽만 읽습니다. 편집기에서 받아 둔 이름표별 일부 사진과 섞지 않습니다. */
export function usePhotoPage(projectId: string, offset: number, limit: number) {
  const read = useApi().getPhotoPage;
  const full = useDataset(projectId, undefined, !read);
  const part = useQuery({
    queryKey: ['photoPage', projectId, offset, limit],
    queryFn: async () => ({ ...(await read!(projectId, offset, limit)), projectId, offset }),
    enabled: !!read,
    placeholderData: (previous) => (previous?.projectId === projectId ? previous : undefined),
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const dataset = read ? part.data?.dataset : full.data;
  const first = read ? (part.data?.offset ?? 0) : offset;
  const all = dataset
    ? Array.isArray(dataset.photos)
      ? dataset.photos
      : Object.values(dataset.photos)
    : [];
  return {
    query: read ? part : full,
    dataset,
    photos: read ? all : all.slice(first, first + limit),
    total: part.data?.total ?? all.length,
    first,
    pending: !!read && part.isPlaceholderData,
  };
}

export function useEditorDataset(projectId: string, targetPhoto?: string, enabled = true) {
  const api = useApi();
  const query = useQuery({
    queryKey: keys.dataset(projectId),
    queryFn: () => api.getDataset(projectId, targetPhoto),
    enabled,
    // 검출·분할: 첫 쪽만 다시 읽어도 받아 둔 뒤쪽 사진을 이어 둔다 (datasetHooks)
    structuralSharing: keepLoadedSharing,
  });
  const more = useDatasetMore(projectId, enabled ? query.data : undefined);
  return { query, more };
}

type PhotoAction = keyof typeof board.outcomeUnknown;
/** 사진 작업의 결과나 바뀐 목록을 확인하지 못했다. 목록을 다시 읽을 때까지 화면에 남는다. */
type UnreadOutcome = { message: string; lists: QueryKey[] };
const outcomeKey = (projectId: string) => ['photoOutcome', projectId] as const;

/** 목록을 다시 읽어도 REREAD_LIMIT_MS보다 오래 기다리지 않는다. 읽기는 계속되어, 늦은 답도 화면의 목록을 새로 한다. */
export const inTime = async (reading: Promise<unknown>): Promise<void> => {
  await within(REREAD_LIMIT_MS, () => reading);
};

/** 화면에 있는 목록이 모두 새 답을 받았는가. 화면에 하나도 없으면 null */
function listsRead(qc: QueryClient, lists: readonly QueryKey[]): boolean | null {
  const shown = lists.flatMap((queryKey) =>
    qc.getQueryCache().findAll({ queryKey, type: 'active' }),
  );
  if (!shown.length) return null;
  return shown.every(({ state }) => state.status === 'success' && !state.isInvalidated);
}

const readPhotoLists = (qc: QueryClient, projectId: string, lists: readonly QueryKey[]) =>
  inTime(
    Promise.all(
      [
        ...lists,
        keys.dataset(projectId),
        ['organize', projectId],
        keys.project(projectId),
        ['plan', projectId],
      ].map((queryKey) => qc.invalidateQueries({ queryKey })),
    ),
  );

/** 화면에 남는 안내(PhotoOutcomeNotice)가 이미 말하는 오류인가 */
export const saidInOutcome = (error: unknown): boolean =>
  error instanceof ApiError &&
  (error.code === 'photo_outcome_unknown' || error.code === 'photo_list_unread');

/** 작업을 끝내기 전에 목록을 이미 다시 읽은(읽으려 한) 오류인가 */
export const readAlready = (error: unknown): boolean =>
  saidInOutcome(error) || (error instanceof ApiError && error.code === 'photo_list_refreshed');

/**
 * 답을 잃은 사진 작업은 목록을 다시 읽고 끝난다. 목록이 정말 새 답을 받았을 때만 다시 읽었다고 말한다. 정한 시간 안에
 * 읽지 못하면 되었는지도 실패했는지도 말하지 않고, 목록을 다시 읽는 단추가 있는 안내를 남긴다. 다시 보내기는 권하지
 * 않는다: 먼저 보낸 것이 저장되었으면 서버가 거절하고, 그 거절은 실패로 읽힌다.
 * lists: 이 작업의 결과가 보이는 목록
 */
export function usePhotoWrite(
  projectId: string,
  action: PhotoAction,
  lists: readonly QueryKey[] = [keys.dataset(projectId)],
) {
  const qc = useQueryClient();
  const leave = (code: string, message: string) => {
    qc.setQueryData<UnreadOutcome>(outcomeKey(projectId), { message, lists: [...lists] });
    return new ApiError(code, message);
  };
  return async <T>(write: () => Promise<T>) => {
    try {
      return await write();
    } catch (error) {
      if (error instanceof ApiError && error.code === 'photo_list_unread') {
        void readPhotoLists(qc, projectId, lists);
        throw leave(error.code, error.message);
      }
      if (!isUnknownOutcome(error)) throw error;
      await readPhotoLists(qc, projectId, lists);
      if (listsRead(qc, lists)) throw new ApiError('photo_list_refreshed', board.refreshed);
      throw leave('photo_outcome_unknown', board.outcomeUnknown[action]);
    }
  };
}

/** 결과를 확인하지 못한 사진 작업의 안내와, 목록을 다시 읽는 단추 */
export function usePhotoOutcome(projectId: string) {
  const qc = useQueryClient();
  const queryKey = outcomeKey(projectId);
  const outcome = useQuery<UnreadOutcome | null>({
    queryKey,
    queryFn: () => null,
    enabled: false,
  }).data;
  const reading = useMutation({
    mutationFn: async ({ lists }: UnreadOutcome) => {
      await readPhotoLists(qc, projectId, lists);
      if (listsRead(qc, lists) === false)
        throw new ApiError('photo_list_unread', common.loadFailedTitle);
    },
    // 읽는 사이에 남은 다른 작업의 안내는 지우지 않는다.
    onSuccess: (_, read) =>
      qc.setQueryData(queryKey, (now?: UnreadOutcome | null) => (now === read ? null : now)),
  });
  return { outcome: outcome ?? null, reading };
}

function useDatasetMutation<V>(projectId: string, fn: (v: V) => Promise<Dataset>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onError: async (err) => {
      if (!(err instanceof ApiError && err.code === 'photo_selection_changed')) return;
      await inTime(
        Promise.all(
          [keys.dataset(projectId), keys.photoMatches(projectId)].map((queryKey) =>
            qc.invalidateQueries({ queryKey }),
          ),
        ),
      );
    },
    onSuccess: (d) => {
      storeWrite(qc, keys.dataset(projectId), d);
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
export function useLoadBin(projectId: string, target?: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ bin, count }: { bin: string; count: number | 'all' }) => {
      if (!api.loadBin) return null;
      return api.loadBin(projectId, bin, count, target);
    },
    onSuccess: (d) => {
      if (d) storeWrite(qc, keys.dataset(projectId), d);
    },
  });
}

/** lists: 옮긴 결과가 보이는 목록이 사진 화면의 것이 아닐 때 */
export function useMovePhotos(projectId: string, lists?: readonly QueryKey[]) {
  const write = usePhotoWrite(projectId, 'move', lists);
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: {
      ids: string[];
      target: string;
      onProgress?: (done: number, total: number) => void;
      revisions?: Record<string, number>;
      expectedNormal?: boolean;
    }) =>
      write(() =>
        api.movePhotos(projectId, v.ids, v.target, v.onProgress, v.revisions, v.expectedNormal),
      ),
    onSuccess: (d) => {
      storeWrite(qc, keys.dataset(projectId), d);
      void qc.invalidateQueries({ queryKey: keys.labelClaim(projectId) });
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
    },
    // 칸별 수가 그대로여도 검색한 뒷장의 판은 바뀌었을 수 있다.
    onError: async (error) => {
      if (readAlready(error)) return;
      const reading = Promise.all([
        qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
        // 다른 사람이 양품 이름을 바꾼 사이에 보낸 이동은 칸과 양품 지정이 함께 바뀐다.
        ...(error instanceof ApiError &&
        ['label_name_used', 'label_role_changed'].includes(error.code)
          ? [qc.invalidateQueries({ queryKey: keys.project(projectId) })]
          : []),
        ...(isRevisionConflict(error)
          ? [qc.invalidateQueries({ queryKey: keys.photoMatches(projectId) })]
          : []),
      ]);
      await inTime(reading);
    },
  });
}

export function useRemovePhotos(projectId: string) {
  const write = usePhotoWrite(projectId, 'remove');
  const api = useApi();
  return useDatasetMutation(projectId, (revisions: Record<string, number>) =>
    write(() => api.removePhotos(projectId, Object.keys(revisions), revisions)),
  );
}

export function useDuplicates(projectId: string) {
  const api = useApi();
  return useQuery({
    queryKey: ['duplicates', projectId],
    queryFn: () => api.listDuplicates(projectId),
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    gcTime: 0,
    retry: false,
  });
}

export function useRemoveDuplicates(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: (choice: DuplicateChoice) => api.removeDuplicates(projectId, choice),
    onSuccess: (r) => {
      storeWrite(qc, keys.dataset(projectId), r.dataset);
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
      void qc.invalidateQueries({ queryKey: ['duplicates', projectId] });
    },
    onError: () => qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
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

/** 저장 직전의 응답이 새 초안 시험 결과나 확인한 사진 수를 덮지 않게 한다. */
async function refreshDraftExamples(qc: QueryClient, projectId: string) {
  const queryKey = keys.draftExamples(projectId);
  await qc.cancelQueries({ queryKey });
  await qc.invalidateQueries({ queryKey });
}

/**
 * 충돌한 사진까지 새로 읽는다. 이전 목록의 뒤쪽은 최신 상태의 근거가 아니다.
 * accept가 거절한 답은 화면의 목록에 넣지 않는다: 부른 쪽이 더 기다리지 않는 답은 그 사이의 저장보다 오래되었을 수 있다.
 */
function useReadEditedPhoto(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useCallback(
    async (photoId: string, accept?: (latest: Dataset) => boolean) => {
      const key = keys.dataset(projectId);
      await qc.cancelQueries({ queryKey: key });
      const since = beginRequest();
      const latest = await api.getDataset(projectId, photoId);
      if (accept && !accept(latest)) return false;
      storeRead(qc, key, since, latest);
      void refreshDraftExamples(qc, projectId);
      return (
        (latest.kind === 'detection' || latest.kind === 'segmentation') &&
        latest.photos.some((p) => p.id === photoId)
      );
    },
    [api, projectId, qc],
  );
}

/** 다시 보낸 저장은 보내기와 그 뒤의 읽기를 합쳐 한 번의 한도로 기다린다. */
export const resendLimit = () => performance.now() + REREAD_LIMIT_MS;
const left = (until: number) => Math.max(0, until - performance.now());

/** REREAD_LIMIT_MS 안에 읽은 사진만 목록에 넣는다. 그 뒤에 온 답은 onLate에만 주고, 부른 쪽은 undefined를 받는다. */
function useReadOrGiveUp(projectId: string) {
  const read = useReadEditedPhoto(projectId);
  return useCallback(
    (photoId: string, onLate: (latest: Dataset) => void, until?: number) =>
      within(until === undefined ? REREAD_LIMIT_MS : left(until), (late) =>
        read(photoId, (latest) => {
          if (late()) onLate(latest);
          return !late();
        }),
      ),
    [read],
  );
}

/** 사진을 다시 읽어 목록에 넣는다. 정한 시간 안에 읽지 못하면 false다. */
export function useReadPhotoInTime(projectId: string) {
  const read = useReadOrGiveUp(projectId);
  return useCallback(
    async (photoId: string, onLate: (latest: Dataset) => void, until?: number): Promise<boolean> =>
      (await read(photoId, onLate, until).catch(() => false)) ?? false,
    [read],
  );
}

/** 보조 도구가 뒤에서 하는 다시 읽기. 기다리는 단추나 문장이 없어 늦은 답도 목록에 넣는다. */
export function useReloadEditedPhoto(projectId: string) {
  const read = useReadEditedPhoto(projectId);
  return useMutation({ mutationFn: (photoId: string) => read(photoId) });
}

/**
 * 사람이 누른 `다시 불러오기`. 정한 시간 안에 읽지 못하면 실패로 끝나 단추를 다시 누를 수 있다. 늦은 답은 onLate에만
 * 준다. 다른 사진에 보류 중인 변경은 그대로 둔다.
 */
export function useReloadInTime(
  projectId: string,
  onLate: (photoId: string, latest: Dataset) => void,
) {
  const read = useReadOrGiveUp(projectId);
  return useMutation({
    mutationFn: async (photoId: string) => {
      const found = await read(photoId, (latest) => onLate(photoId, latest));
      if (found === undefined) throw new ApiError('reload_unanswered', common.loadFailedTitle);
      return found;
    },
  });
}

/** 목록에 있는 그 사진의 저장 번호가 이 답의 것보다 큰가. 사진마다 서버가 번호를 올린다. */
export const newerPhoto = (photoId: string, revision: number | undefined) => (kept: Dataset) => {
  const now =
    kept.kind === 'detection'
      ? kept.annotations[photoId]
      : kept.kind === 'segmentation'
        ? kept.masks[photoId]
        : undefined;
  return (now?.revision ?? 0) > (revision ?? Infinity);
};

/**
 * 저장한 사진 한 장의 답을 목록에 얹는다. 가고 있던 목록 읽기는 storeWrite가 끝내고 다시 읽는다. totals는 그 답에 실려 온 전체
 * 집계다: 사진의 번호가 아니라 저장을 보낸 차례로 정하므로, 늦은 답은 그 사진의 표시만 바꾸고 집계는 다시 읽는다 (V45).
 */
function putSaved(
  qc: QueryClient,
  projectId: string,
  put: (d: Dataset) => Dataset,
  newer: (d: Dataset) => boolean,
  totals?: (d: Dataset) => Dataset,
) {
  const queryKey = keys.dataset(projectId);
  storeWrite<Dataset>(qc, queryKey, (previous) => previous && put(previous), {
    newer,
    ...(totals && { totals }),
  });
  void qc.invalidateQueries({ queryKey: keys.photoMatches(projectId) });
  void qc.invalidateQueries({ queryKey: ['organize', projectId, 'facets'] });
}

/**
 * 사진 한 장의 저장된 박스를 목록에 넣고, 그 저장으로 달라지는 것을 다시 읽게 한다. 준비 상태를 함께 받지 못했으면
 * 목록도 다시 읽는다.
 */
function putAnnotation(
  qc: QueryClient,
  projectId: string,
  photoId: string,
  annotation: Annotation,
  counted?: Pick<Extract<Dataset, { kind: 'detection' }>, 'readiness'>,
) {
  putSaved(
    qc,
    projectId,
    (previous) =>
      previous.kind === 'detection'
        ? { ...previous, annotations: { ...previous.annotations, [photoId]: annotation } }
        : previous,
    newerPhoto(photoId, annotation.revision),
    counted && ((d) => (d.kind === 'detection' ? { ...d, ...counted } : d)),
  );
  if (!counted) void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
  void qc.invalidateQueries({ queryKey: ['plan', projectId] });
  if (annotation.reviewed) void qc.invalidateQueries({ queryKey: keys.labelClaim(projectId) });
  void refreshDraftExamples(qc, projectId);
  // 사전 박스 검수는 사진의 최신 리비전으로 보낸다.
  void qc.invalidateQueries({ queryKey: ['prelabelPhoto', projectId, photoId] });
}

/** 기다림이 끝난 뒤에 안 저장. 그 사이에 더 새로운 저장이 목록에 들어왔으면 덮지 않는다. */
function putLateAnnotation(...args: Parameters<typeof putAnnotation>) {
  const [qc, projectId, photoId, annotation] = args;
  const known = qc.getQueryData<Dataset>(keys.dataset(projectId));
  const newest = known?.kind === 'detection' ? known.annotations[photoId]?.revision : undefined;
  // 늦게 온 답은 그 뒤의 저장보다 옛것일 수 있다.
  if (newest !== undefined && annotation.revision !== undefined && annotation.revision < newest)
    return;
  putAnnotation(...args);
}

/** 저장의 답은 잃었지만 저장된 것을 뒤늦게 알았다. 그 사진의 박스만 목록에 넣는다. */
export function useFoundAnnotation(projectId: string) {
  const qc = useQueryClient();
  return useCallback(
    (photoId: string, annotation: Annotation) =>
      putLateAnnotation(qc, projectId, photoId, annotation),
    [qc, projectId],
  );
}

export function useSaveAnnotation(projectId: string) {
  const readPhoto = useReadPhotoInTime(projectId);
  const api = useApi();
  const qc = useQueryClient();
  const key = keys.dataset(projectId);
  return useMutation({
    mutationFn: async ({
      photo,
      annotation,
      onLate,
      until,
    }: {
      photo: Photo;
      annotation: Annotation;
      /** 다시 보낸 저장이다: 이때(performance.now)까지만 저장과 그 뒤의 읽기를 기다린다 */
      until?: number | undefined;
      /** 거절된 뒤의 읽기가 기다린 시간을 넘겨 온 답 */
      onLate: (latest: Dataset) => void;
    }) => {
      const write = () => api.saveAnnotation(projectId, photo, annotation);
      await qc.cancelQueries({ queryKey: key });
      try {
        if (until === undefined) return await write();
        const answer = await within(left(until), async (late) => {
          const saved = await write();
          // 기다림이 끝난 뒤에 저장되었다고 답했다. 다시 읽은 것과 같이 그 사진의 박스만 목록에 넣는다.
          if (late()) putLateAnnotation(qc, projectId, photo.id, saved.annotation, saved);
          return saved;
        });
        if (!answer) throw new ApiError('unreachable', common.serverUnreachable);
        return answer;
      } catch (error) {
        if (!isRevisionConflict(error)) throw error;
        const found = await readPhoto(photo.id, onLate, until);
        if (!found) throw new ApiError('annotation_reload_failed', detection.reloadFailed);
        throw new ApiError(
          'revision_conflict',
          error.code === 'revision_required' ? error.message : detection.conflict,
        );
      }
    },
    onSuccess: ({ annotation, readiness }, { photo }) =>
      putAnnotation(qc, projectId, photo.id, annotation, { readiness }),
  });
}

/* ---------- 만들기 ---------- */
/** 사진 편집 중에는 이전 안내를 내리고, 저장된 변경만 10초마다 모아 다시 읽습니다.
 * 학습 화면은 이 답을 사용하지 않고 시작 전에 자체 점검을 합니다. */
export function usePhotoEvaluationSample(projectId: string, dataset: Dataset) {
  const api = useApi();
  const revision = useMemo(() => Symbol(projectId + dataset.kind), [projectId, dataset]);
  const { data, refetch, isFetching, isError } = useQuery({
    queryKey: ['photoEvaluationSample', projectId],
    gcTime: 0,
    queryFn: async () => ({
      revision,
      sample: (await api.getTrainingPlan(projectId, '빠르게')).evaluationSample ?? null,
    }),
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  });
  const last = useRef({ id: projectId, revision, at: Date.now() });
  useEffect(() => {
    if (last.current.id !== projectId) {
      last.current = { id: projectId, revision, at: Date.now() };
      return;
    }
    if (last.current.revision === revision || isFetching) return;
    const timer = window.setTimeout(
      () => {
        last.current = { id: projectId, revision, at: Date.now() };
        void refetch();
      },
      Math.max(0, last.current.at + 10_000 - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [projectId, revision, isFetching, refetch]);
  if (isError && !isFetching && last.current.revision === revision) return null;
  return data?.revision === revision ? data.sample : undefined;
}

export function useTrainingPlan(projectId: string, speed: Speed) {
  const api = useApi();
  const query = useQuery({
    queryKey: keys.plan(projectId, speed),
    queryFn: () => api.getTrainingPlan(projectId, speed),
    refetchOnMount: 'always',
    // 서버의 장치 확인 결과는 1분 동안 유지된다. 장치가 복구되면 현재 화면에서 다시 시작할 수 있다.
    refetchInterval: (q) => (q.state.data?.deviceProblem ? 60_000 : false),
  });
  // 편집 후 다시 들어올 때 캐시에는 이전 사진 수와 장치 상태가 남아 있습니다.
  return {
    data: query.isSuccess && query.fetchStatus === 'idle' ? query.data : undefined,
    isError: query.isError && !query.isFetching,
    error: query.error,
    refetch: query.refetch,
  };
}

/** 사람이 시작한 학습의 기록 (최근 것부터). 서버가 주지 않으면 비활성이다. */
export function useTrainingHistory(projectId: string, enabled = true) {
  const api = useApi();
  const size = 20;
  const [position, setPosition] = useState({ projectId, cursors: [] as string[] });
  const cursors = position.projectId === projectId ? position.cursors : [];
  const before = cursors.at(-1);
  const query = useQuery({
    queryKey: ['trainings', projectId, before] as const,
    queryFn: async () => {
      const rows = await api.getTrainingHistory!(projectId, size + 1, before);
      if (before && rows.some((row) => row.id === before))
        throw new ApiError('invalid_page', '이전 학습 기록을 불러오지 못했습니다.');
      return rows;
    },
    enabled: enabled && Boolean(api.getTrainingHistory),
    staleTime: 0,
    refetchInterval: 15_000,
  });
  const data = query.data?.slice(0, size);
  const next = query.data && query.data.length > size ? data?.at(-1)?.id : undefined;
  return {
    ...query,
    data,
    page: cursors.length + 1,
    newer: before ? () => setPosition({ projectId, cursors: cursors.slice(0, -1) }) : undefined,
    older: next ? () => setPosition({ projectId, cursors: [...cursors, next] }) : undefined,
  };
}

export function useStartTraining(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  const press = useOnePress('학습이');
  const mutation = useMutation({
    mutationFn: (options: TrainingOptions) =>
      press.send(
        [projectId, options],
        ({ key }) => api.startTraining(projectId, options, key),
        async () => {
          // 최근 학습은 다른 창에서 시작했을 수도 있다. 지금 상태를 보여 주되 요청 번호와 같다고 단정하지 않는다.
          await qc.refetchQueries({ queryKey: keys.project(projectId), exact: true });
          return undefined;
        },
      ),
    onSuccess: (job) => {
      storeWrite(qc, keys.job(job.id), job);
      refreshProject(qc, projectId);
    },
  });
  return { ...mutation, checking: press.checking };
}

function refreshProject(qc: QueryClient, projectId: string) {
  void qc.invalidateQueries({ queryKey: keys.project(projectId) });
  void qc.invalidateQueries({ queryKey: keys.projects });
}

/** 만들기 작업의 진행. 어댑터의 watch를 구독해 쿼리 캐시에 흘려 넣는다. */
export function useTrainingJob(jobId: string | undefined) {
  const [interrupted, setInterrupted] = useState<{ jobId: string; error: ApiError }>();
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
    return api.watchTrainingJob(
      jobId,
      (job: TrainingJob) => {
        setInterrupted(undefined);
        // 진행은 곧 다시 온다. 끝낸 첫 조회를 다시 읽지 않는다.
        storeWrite(qc, keys.job(jobId), job, { since: 'now', reread: false });
        if (job.status !== 'running' && job.status !== 'stopping') {
          refreshProject(qc, job.projectId);
          void qc.invalidateQueries({ queryKey: keys.catalogue(job.projectId) });
        }
      },
      (error) => setInterrupted({ jobId, error }),
    );
  }, [api, qc, jobId]);
  return {
    data: query.data,
    refetch: query.refetch,
    error: interrupted && interrupted.jobId === jobId ? interrupted.error : query.error,
  };
}

export function useCancelTraining(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.cancelTrainingJob(jobId),
    onSuccess: (job) => {
      storeWrite(qc, keys.job(job.id), job);
      refreshProject(qc, projectId);
    },
  });
}

/* ---------- 결과 ---------- */
export function useResults(projectId: string, enabled = true, modelId?: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useQuery({
    queryKey: modelId ? [...keys.results(projectId), 'model', modelId] : keys.results(projectId),
    queryFn: () => {
      let checked = false;
      const checking = (now: boolean) => qc.setQueryData(keys.resultsChecking(projectId), now);
      return api
        .getResults(
          projectId,
          () => {
            checked = true;
            checking(true);
          },
          modelId,
        )
        .finally(() => {
          checking(false);
          if (!checked) return;
          // 확인하는 동안 프로젝트와 모델 목록은 이 모델에 대해 아무 말도 하지 않는다.
          refreshProject(qc, projectId);
          void qc.invalidateQueries({ queryKey: keys.catalogue(projectId) });
          void qc.invalidateQueries({ queryKey: ['evaluationCharts', projectId] });
        });
    },
    enabled,
  });
}

/** 서버가 결과를 내기 전에 사진을 학습 당시 기록과 비교하는 중인가 (사진이 많은 모델을 처음 열 때) */
export function useResultsChecking(projectId: string) {
  return useQuery({
    queryKey: keys.resultsChecking(projectId),
    queryFn: () => false,
    enabled: false,
    initialData: false,
  }).data;
}

export function useResolveWrongPhoto(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutationWithError({
    mutationFn: (v: {
      wrongId: string;
      action: WrongAction;
      correction?: WrongPhoto['correction'];
    }) => api.resolveWrongPhoto(projectId, v.wrongId, v.action, v.correction),
    onSuccess: (r) => {
      storeWrite(qc, keys.results(projectId), r);
      void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    },
    onError: async (error) => {
      if (
        !isRevisionConflict(error) &&
        !(error instanceof ApiError && ['not_found', 'label_role_changed'].includes(error.code))
      )
        return;
      await Promise.all(
        [
          keys.results(projectId),
          keys.dataset(projectId),
          keys.project(projectId),
          keys.photoMatches(projectId),
        ].map((queryKey) => qc.invalidateQueries({ queryKey })),
      );
    },
  });
}

export function useTestSamples(projectId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    enabled,
    queryKey: keys.samples(projectId),
    queryFn: () => api.listTestSamples(projectId),
  });
}

export function useJudgePhoto(projectId: string, expected: InspectionChoice) {
  const api = useApi();
  const judge = useMutation({
    mutationFn: (input: JudgeInput) => api.judgePhoto(projectId, input),
  });
  // 운영 모델을 화면에서 바꾼 뒤에는 직전 판정을 새 모델의 결과로 보이지 않는다.
  const prior = judge.variables?.expected;
  const changed = !!(prior && !sameInspectionChoice(prior, expected));
  return {
    ...judge,
    data: changed ? undefined : judge.data,
    changed:
      changed ||
      (judge.error instanceof ApiError && judge.error.code === 'inspection_policy_changed'),
    mutate: (input: JudgeInput) => judge.mutate({ ...input, expected }),
  };
}

/** 축 정렬이 된 사진의 수평 정렬 크롭. 같은 사진에는 한 번만 요청한다. */
export function useAlignedCrop(projectId: string, input: JudgeInput | null, enabled: boolean) {
  const api = useApi();
  const f = input?.file;
  return useQuery({
    queryKey: [
      'alignedCrop',
      projectId,
      input?.expected?.modelId,
      input?.sampleId,
      f?.name,
      f?.size,
      f?.lastModified,
    ],
    queryFn: () => api.alignedCrop(projectId, input as JudgeInput),
    enabled: enabled && input !== null,
    staleTime: Infinity,
    retry: false,
  });
}

/* ---------- 영역 분할 ---------- */
export { isMaskStep, MaskStoredBefore, type MaskAttempt, type SavedMask } from './maskOutcome';

/**
 * onLate: 저장의 답도 다시 읽은 답도 제때 오지 않았는데, 늦게 온 답에 그 저장이 그대로 있다. 목록은 바꾸지 않는다. 그 사이에
 * 더 그리거나 다시 보냈을 수 있으므로 화면이 정하고, 받아들일 때 keepLate를 부른다.
 */
export function useSaveMask(
  projectId: string,
  onLate?: (attempt: MaskAttempt, found: SavedMask) => void,
) {
  const api = useApi();
  const qc = useQueryClient();
  const key = keys.dataset(projectId);
  /**
   * 사진마다 답을 잃은 저장. 새것이 앞에 있고, 답이 온 저장이 있으면 지운다. 그 뒤에 보내는 것은 모두 다시 보낸 것이다.
   * 마지막 것만 두면 앞서 저장된 내 획이 다른 사람의 변경으로 보인다.
   */
  const unanswered = useRef(new Map<string, MaskAttempt[]>());
  const waiting = (photoId: string) => unanswered.current.get(photoId) ?? [];
  /** 거절된 뒤에 다시 읽어, 앞의 저장도 서버에 없는 것을 알았다: 그 오류 대신 거절된 까닭만 말한다. */
  const [settled, setSettled] = useState<{ was: Error; error: Error }>();
  const tell = useRef(onLate);
  tell.current = onLate;

  /** 서버에 저장된 것이 from보다 새것이면 픽셀까지 읽는다. */
  const readSaved = async (latest: Dataset, photoId: string, from: number) => {
    const mask = latest.kind === 'segmentation' ? latest.masks[photoId] : undefined;
    if (latest.kind !== 'segmentation' || !mask || mask.revision <= from) return null;
    const raster = await decodeMask(maskSource(mask), mask.width, mask.height);
    return { latest, mask, saved: { raster, classes: mask.classes, reviewed: mask.reviewed } };
  };
  type Saved = NonNullable<Awaited<ReturnType<typeof readSaved>>>;
  /** 보낸 것 가운데 서버의 마스크와 같은 것 */
  const matching = (attempts: readonly MaskAttempt[], { saved }: Saved) =>
    attempts.find(({ drawing, edit }) => drawing && sameMask(drawing, edit, saved));
  const findLate = (photoId: string, found: Saved | null) => {
    const attempt = found && matching(waiting(photoId), found);
    if (attempt) tell.current?.(attempt, { mask: found.mask, readiness: found.latest.readiness });
  };

  /** 기다림이 끝난 뒤에 저장되었다고 답했다. 그 뒤로 다른 것을 보냈으면 그 답이 정한다. */
  const answeredLate = (attempt: MaskAttempt, saved: SavedMask) => {
    const last = waiting(attempt.photoId)[0];
    if (
      attempt.drawing &&
      last?.edit.revision === attempt.edit.revision &&
      last.edit.reviewed === attempt.edit.reviewed &&
      last.edit.pngBase64 === attempt.edit.pngBase64 &&
      last.edit.strokes === attempt.edit.strokes
    )
      tell.current?.(last, saved);
  };

  const put = (photoId: string, { mask, readiness }: SavedMask) => {
    if (mask.reviewed) void qc.invalidateQueries({ queryKey: keys.labelClaim(projectId) });
    void refreshDraftExamples(qc, projectId);
    putSaved(
      qc,
      projectId,
      (previous) =>
        previous.kind === 'segmentation'
          ? { ...previous, masks: { ...previous.masks, [photoId]: mask } }
          : previous,
      newerPhoto(photoId, mask.revision),
      (d) => (d.kind === 'segmentation' ? { ...d, readiness } : d),
    );
    void qc.invalidateQueries({ queryKey: ['plan', projectId] });
    void qc.invalidateQueries({ queryKey: keys.results(projectId) });
  };

  const mutation = useMutation({
    mutationFn: async (attempt: MaskAttempt) => {
      const { photoId, edit } = attempt;
      await qc.cancelQueries({ queryKey: key });
      const prior = waiting(photoId).filter((sent) => sent.edit.revision === edit.revision);
      const until = prior.length ? (attempt.until ?? resendLimit()) : undefined;
      let refusal: string = segmentation.conflict;
      const write = async (body: MaskEdit) => {
        const send = () => api.saveMask(projectId, photoId, body);
        const result =
          until === undefined
            ? await send()
            : await within(left(until), async (late) => {
                const saved = await send();
                if (late()) answeredLate(attempt, saved);
                return saved;
              });
        if (!result) throw new ApiError('unreachable', common.serverUnreachable);
        unanswered.current.delete(photoId);
        // 저장된 뒤 다른 사람이 바꾼 것을 이미 읽었다. 내 저장은 지금의 마스크가 아니므로 확인했다고도 저장했다고도 하지 않는다.
        // 거절된 저장과 같은 길로 지금의 픽셀을 읽어 견주고 말한다 (R822).
        const now = qc.getQueryData<Dataset>(key);
        if (now && newerPhoto(photoId, result.mask.revision)(now)) {
          refusal = segmentation.overtaken;
          throw new ApiError('revision_conflict', refusal);
        }
        return result;
      };
      try {
        return await write(edit);
      } catch (e) {
        const error = e instanceof Error ? e : new Error(String(e));
        const conflict = isRevisionConflict(error);
        const lost = isUnknownOutcome(error);
        // 거절은 이번에 보낸 것의 일이다. 그 앞에 답을 잃은 저장이 있으면 그것은 다시 읽어야 안다.
        if (!conflict && !lost && !prior.length) throw error;
        const unknown = new ApiError(
          'mask_unknown',
          isMaskStep(attempt) ? segmentation.unknownStep : segmentation.unknown,
        );
        const unread = conflict
          ? prior.length
            ? new ApiError('mask_reload_failed', segmentation.reloadFailed)
            : new ApiError('mask_conflict_unread', segmentation.refusedReload)
          : lost
            ? unknown
            : new MaskRefusedLater(error);
        if (lost) unanswered.current.set(photoId, [attempt, ...prior]);
        // Do not publish a new revision to the canvas until we've compared its pixels.
        const since = beginRequest();
        const read = await within(
          until === undefined ? REREAD_LIMIT_MS : left(until),
          async (late) => {
            const found = await readSaved(
              await api.getDataset(projectId, photoId),
              photoId,
              edit.revision,
            );
            if (late()) findLate(photoId, found);
            return { found };
          },
        ).catch(() => undefined);
        if (!read) throw unread;
        // 다시 읽었더니 서버의 마스크가 그대로다: 거절된 것도, 그 앞에 보낸 것도 저장되지 않았다.
        if (!read.found) throw conflict || lost ? unread : error;
        const { latest, mask } = read.found;
        const same = matching([attempt, ...prior], read.found);
        if (same === attempt) {
          unanswered.current.delete(photoId);
          return { mask, readiness: latest.readiness };
        }
        if (same) {
          // The earlier save won. Only append strokes that still follow that exact prefix.
          const before = (refusal?: Error) =>
            new MaskStoredBefore(same, { mask, readiness: latest.readiness }, refusal);
          if (!continues(same, attempt)) throw before(conflict || lost ? undefined : error);
          if (!conflict && !lost) throw before(error);
          try {
            return await write({
              ...edit,
              revision: mask.revision,
              strokes: edit.strokes.slice(same.edit.strokes.length),
            });
          } catch (e) {
            // 이어 붙인 것까지 저장되었을 수 있다. 다음에 견줄 것은 마지막에 보낸 전체다.
            if (isUnknownOutcome(e)) unanswered.current.set(photoId, [attempt, ...prior]);
            if (isUnknownOutcome(e) || isRevisionConflict(e)) throw unknown;
            throw before(e instanceof Error ? e : new Error(String(e)));
          }
        }
        unanswered.current.delete(photoId);
        storeRead(qc, key, since, latest);
        void refreshDraftExamples(qc, projectId);
        throw new ApiError('revision_conflict', refusal);
      }
    },
    onSuccess: (result, { photoId }) => put(photoId, result),
  });

  /**
   * 답을 잃은 저장을 다시 읽어 맺는다. 아무것도 보내지 않는다. stored: 보낸 것이 서버에 있다(목록은 아직 바꾸지 않았다),
   * absent: 서버의 마스크가 그대로다,
   * refused: 그대로이고 나중에 보낸 것이 거절된 까닭을 안다, other: 다른 내용이 있어 목록에 넣었다, null: 읽지 못해 아직 모른다.
   */
  const settle = async (
    photoId: string,
  ): Promise<
    | { is: 'stored'; attempt: MaskAttempt; found: SavedMask }
    | { is: 'absent' | 'refused' | 'other' }
    | null
  > => {
    const sent = waiting(photoId);
    const from = sent[0]?.edit.revision;
    if (from === undefined) return null;
    const was = mutation.error;
    const since = beginRequest();
    const read = await within(REREAD_LIMIT_MS, async (late) => {
      const latest = await api.getDataset(projectId, photoId);
      const found = await readSaved(latest, photoId, from);
      if (late()) findLate(photoId, found);
      return { latest, found };
    }).catch(() => undefined);
    if (!read) return null;
    const { latest, found } = read;
    const attempt = found && matching(sent, found);
    if (attempt)
      return {
        is: 'stored',
        attempt,
        found: { mask: found.mask, readiness: found.latest.readiness },
      };
    if (!found && latest.kind === 'segmentation' && latest.masks[photoId]) {
      // 늦게 저장될 수 있으므로 보낸 것은 기억해 둔다. 다음 저장이 409이면 그것과 견준다.
      if (!(was instanceof MaskRefusedLater)) return { is: 'absent' };
      setSettled({ was, error: was.refusal });
      return { is: 'refused' };
    }
    unanswered.current.delete(photoId);
    storeRead(qc, key, since, latest);
    void refreshDraftExamples(qc, projectId);
    return { is: 'other' };
  };
  return {
    ...mutation,
    error: settled && settled.was === mutation.error ? settled.error : mutation.error,
    settle,
    /** `다시 불러오기`의 늦은 답에도 답을 잃은 저장이 있는지 본다. */
    readLate: (photoId: string, latest: Dataset) => {
      const from = waiting(photoId)[0]?.edit.revision;
      if (from === undefined) return;
      void readSaved(latest, photoId, from)
        .then((found) => findLate(photoId, found))
        .catch(() => undefined);
    },
    /** 이 사진에 보낸 저장의 답을 잃었고 아직 결과를 모른다 */
    awaiting: (photoId: string) => unanswered.current.has(photoId),
    /** keepError: 저장된 것은 앞에 보낸 것이고, 나중에 보낸 것의 오류는 계속 말한다. */
    keepLate: (photoId: string, found: SavedMask, keepError = false) => {
      unanswered.current.delete(photoId);
      if (!keepError) mutation.reset();
      put(photoId, found);
    },
  };
}

/* ---------- 폴더 검사 ---------- */
export function useInspectionFolders(projectId: string) {
  const api = useApi();
  return useQuery({
    queryKey: keys.inspectionFolders(projectId),
    queryFn: () => api.getInspectionFolders(projectId),
  });
}

export function shareInspectionData(old: unknown, fresh: unknown) {
  // 종류 이름은 임의의 문자열이다. 일반 객체에 값을 대입해 복제하면 __proto__ 키가 사라진다.
  const runs = Array.isArray(fresh) ? fresh : [fresh];
  if (runs.some((run) => run?.counts && Object.hasOwn(run.counts, '__proto__'))) {
    return JSON.stringify(old) === JSON.stringify(fresh) ? old : fresh;
  }
  return replaceEqualDeep(old, fresh);
}

type InspectionHistory = { items: InspectionRun[]; unreadable: string[] };

export function shareInspectionHistory(old: unknown, fresh: unknown) {
  // 선택한 목록에도 같은 함수가 적용된다.
  if (Array.isArray(fresh)) return shareInspectionData(old, fresh);
  const previous = old as InspectionHistory | undefined;
  const next = fresh as InspectionHistory;
  const items = shareInspectionData(previous?.items, next.items);
  const unreadable = replaceEqualDeep(previous?.unreadable, next.unreadable);
  return previous && items === previous.items && unreadable === previous.unreadable
    ? previous
    : { items, unreadable };
}

function useInspectionHistory<T>(
  projectId: string,
  archive: InspectionArchiveFilter,
  select: (history: InspectionHistory) => T,
  except?: string,
) {
  const api = useApi();
  // 이 화면을 열기 전이나 판정, 시작, 중지, 삭제 전에 받은 목록은 새 목록이 올 때까지 읽는 중이다 (Y18, LG1).
  const options = {
    queryKey: [...keys.inspections(projectId), archive, 'history'],
    queryFn: async () => {
      const unreadable: string[] = [];
      const items = await api.listInspections(projectId, archive, (ids) => unreadable.push(...ids));
      return { items, unreadable };
    },
    structuralSharing: shareInspectionHistory,
    select,
    refetchInterval: (q: Query<InspectionHistory>) =>
      storageWarning(q.state.error) || q.state.data?.items.some(isOpenRun) ? 1000 : 30_000,
  };
  return useWaitingQuery(options, except);
}

const inspectionItems = (history: InspectionHistory) => history.items;
const unreadableNumbers = (history: InspectionHistory) => history.unreadable;

/** except: 부른 쪽이 목록에서 쓰지 않는 검사. 그 검사만 바뀌었으면 새 목록을 기다리지 않는다. */
export function useInspections(
  projectId: string,
  archive: InspectionArchiveFilter = 'available',
  except?: string,
) {
  return useInspectionHistory(projectId, archive, inspectionItems, except);
}

export function useUnreadableInspections(
  projectId: string,
  archive: InspectionArchiveFilter = 'available',
) {
  return useInspectionHistory(projectId, archive, unreadableNumbers).data ?? [];
}

/** 판정 기준을 바꾼 다른 화면의 작업을 확인한 뒤에만 다시 시작하도록 관련 자료를 함께 읽는다. */
export function refreshInspectionPolicy(qc: QueryClient, projectId: string) {
  const related = [
    keys.project(projectId),
    keys.models(projectId),
    keys.results(projectId),
    ['evaluationCharts', projectId],
    ['inspectionRegion', projectId],
    ['rejectSafety', projectId],
    keys.designations(projectId),
  ];
  return Promise.all(related.map((queryKey) => rereadAfterWrite(qc, queryKey)));
}

export function inspectionStartError(qc: QueryClient, projectId: string, error: unknown) {
  const code = refusalCode(error);
  if (code === 'inspection_policy_changed' || code === 'model_not_designated')
    return refreshInspectionPolicy(qc, projectId);
}

export function useStartInspection(projectId: string, expected: InspectionChoice) {
  const api = useApi();
  const qc = useQueryClient();
  const press = useOnePress('검사가');
  const mutation = useMutationWithError({
    mutationFn: (source: InspectionSource) =>
      press.send(
        [projectId, expected, source],
        (act) => api.startInspection(projectId, source, expected, act),
        async (key) => {
          if (source.kind === 'upload' && api.receivedInspection)
            return api.receivedInspection(projectId, key);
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

/** 검사 하나의 진행. 진행 중이면 1초마다 서버에 묻는다. */
export function useInspection(projectId: string, runId: string | undefined) {
  const api = useApi();
  return useQuery({
    queryKey: keys.inspection(projectId, runId ?? 'none'),
    queryFn: () => api.getInspection(projectId, runId as string),
    structuralSharing: shareInspectionData,
    enabled: runId !== undefined,
    // 팀원이 완료된 검사의 재검을 확정하거나 되돌릴 수 있다. 요약만 주기적으로 다시 읽는다.
    refetchInterval: inspectionInterval,
  });
}

export function useCancelInspection(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => api.cancelInspection(projectId, runId),
    onSuccess: (run) => {
      storeWrite(qc, keys.inspection(projectId, run.id), run);
      void voidAfterWrite(qc, keys.inspections(projectId), run.id);
    },
  });
}

/** 검사 결과 목록. 판정으로 거르고, 쪽마다 이어 받는다. 진행 중에는 새로 기록된 행도 받는다. */
/**
 * 이어 읽기는 요청을 보낸 시점의 앞쪽 페이지를 다시 돌려준다. 그 사이 저장하거나
 * 되돌린 판정을 잃지 않게 같은 사진 중 기록 번호가 더 새로울 때만 유지한다.
 * 현재 필터에서 빠진 행, 갱신된 순서와 이어 읽을 위치는 서버 응답을 따른다.
 */
export function shareInspectionRows(old: unknown, fresh: unknown) {
  const before = old as InfiniteData<InspectionRowPage> | undefined;
  const after = fresh as InfiniteData<InspectionRowPage>;
  if (!before?.pages || !after?.pages) return fresh;
  const latest = new Map<number, InspectionRow>();
  for (const page of before.pages) for (const row of page.items) latest.set(row.id, row);
  const pages = after.pages.map((page) => {
    let changed = false;
    const items = page.items.map((row) => {
      const prior = latest.get(row.id);
      if (!prior || prior.decisionRevision <= row.decisionRevision) return row;
      changed = true;
      return prior;
    });
    return changed ? { ...page, items } : page;
  });
  return replaceEqualDeep(old, { ...after, pages });
}

export function useInspectionRows(
  projectId: string,
  runId: string | undefined,
  verdict: InspectionVerdict | 'HANDLED' | undefined,
  /** defect: 서버가 불량 가능성 순서로 쪽을 나눈다 (쪽 경계와 무관하게 순서가 맞다) */
  order: 'id' | 'defect' = 'id',
  current = false,
) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: [
      ...keys.inspectionRows(projectId, runId ?? 'none', verdict ?? 'all'),
      order,
      current,
    ],
    queryFn: ({ pageParam }) =>
      api.listInspectionRows(projectId, runId as string, {
        ...(verdict ? { verdict } : {}),
        ...(current ? { current } : {}),
        ...(order === 'defect' ? { order } : {}),
        after: pageParam,
        limit: ROW_PAGE,
      }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    structuralSharing: shareInspectionRows,
    enabled: runId !== undefined,
  });
}

export const ROW_PAGE = 100;

/** 중지한 검사가 판정하지 않은 사진. 목록을 펼친 뒤에만 읽는다. */
export function useUnjudgedPhotos(projectId: string, runId: string, enabled: boolean) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: ['unjudgedPhotos', projectId, runId],
    queryFn: ({ pageParam }) => api.listUnjudgedPhotos(projectId, runId, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    enabled,
  });
}

/**
 * 검사 사진의 확정·되돌리기는 현장 근거를 바꾼다 (자동 합격까지 남은 수, 표본, 다시 닫힘과 알림).
 * 프로젝트 상세·결과·첫 화면 요약을 새로 읽는다.
 */
function invalidateEvidence(qc: ReturnType<typeof useQueryClient>, projectId: string) {
  void qc.invalidateQueries({ queryKey: keys.project(projectId) });
  void qc.invalidateQueries({ queryKey: keys.results(projectId) });
  void qc.invalidateQueries({ queryKey: ['rejectSafety', projectId] });
  void qc.invalidateQueries({ queryKey: ['calibration', projectId] });
  // 되돌린 합격이 운영 추이와 결정 기록에 다음 주기까지 남지 않게 한다.
  void qc.invalidateQueries({ queryKey: ['decisions', projectId] });
}

/**
 * 연달아 확정할 때 현장 근거는 마지막 확정 뒤 잠시 조용해지면 한 번만 다시 읽는다 (확정마다 읽지 않는다).
 * 프로젝트마다 타이머 하나. 화면을 떠나도 타이머는 남아 마지막 확정을 반영한다.
 */
const EVIDENCE_QUIET_MS = 1500;
const evidenceTimers = new WeakMap<QueryClient, Map<string, ReturnType<typeof setTimeout>>>();
/**
 * 연달아 확정할 때 검사 요약은 확정이 잠시 멈춘 뒤 한 번 읽는다. 확정 보호(confirmGate.ts) 때문에 다음 확정은
 * 사진이 보인 지 0.4초 뒤에야 받으므로, 확정 사이 간격(0.4초 + 사진 그리기)보다 길게 기다려야 묶인다.
 */
const REVIEW_QUIET_MS = 1000;
function afterQuiet(qc: QueryClient, key: string, wait: number, work: () => void) {
  let timers = evidenceTimers.get(qc);
  if (!timers) evidenceTimers.set(qc, (timers = new Map()));
  const pending = timers.get(key);
  if (pending !== undefined) {
    clearTimeout(pending);
    timers.delete(key);
  }
  if (!wait) return work();
  timers.set(
    key,
    setTimeout(() => {
      timers.delete(key);
      work();
    }, wait),
  );
}

/** `runId`: 확정한 검사. 그 검사를 읽지 못하는 동안에는 프로젝트도 다시 읽지 않는다. 읽지 못한 프로젝트가 열어 둔 확인 화면을 닫는다. */
function invalidateEvidenceSoon(qc: QueryClient, projectId: string, runId: string) {
  // 확정 전에 시작한 요약은 앞쪽에 이미 지난 판정이 담겼을 수 있다.
  const previous = qc.getQueryState(['home']);
  if (previous?.fetchStatus === 'fetching') void qc.cancelQueries({ queryKey: ['home'] });
  afterQuiet(qc, JSON.stringify(keys.project(projectId)), EVIDENCE_QUIET_MS, () => {
    const run = qc.getQueryCache().find({ queryKey: keys.inspection(projectId, runId) });
    if (run?.isActive() && run.state.data !== undefined && run.state.error)
      return invalidateEvidenceSoon(qc, projectId, runId);
    invalidateEvidence(qc, projectId);
    // 확정 뒤 오늘로 돌아가거나 직접 다시 읽었다면 그 요청을 끝까지 쓴다.
    const current = qc.getQueryState(['home']);
    if (current?.fetchStatus === 'fetching') return;
    if (current?.status === 'success' && current.dataUpdateCount !== previous?.dataUpdateCount)
      return;
    void qc.invalidateQueries({ queryKey: ['home'] });
  });
}

/**
 * 서버가 확정·되돌리기를 기록하고 돌려준 행으로 읽어 둔 목록(판정별·순서별 모든 쪽)의 같은 번호를 바꾼다.
 * 목록을 처음부터 다시 받지 않는다: 재검 수백 장을 빠르게 확정해도 확정 한 번의 서버 부담은 기록 요청 하나다.
 * 행이 어느 쪽에도 없으면(아직 읽지 않은 쪽) 그대로 둔다.
 */
export function patchInspectionRows(
  qc: QueryClient,
  projectId: string,
  runId: string,
  update: InspectionRow | readonly InspectionRow[],
) {
  const patches = new Map<number, InspectionRow>();
  for (const row of Array.isArray(update) ? update : [update]) {
    if ((patches.get(row.id)?.decisionRevision ?? -1) <= row.decisionRevision)
      patches.set(row.id, row);
  }
  if (!patches.size) return;
  const patchPage = (page: InspectionRowPage) => {
    let items: InspectionRow[] | undefined;
    // 오래 걸린 응답이 다른 창에서 정정한 판정을 덮지 않게 한다.
    page.items.forEach((r, at) => {
      const patch = patches.get(r.id);
      if (!patch || r.decisionRevision > patch.decisionRevision) return;
      items ??= page.items.slice();
      items[at] = patch;
    });
    return items ? { ...page, items } : page;
  };
  // 확정 전에 시작한 읽기가 늦게 와도 확정을 되돌리지 않는다. 이미 읽은 줄이 있는 이어 읽기는 기록 번호로 지키고
  // (shareInspectionRows), 그 밖의 읽기는 끝내고 다시 읽는다.
  const queryKey = ['inspectionRows', projectId, runId];
  storeRows<InfiniteData<InspectionRowPage> | InspectionRowPage>(
    qc,
    { queryKey },
    ({ state, options }) => {
      if (state.data === undefined) return 'getNextPageParam' in options;
      const page = state.data as InfiniteData<InspectionRowPage> | InspectionRowPage;
      return 'items' in page && page.items.some((row) => patches.has(row.id));
    },
    // 이어 읽는 목록(InfiniteData)과 한 쪽만 읽은 목록(맡은 사진 한 장 등)이 같은 키 아래에 있다
    (data) => {
      if (!('pages' in data)) return patchPage(data);
      const pages = data.pages.map(patchPage);
      return pages.some((p, i) => p !== data.pages[i]) ? { ...data, pages } : data;
    },
  );
}

/**
 * 확정 응답으로 해당 행을 바로 바꾼다. 연속 확정 때는 요약 요청이 다음 사진보다 앞서 줄을 서지 않도록 묶는다.
 * 거절되면(오래된 기록 번호, 바뀐 기준, 다른 사람의 확정) 목록 전체를 다시 읽어 최신 상태로 맞춘다.
 */
export function settleDecision(
  qc: QueryClient,
  projectId: string,
  runId: string,
  row: InspectionRow | undefined,
) {
  const queryKey = keys.inspection(projectId, runId);
  if (row) {
    patchInspectionRows(qc, projectId, runId, row);
    // 다른 화면에서 열면 곧바로 다시 읽는다. 확인 중에도 진행·팀원 변경의 주기 조회는 유지한다.
    void qc.invalidateQueries({ queryKey, refetchType: 'none' });
  } else void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, runId] });
  afterQuiet(qc, JSON.stringify(queryKey), row?.decision != null ? REVIEW_QUIET_MS : 0, () => {
    void qc.invalidateQueries({ queryKey });
  });
  // 검사 목록은 다른 화면에 있다: 열려 있지 않으면 표시만 하고 그 화면을 열 때 읽는다.
  void voidAfterWrite(qc, keys.inspections(projectId), runId);
  invalidateEvidenceSoon(qc, projectId, runId);
}

export function useDecideInspection(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { rowId: number; decision: string; guard: DecisionGuard }) =>
      api.decideInspection(projectId, runId, v.rowId, v.decision, v.guard),
    onSettled: (row) => settleDecision(qc, projectId, runId, row),
  });
}

export function useCloseInspectionRecord(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { rowId: number; note: string }) =>
      api.closeInspectionRecord(projectId, runId, v.rowId, v.note),
    onSettled: (row) => settleDecision(qc, projectId, runId, row),
  });
}

/** 담당자의 이견 정리 (남길 판정과 사유) */
export function useSettleInspection(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { rowId: number; decision: string; reason: string; guard: DecisionGuard }) =>
      api.settleInspection(projectId, runId, v.rowId, v.decision, v.reason, v.guard),
    onSettled: (row) => settleDecision(qc, projectId, runId, row),
  });
}

export function useUndoInspection(projectId: string, runId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { rowId: number; guard: DecisionGuard }) =>
      api.undoInspection(projectId, runId, v.rowId, v.guard),
    onSettled: (row) => settleDecision(qc, projectId, runId, row),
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
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ folder, mark }: { folder: string; mark: string | undefined }) =>
      api.copyInspection(projectId, runId, folder, mark),
    onSettled: (result, error) => {
      if (
        result ||
        (error instanceof ApiError && ['copy_results_changed', 'needs_review'].includes(error.code))
      )
        settleDecision(qc, projectId, runId, undefined);
    },
  });
}

/** 사진 한 장의 라벨을 PNG 또는 LabelMe JSON으로 내려받는다. */
export function useExportMask(projectId: string) {
  const api = useApi();
  return useMutation({
    mutationFn: (v: { photoId: string; format: MaskExportFormat; expectedRevision: number }) =>
      api.exportMask(projectId, v.photoId, v.format, v.expectedRevision),
  });
}

/* ---------- 모델 패키지 ---------- */
export function useBuildModelPackage(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutationWithError({
    mutationFn: ({
      signal,
      restorationId,
      expected,
    }: {
      signal: AbortSignal;
      restorationId?: string;
      expected?: InspectionChoice;
    }) => api.buildModelPackage(projectId, signal, restorationId, expected),
    onError: (error) => inspectionStartError(qc, projectId, error),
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

/** 동료가 학습하거나 지정한 때에만 모델과 이력을 다시 읽습니다. 후보 하나가 끝난 뒤 선정도 따로 끝납니다. */
export function useOperatingModels(project: Project, operate: boolean) {
  const qc = useQueryClient();
  const models = useModels(project.id, operate);
  const version = JSON.stringify([
    project.jobId,
    project.status,
    project.lastTraining?.id,
    project.lastTraining?.state,
    project.latestModelId,
    project.latestAutoModelId,
    project.activeModelId,
    project.blockedModelIds,
  ]);
  const previous = useRef({ id: project.id, version, active: project.activeModelId });
  useEffect(() => {
    const before = previous.current;
    previous.current = { id: project.id, version, active: project.activeModelId };
    if (before.id !== project.id || before.version === version) return;
    void qc.invalidateQueries({ queryKey: keys.models(project.id) });
    if (before.active !== project.activeModelId)
      void qc.invalidateQueries({ queryKey: keys.designations(project.id) });
  }, [qc, project.id, version, project.activeModelId]);
  return models;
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
  // 같은 조건을 여러 번 시험해도 시간은 한 번만 조회하고 횟수만큼 합산한다.
  const distinct: AdvancedOptions[] = [];
  const indices = (candidates ?? []).map((options) => {
    const i = distinct.findIndex((other) => JSON.stringify(other) === JSON.stringify(options));
    return i < 0 ? distinct.push(options) - 1 : i;
  });
  const estimates = useQueries({
    queries: distinct.map((options) => ({
      queryKey: ['candidateEstimate', projectId, options] as const,
      queryFn: () => api.estimateCandidate(projectId, options),
      staleTime: 60_000,
    })),
  });
  return indices.map((i) => estimates[i]!);
}

/**
 * 지금 시작할 자동 학습 전체의 예상 시간. 서버가 모든 후보의 기록을 찾았을 때만 값이 있다.
 * 읽지 못하면 말하지 않는다: 예상 시간이 없어도 학습은 시작할 수 있어야 한다.
 */
export function useAutomaticEstimate(projectId: string, runs: number, enabled: boolean) {
  const api = useApi();
  const query = useQuery({
    queryKey: ['automaticEstimate', projectId, runs] as const,
    queryFn: () => api.estimateAutomatic(projectId, runs),
    enabled,
    retry: false,
    refetchOnMount: 'always',
  });
  // 사진 수가 바뀐 뒤 다시 들어오면 새 값을 읽을 때까지 이전 값을 보이지 않는다.
  return enabled && query.isSuccess && query.fetchStatus === 'idle' ? query.data : undefined;
}

/** 모델에 이름·메모를 붙인다 */
export function useDescribeModel(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: (v: { modelId: string; patch: ModelDescriptionPatch }) =>
      api.describeModel(projectId, v.modelId, v.patch),
    onSettled: async () => {
      // 저장 직전에 읽기 시작한 값도 버리고, 충돌한 경우에도 최신 값을 보여 준다.
      await qc.cancelQueries({ queryKey: keys.models(projectId) });
      await Promise.all(
        [keys.models(projectId), keys.designations(projectId), keys.results(projectId)].map(
          (queryKey) => qc.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}

/** 운영 모델 지정 이력. 프로젝트의 모든 역할(검사자 포함)이 읽는다. */
export function useDesignations(projectId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: keys.designations(projectId),
    queryFn: () => api.listDesignations(projectId),
    enabled,
  });
}

/** 지정 확인 창: 바뀌는 것과 후보·현재 모델의 검증 결과. 창을 열 때마다 새로 읽는다. */
export function useDesignationPreview(projectId: string, modelId: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: keys.designationPreview(projectId, modelId ?? 'none'),
    queryFn: () => api.getDesignationPreview(projectId, modelId as string),
    enabled: Boolean(modelId),
    staleTime: 0,
    gcTime: 0,
  });
}

/** 운영 모델 지정(되돌리기 포함). 확인 창에서만 부른다: 사유와 확인 당시의 운영 모델을 함께 보낸다. */
export function useSetActiveModel(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { modelId: string } & DesignationInput) =>
      api.setActiveModel(projectId, v.modelId, {
        reason: v.reason ?? null,
        expectedActiveModelId: v.expectedActiveModelId ?? null,
        expectedNormalRevision: v.expectedNormalRevision,
        expectedRegionRevision: v.expectedRegionRevision,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['readers', projectId] });
      void rereadAfterWrite(qc, keys.designations(projectId));
      void qc.invalidateQueries({ queryKey: ['designationPreview', projectId] });
      void rereadAfterWrite(qc, keys.models(projectId));
      void rereadAfterWrite(qc, keys.project(projectId));
      void rereadAfterWrite(qc, keys.results(projectId));
      void qc.invalidateQueries({ queryKey: ['inspectionFolders', projectId] });
      // 서버는 바뀐 사진 수를 운영 모델의 학습 자료와 견준다
      void qc.invalidateQueries({ queryKey: ['inputChanges', projectId] });
    },
  });
}

/** 지난 후보의 설정과 실패 이유만 읽습니다. 진행 중인 학습이나 결과를 갱신하지 않습니다. */
export function usePastSearch(projectId: string, searchId: string) {
  const api = useApi();
  return useQuery({
    queryKey: ['history-search', projectId, searchId],
    queryFn: () => api.getSearch(projectId, searchId),
    staleTime: 60_000,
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
    refetchInterval: (q) =>
      !q.state.error && q.state.data && !isActiveSearch(q.state.data.state) ? false : 2000,
  });
  const state = query.data?.state;
  const currentChild = query.data?.automatic
    ? query.data.candidates.find((c) => c.state === 'training')?.jobId
    : null;
  useEffect(() => {
    if (currentChild) void qc.invalidateQueries({ queryKey: keys.project(projectId) });
  }, [qc, projectId, currentChild]);
  useEffect(() => {
    if (state && !isActiveSearch(state)) {
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    }
  }, [qc, projectId, state]);
  return query;
}

export function useStartSearch(projectId: string, subject = '후보 시험이') {
  const api = useApi();
  const qc = useQueryClient();
  const press = useOnePress(subject);
  const mutation = useMutation({
    mutationFn: (v: { input: SearchInput }) =>
      press.send(
        [projectId, v.input],
        ({ key }) => api.startSearch(projectId, v.input, key),
        async () => {
          await qc.refetchQueries({ queryKey: keys.project(projectId), exact: true });
          return undefined;
        },
      ),
    onSuccess: (job) => {
      storeWrite(qc, keys.search(projectId, job.id), job);
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    },
  });
  return { ...mutation, checking: press.checking };
}

export function useCancelSearch(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (searchId: string) => api.cancelSearch(projectId, searchId),
    onSuccess: (job) => storeWrite(qc, keys.search(projectId, job.id), job),
  });
}

/** 모델 비교. 서버가 작업으로 넘기면(202) stage가 기다림·채점 중을 알린다. */
export function useCompareModels(projectId: string) {
  const qc = useQueryClient();
  const api = useApi();
  const [stage, setStage] = useState<EvaluationStage | null>(null);
  const mutation = useMutation({
    mutationFn: (ids: string[]) => api.compareModels(projectId, ids, setStage),
    onSuccess: ({ models }) => {
      // 비교에서 처음 잰 값만 서버 기록으로 남는다. 이미 따로 잰 값은 덮어쓰지 않는다.
      const measured = models.filter((m) => m.timing);
      // 이미 처리 시간을 잰 모델에도 시험 사진 사용 기록이 추가될 수 있습니다.
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      for (const model of measured)
        void qc.invalidateQueries({ queryKey: keys.modelTiming(projectId, model.modelId) });
    },
    onSettled: () => setStage(null),
  });
  return { ...mutation, stage };
}

/**
 * 학습 중인 모델·운영 모델의 학습 자료와 지금 사진·이름표의 차이.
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

/** 현재 기준으로 다시 평가한 기록 (최신 순) */
export function useReevaluations(projectId: string, modelId: string | null, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: ['reevaluations', projectId, modelId ?? 'none'],
    queryFn: () => api.evaluations!.list(projectId, modelId as string),
    enabled: enabled && Boolean(api.evaluations && modelId),
  });
}

/** 현재 기준으로 다시 평가. 큰 프로젝트는 작업으로 넘어가므로 stage로 기다림·채점 중을 알린다. */
/** 같은 모델의 다시 평가는 단추가 어디에 있든 요청 하나다: 단추가 다른 카드로 옮겨 가도 요청 번호가 이어진다. */
const reevaluations = new WeakMap<
  QueryClient,
  Map<string, { current: { input: string; key: string } | null }>
>();
function reevaluationOf(qc: QueryClient, id: string) {
  const all = reevaluations.get(qc) ?? new Map();
  reevaluations.set(qc, all);
  const one = all.get(id) ?? { current: null };
  all.set(id, one);
  return one as { current: { input: string; key: string } | null };
}
/** 서버의 이력은 최근 평가부터다. 어느 창에서 언제 답이 오든 첫 줄은 가장 새 평가다 (V36). */
export const withEvaluation = (list: readonly Reevaluation[], item: Reevaluation) =>
  [item, ...list.filter((x) => x.id !== item.id)].sort((a, b) => b.evaluatedAt - a.evaluatedAt);

type ReevaluationState = {
  stage: EvaluationStage | null;
  failed?: { error: Error; at: number };
};

export function reevaluationError(qc: QueryClient, projectId: string, error: unknown) {
  if (refusalCode(error) !== 'normal_label_changed') return;
  void qc.invalidateQueries({ queryKey: keys.project(projectId) });
  void qc.invalidateQueries({ queryKey: keys.results(projectId) });
  void qc.invalidateQueries({ queryKey: ['inspectionRegion', projectId] });
}

export function useReevaluate(
  projectId: string,
  modelId: string | null,
  expectedRegionRevision?: number,
) {
  const api = useApi();
  const qc = useQueryClient();
  const mutationKey = ['reevaluate', projectId, modelId ?? 'none'];
  const stateKey = ['reevaluating', projectId, modelId ?? 'none'];
  const [opened] = useState(() => Date.now());
  const shared = useQuery<ReevaluationState>({
    queryKey: stateKey,
    queryFn: () => ({ stage: null }),
    enabled: false,
  }).data;
  const setShared = (state: ReevaluationState) => qc.setQueryData(stateKey, state);
  const setStage = (stage: EvaluationStage | null) => setShared({ stage });
  const running = useIsMutating({ mutationKey }) > 0;
  const press = useOnePress('평가가', reevaluationOf(qc, mutationKey.join('/')));
  const mutation = useMutation({
    mutationKey,
    onMutate: () => {
      setStage(null);
    },
    mutationFn: () =>
      press.send(
        [projectId, modelId, expectedRegionRevision],
        ({ key }) =>
          api.evaluations!.run(projectId, modelId as string, setStage, expectedRegionRevision, key),
        async () => {
          await qc.refetchQueries({ queryKey: ['reevaluations', projectId, modelId] });
          return undefined;
        },
      ),
    onSuccess: (item) => {
      storeWrite<Reevaluation[]>(qc, ['reevaluations', projectId, modelId ?? 'none'], (old) =>
        withEvaluation(old ?? [], item),
      );
      void qc.invalidateQueries({ queryKey: keys.results(projectId) });
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: ['inspectionRegion', projectId] });
      void qc.invalidateQueries({ queryKey: ['operations-status', projectId] });
      void qc.invalidateQueries({ queryKey: ['home'] });
    },
    onError: (error) => {
      setShared({ stage: null, failed: { error, at: Date.now() } });
      reevaluationError(qc, projectId, error);
    },
  });
  const mutate: typeof mutation.mutate = (...args) => {
    if (qc.isMutating({ mutationKey }) === 0) mutation.mutate(...args);
  };
  // 누른 단추가 사라진 뒤에 실패해도 그때 보이던 단추가 이유를 말한다.
  const failed = shared?.failed && shared.failed.at >= opened ? shared.failed.error : null;
  return {
    ...mutation,
    mutate,
    isPending: running,
    error: running ? null : (mutation.error ?? failed),
    stage: shared?.stage ?? null,
    checking: press.checking,
  };
}
