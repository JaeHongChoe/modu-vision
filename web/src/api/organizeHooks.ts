import { useSaveMutation, type SaveRequest } from './saveMutation';
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutationState,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { useMutation } from './cacheWrite';
import { BIN_FIRST_PAGE } from '../domain/selection';
import { useApi } from './context';
import { inTime, keys, readAlready, usePhotoWrite } from './hooks';
import type {
  DataSnapshotBody,
  OrganizeApi,
  PhotoFilter,
  PhotoInfoChange,
  PhotoSelection,
} from './organize';
import { ApiError, type Photo } from './types';

/** 바꾸는 요청용: 서버가 제공하지 않으면 요청할 때 던진다. 화면은 먼저 `useApi().organize`로 있는지 본다. */
function need(organize: OrganizeApi | undefined): OrganizeApi {
  if (!organize) throw new ApiError('unsupported', '이 서버는 자료 정리를 제공하지 않습니다.');
  return organize;
}

export const organizeKeys = {
  all: (projectId: string) => ['organize', projectId] as const,
  facets: (projectId: string) => ['organize', projectId, 'facets'] as const,
  match: (projectId: string, key: string, withPhotos: boolean) =>
    [...keys.photoMatches(projectId), key, withPhotos] as const,
  summary: (projectId: string, key: string) => ['organize', projectId, 'summary', key] as const,
  snapshots: (projectId: string) => ['organize', projectId, 'snapshots'] as const,
  snapshot: (projectId: string, id: string) => ['organize', projectId, 'snapshot', id] as const,
  bins: (projectId: string, key: string) => [...keys.photoMatches(projectId), 'bins', key] as const,
  binPhotos: (projectId: string, key: string, bin: string, count: number) =>
    [...keys.photoMatches(projectId), 'binPhotos', key, bin, count] as const,
  people: (projectId: string) => ['organize', projectId, 'people'] as const,
  excluded: (projectId: string) => ['organize', projectId, 'excluded'] as const,
};

export function usePhotoFacets(projectId: string, enabled = true) {
  const organize = useApi().organize;
  return useQuery({
    queryKey: organizeKeys.facets(projectId),
    queryFn: () => (organize as OrganizeApi).facets(projectId),
    enabled: Boolean(organize) && enabled,
    staleTime: 10_000,
  });
}

/** 조건에 맞는 사진. 조건이 바뀌는 동안 직전 결과를 보이고(깜박임 없음) 앞선 요청은 취소한다. */
export function usePhotoMatch(
  projectId: string,
  filter: PhotoFilter,
  key: string,
  options: { enabled: boolean; withPhotos: boolean },
) {
  const organize = useApi().organize;
  return useQuery({
    queryKey: organizeKeys.match(projectId, key, options.withPhotos),
    queryFn: ({ signal }) =>
      (organize as OrganizeApi).search(projectId, filter, {
        withPhotos: options.withPhotos,
        signal,
      }),
    enabled: Boolean(organize) && options.enabled,
    placeholderData: keepPreviousData,
    staleTime: 5_000,
    retry: 1,
  });
}

/** 칸 방식의 조건 결과: 칸별 수는 서버가 세고, 사진은 칸마다 보일 만큼만 받는다 (5만 장에서도 가볍다). */
export function usePhotoBins(
  projectId: string,
  filter: PhotoFilter,
  key: string,
  depths: Record<string, number>,
  enabled: boolean,
) {
  const organize = useApi().organize;
  const cache = useQueryClient();
  const counts = useQuery({
    queryKey: organizeKeys.bins(projectId, key),
    queryFn: () => (organize as OrganizeApi).countBins(projectId, filter),
    enabled: Boolean(organize) && enabled,
    placeholderData: keepPreviousData,
    staleTime: 5_000,
    retry: 1,
  });
  const wanted = Object.entries(depths).filter(([, n]) => n > 0);
  const pages = useQueries({
    queries: wanted.map(([bin, count]) => ({
      queryKey: organizeKeys.binPhotos(projectId, key, bin, count),
      queryFn: () => (organize as OrganizeApi).binPhotos(projectId, filter, bin, count),
      enabled: Boolean(organize) && enabled,
      // useQueries는 쪽 크기가 바뀌면 새 질의에 직전 결과를 넘기지 않는다.
      // 같은 프로젝트·조건·칸에서 읽은 앞쪽 사진만 유지해야 크게 보기가 닫히지 않는다.
      placeholderData: () => {
        if (count <= BIN_FIRST_PAGE) return undefined;
        const prefix = organizeKeys.binPhotos(projectId, key, bin, count).slice(0, -1);
        const earlier = cache.getQueriesData<Photo[]>({
          queryKey: prefix,
          predicate: (q) =>
            q.state.status === 'success' &&
            !q.state.isInvalidated &&
            Number(q.queryKey.at(-1)) < count,
        });
        return earlier.reduce<Photo[] | undefined>(
          (best, [, photos]) => (photos && photos.length > (best?.length ?? 0) ? photos : best),
          undefined,
        );
      },
      staleTime: 5_000,
      retry: 1,
    })),
    // 같은 수의 사진을 새로 받은 경우에도 바뀐 판·이름표를 반영한다.
    // combine은 내용이 같은 사진의 참조를 유지한다.
    combine: (results) => ({
      photos: Object.fromEntries(wanted.map(([bin], i) => [bin, results[i]?.data])) as Record<
        string,
        Photo[] | undefined
      >,
      fetching: results.some((p) => p.isFetching),
      failed: results.some((p) => p.isError),
      retry: results.filter((p) => p.isError).map((p) => p.refetch),
    }),
  });
  return {
    counts,
    photos: pages.photos,
    fetching: counts.isFetching || pages.fetching,
    failed: counts.isError || pages.failed,
    retry: () => {
      void counts.refetch();
      for (const retry of pages.retry) void retry();
    },
  };
}

export const isSelectionChanged = (error: unknown): error is ApiError =>
  error instanceof ApiError && error.code === 'selection_changed';

/** 편집 창의 대상은 고정하고 그 뒤의 사진 목록과 조건별 수만 다시 읽는다. */
function useSelectionError(projectId: string) {
  const qc = useQueryClient();
  return (error: unknown) => {
    if (!isSelectionChanged(error)) return;
    for (const queryKey of [
      keys.dataset(projectId),
      keys.project(projectId),
      keys.photoMatches(projectId),
      organizeKeys.facets(projectId),
    ])
      void qc.invalidateQueries({ queryKey });
  };
}

export function usePhotoSummary(
  projectId: string,
  selection: PhotoSelection,
  enabled: boolean,
  proposed?: Record<string, string | null>,
) {
  const organize = useApi().organize;
  const onError = useSelectionError(projectId);
  return useQuery({
    queryKey: organizeKeys.summary(projectId, JSON.stringify([selection, proposed])),
    refetchOnWindowFocus: false,
    queryFn: async () => {
      try {
        return await need(organize).summary(projectId, selection, proposed);
      } catch (error) {
        onError(error);
        throw error;
      }
    },
    enabled: Boolean(organize) && enabled,
    staleTime: 2_000,
  });
}

/** 태그·촬영 정보·저장한 시점을 바꾸면 정리 질의를 모두 다시 읽는다 (사진·이름표 질의는 바뀌지 않는다). */
function useRefresh(projectId: string) {
  const qc = useQueryClient();
  return () => inTime(qc.invalidateQueries({ queryKey: organizeKeys.all(projectId) }));
}

type PhotoTask = 'info' | 'assign' | 'undoAssign' | 'exclude' | 'restore' | 'purge';
const photoWorkKey = (projectId: string, task: PhotoTask) =>
  ['photo-work', projectId, task] as const;

/** 서랍을 닫거나 검색 조건이 달라져도 처음 보낸 사진 수와 진행 상태를 유지한다. */
export function usePendingPhotoWork(projectId: string) {
  const tasks = useMutationState({
    filters: { mutationKey: ['photo-work', projectId], status: 'pending' },
    select: ({ options, state }) => {
      const task = options.mutationKey![2] as PhotoTask;
      const { input } = state.variables as SaveRequest<
        { ids: string[] } | { count: number },
        unknown
      >;
      return { task, count: 'ids' in input ? input.ids.length : input.count };
    },
  });
  return tasks[0];
}

export function useApplyPhotoInfo(projectId: string) {
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  const onError = useSelectionError(projectId);
  return useSaveMutation({
    onError,
    mutationKey: photoWorkKey(projectId, 'info'),
    mutationFn: (v: { change: PhotoInfoChange; count: number }) =>
      need(organize).applyInfo(projectId, v.change),
    onSuccess: refresh,
  });
}

export function useImportInfoCsv(projectId: string) {
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (v: { file: File; apply: boolean; previewToken?: string }) =>
      need(organize).importInfoCsv(projectId, v.file, v.apply, v.previewToken),
    onSuccess: (result) => {
      if (result.applied) void refresh();
    },
  });
}

export function useSnapshots(projectId: string) {
  const organize = useApi().organize;
  return useQuery({
    queryKey: organizeKeys.snapshots(projectId),
    queryFn: () => (organize as OrganizeApi).listSnapshots(projectId),
    enabled: Boolean(organize),
  });
}

export function useSnapshotDiff(projectId: string, snapshotId: string | null) {
  const organize = useApi().organize;
  return useQuery({
    queryKey: organizeKeys.snapshot(projectId, snapshotId ?? ''),
    queryFn: () => (organize as OrganizeApi).snapshot(projectId, snapshotId as string),
    enabled: Boolean(organize && snapshotId),
    staleTime: 0,
  });
}

export function useCreateSnapshot(projectId: string) {
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (body: DataSnapshotBody) => need(organize).createSnapshot(projectId, body),
    onSuccess: () => void refresh(),
  });
}

export function useDeleteSnapshot(projectId: string) {
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (snapshotId: string) => need(organize).deleteSnapshot(projectId, snapshotId),
    onSuccess: () => void refresh(),
  });
}

export function useExportSnapshot(projectId: string) {
  const organize = useApi().organize;
  return useMutation({
    mutationFn: (snapshotId: string) => need(organize).exportSnapshot(projectId, snapshotId),
  });
}

/** 사진을 맡길 수 있는 사람. 단일 사용자 설치면 null */
export function useAssignablePeople(projectId: string, enabled = true) {
  const organize = useApi().organize;
  return useQuery({
    queryKey: organizeKeys.people(projectId),
    queryFn: () => (organize as OrganizeApi).people(projectId),
    enabled: Boolean(organize) && enabled,
    staleTime: 60_000,
  });
}

export function useAssignPhotos(projectId: string) {
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  const onError = useSelectionError(projectId);
  return useSaveMutation({
    onError,
    mutationKey: photoWorkKey(projectId, 'assign'),
    mutationFn: (v: {
      selection: PhotoSelection;
      person: string | null;
      count: number;
      expectedAssigned: number;
    }) => need(organize).assign(projectId, v.selection, v.person, true, v.expectedAssigned),
    onSuccess: refresh,
  });
}

export function useUndoAssignment(projectId: string) {
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  return useSaveMutation({
    mutationKey: photoWorkKey(projectId, 'undoAssign'),
    mutationFn: (v: { undoRevision: string; count: number }) =>
      need(organize).undoAssignment(projectId, v.undoRevision),
    onSettled: refresh,
  });
}

/** 제외·되돌리기·영구 삭제는 사진 목록을 바꾸므로 사진 질의와 정리 질의를 모두 다시 읽는다. */
function useRefreshPhotos(projectId: string) {
  const qc = useQueryClient();
  return () =>
    inTime(
      Promise.all([
        qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
        qc.invalidateQueries({ queryKey: keys.project(projectId) }),
        qc.invalidateQueries({ queryKey: organizeKeys.all(projectId) }),
        qc.invalidateQueries({ queryKey: keys.photoMatches(projectId) }),
      ]),
    );
}

export function useExcludePhotos(projectId: string) {
  const write = usePhotoWrite(projectId, 'exclude');
  const organize = useApi().organize;
  const refresh = useRefreshPhotos(projectId);
  const onError = useSelectionError(projectId);
  return useSaveMutation({
    onError: (err) => {
      if (readAlready(err)) return;
      onError(err);
      return refresh();
    },
    mutationKey: photoWorkKey(projectId, 'exclude'),
    mutationFn: (v: { selection: PhotoSelection; count: number }) =>
      write(() => need(organize).exclude(projectId, v.selection)),
    onSuccess: () => refresh(),
  });
}

/** 제외한 사진을 되돌린다. 결과는 사진 목록에 보이고, 제외한 사진 창이 열려 있으면 그 목록에도 보인다. */
export function useRestorePhotos(projectId: string) {
  const write = usePhotoWrite(projectId, 'restore', [
    keys.dataset(projectId),
    organizeKeys.excluded(projectId),
  ]);
  const organize = useApi().organize;
  const refresh = useRefreshPhotos(projectId);
  return useSaveMutation({
    mutationKey: photoWorkKey(projectId, 'restore'),
    mutationFn: ({ ids, revisions }: { ids: string[]; revisions: Record<string, number> }) =>
      write(() => need(organize).restore(projectId, ids, revisions)),
    onError: (err) => (readAlready(err) ? undefined : refresh()),
    onSuccess: () => refresh(),
  });
}

export function useExcludedPhotos(projectId: string, enabled: boolean) {
  const organize = useApi().organize;
  return useInfiniteQuery({
    queryKey: organizeKeys.excluded(projectId),
    queryFn: ({ pageParam }) => (organize as OrganizeApi).listExcluded(projectId, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.nextCursor,
    enabled: Boolean(organize) && enabled,
  });
}

export function usePurgeExcluded(projectId: string) {
  const write = usePhotoWrite(projectId, 'purge', [organizeKeys.excluded(projectId)]);
  const organize = useApi().organize;
  const refresh = useRefresh(projectId);
  return useSaveMutation({
    mutationKey: photoWorkKey(projectId, 'purge'),
    mutationFn: ({ ids, revisions }: { ids: string[]; revisions: Record<string, number> }) =>
      write(() => need(organize).purgeExcluded(projectId, ids, revisions)),
    onError: (err) => (readAlready(err) ? undefined : refresh()),
    onSuccess: refresh,
  });
}
