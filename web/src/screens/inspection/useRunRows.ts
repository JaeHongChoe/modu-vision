import { useReconcileDecisions } from './unsaved';
import { inspection } from '../../messages';
import { inspectionTask } from '../../domain/tasks';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  keys,
  patchInspectionRows,
  ROW_PAGE,
  useApi,
  useInspectionRows,
  type InspectionRow,
  type InspectionRun,
  type Project,
} from '../../api';
import {
  availableReview,
  filterVerdicts,
  isPending,
  isProcessingFailed,
  mergeRows,
  openReviewCount,
  sortForReview,
  rankedForReview,
  suspicion,
  watchPeriods,
  type RowFilter,
} from '../../domain/inspection';

/** 연결한 사진이 아직 읽은 목록 밖에 있으면 그 한 장은 목록 순서에 넣지 않습니다. */
export function reviewPosition(
  at: number,
  loaded: number,
  hasMore: boolean,
  total: number | null | undefined,
  prepended: boolean,
) {
  const offset = prepended ? 1 : 0;
  if (at < offset) return null;
  const size = loaded - offset;
  const index = at + 1 - offset;
  if (total != null) return inspection.reviewPosition(index, Math.max(total, size));
  return hasMore
    ? inspection.reviewPositionMore(index, size)
    : inspection.reviewPosition(index, size);
}

/** 첫 화면·검사 기록·맡은 재검에서 열어도 같은 순서다. 쪽을 나누기 전에 서버도 같은 순위로 정렬한다. */
export function useReviewRows(
  project: Project,
  run: InspectionRun,
  filter: RowFilter,
  { machine = false, reviewing = false }: { machine?: boolean; reviewing?: boolean } = {},
) {
  const sorting = run.mode === 'sorting';
  const task = inspectionTask(project, run.mode);
  const normal = run.policy?.normalLabel ?? project.normalLabel;
  const period = useMemo(() => watchPeriods(run, normal), [run, normal]);
  const rank = useCallback(
    (row: InspectionRow) =>
      sorting
        ? null
        : suspicion(row, task, row.defectScore === undefined ? period(row).normal : null),
    [sorting, task, period],
  );
  const ordered = !sorting && (task === 'goodbad' || task === 'anomaly');
  const list = useRunRows(
    project.id,
    run,
    filter,
    rank,
    ordered ? 'defect' : 'id',
    machine,
    reviewing,
  );
  useReconcileDecisions(project.id, run, list.rows);
  return { list, rank, ranked: rankedForReview(list.rows, rank), period };
}

/** 보고 있는 사진을 잃지 않게 검사 상태가 바뀌면 확정·되돌리기를 한 사진만 갱신한다. */
function useReviewChanges(projectId: string, run: InspectionRun, reviewing: boolean) {
  const api = useApi();
  const qc = useQueryClient();
  const version = run.decisionVersion ?? 0;
  const [cursor, setCursor] = useState({ run: run.id, version });
  const after = cursor.version;
  const changed = reviewing && cursor.run === run.id && after < version;
  const updates = useQuery<{ through: number; rows: InspectionRow[] }>({
    queryKey: ['inspectionChanges', projectId, run.id, after],
    enabled: changed,
    gcTime: 0,
    refetchInterval: (q) => (q.state.error ? 10_000 : false),
    queryFn: async ({ signal }) => {
      const rows: InspectionRow[] = [];
      let id = 0;
      for (;;) {
        signal.throwIfAborted();
        const page = await api.listInspectionRows(projectId, run.id, {
          changedAfter: after,
          after: id,
          limit: ROW_PAGE,
        });
        rows.push(...page.items);
        if (page.nextCursor == null) return { through: version, rows };
        id = page.nextCursor;
      }
    },
  });
  useEffect(() => {
    if (!changed) {
      if (cursor.run !== run.id || after !== version) setCursor({ run: run.id, version });
      return;
    }
    if (updates.data) {
      patchInspectionRows(qc, projectId, run.id, updates.data.rows);
      setCursor({ run: run.id, version: updates.data.through });
    }
  }, [qc, projectId, run.id, cursor.run, after, version, changed, updates.data]);
  return changed ? updates.error : null;
}

/**
 * 검사 결과 목록. 불합격·재검을 먼저 받고, 필터에 따라 합격(또는 종류 분류의 나머지)을 이어 받는다.
 * 서버는 판정으로만 거를 수 있어서 판정마다 따로 읽어 합친다.
 */
export function useRunRows(
  projectId: string,
  run: InspectionRun,
  filter: RowFilter,
  /** 불량 가능성 (domain/inspection의 suspicion). 주면 같은 묶음 안을 의심이 큰 사진부터 놓는다. */
  rank?: (row: InspectionRow) => number | null,
  /** defect: 서버가 불량 가능성 순서로 쪽을 나눈다 (분류·이상 영역) */
  order: 'id' | 'defect' = 'id',
  machine = false,
  reviewing = false,
) {
  const qc = useQueryClient();
  // 확인 중에는 확정 응답으로 해당 행만 고쳐 쪽을 유지한다. 목록으로 돌아오거나 팀원의 확정으로
  // 요약이 바뀌면 현재 판정에 맞게 쪽을 다시 채운다. 진행 중인 검사는 새로 처리한 사진도 읽는다.
  const syncError = useReviewChanges(projectId, run, reviewing);
  const totals = reviewing
    ? null
    : JSON.stringify([
        run.decisionVersion,
        run.reviewCount,
        run.handledCount,
        run.counts,
        run.needsReviewCount,
        // 동의만 기록하거나 표본 비율을 바꾸면 첫 판정 기록 번호와 합격 수는 그대로입니다.
        run.secondCheckVersion,
        run.secondChecks,
      ]);
  const { processed, state } = run;
  const [previous, setPrevious] = useState({ processed, state, totals });
  const changed =
    processed !== previous.processed ||
    state !== previous.state ||
    (totals !== null && previous.totals !== totals);
  const wants = new Set(filterVerdicts(filter));
  const id = (on: boolean) => (on ? run.id : undefined);
  const review = useInspectionRows(projectId, id(wants.has('REVIEW')), 'REVIEW', order, !machine);
  const fail = useInspectionRows(projectId, id(wants.has('NG')), 'NG', order, !machine);
  // 확인 시작은 사용자가 아래 목록에서 고른 조건과 무관하게 재검 대기부터 열어야 한다.
  const includesPending = !machine && wants.has('REVIEW');
  const extra = useInspectionRows(
    projectId,
    id(!reviewing && !includesPending && openReviewCount(run) > 0),
    'REVIEW',
    order,
    true,
  );
  const pending = includesPending ? review : extra;
  const pendingRows = pending.data?.pages.flatMap((p) => p.items) ?? [];
  const firstPending = availableReview(pendingRows, run.reviewClaims);
  const othersOnly = !firstPending && pendingRows.some(isPending);
  // 첫 쪽을 전부 다른 사람이 맡은 경우 다음 쪽의 재검으로 시작한다.
  const { hasNextPage, isFetching, error: pendingError, fetchNextPage } = pending;
  useEffect(() => {
    if (!reviewing && othersOnly && hasNextPage && !isFetching && !pendingError)
      void fetchNextPage();
  }, [reviewing, othersOnly, hasNextPage, isFetching, pendingError, fetchNextPage]);
  const pass = useInspectionRows(
    projectId,
    id(wants.has('OK') && run.mode === 'inspection'),
    'OK',
    order,
    !machine,
  );
  // 닫은 기록의 수를 모르는 상태 응답이면 없다고 보지 않고 전체 목록을 함께 읽는다.
  const unknownHandled =
    run.mode === 'inspection' && !machine && run.handledCount === undefined && run.processed > 0;
  // 종류 분류: 판정이 비어 있는 사진(예측한 종류가 답)은 판정으로 거를 수 없어 전체에서 받는다.
  const rest = useInspectionRows(
    projectId,
    id(filter === 'all' && (run.mode === 'sorting' || unknownHandled)),
    undefined,
    'id',
    unknownHandled,
  );
  // 사진 없이 남아 처리 완료로 닫은 기록은 판정이 없어 위의 어느 목록에도 없다.
  const closed = useInspectionRows(
    projectId,
    id(run.mode === 'inspection' && !machine && filter === 'all' && (run.handledCount ?? 0) > 0),
    'HANDLED',
    'id',
    true,
  );
  const queries = [review, fail, pass, rest, closed];
  // 새 요약이 매초 와도 진행 중인 목록 요청을 취소하지 않는다. 응답 뒤 최신 요약에 맞춰 한 번 더 읽는다.
  const fetching = queries.some((q) => q.isFetching);
  const busy = fetching || extra.isFetching;
  useEffect(() => {
    if (busy || (!changed && previous.totals === totals)) return;
    if (totals !== null && previous.totals === null)
      void qc.invalidateQueries({ queryKey: keys.inspection(projectId, run.id) });
    setPrevious({ processed, state, totals });
    if (changed) void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, run.id] });
  }, [busy, changed, previous.totals, totals, processed, state, projectId, run.id, qc]);
  const listed: InspectionRow[] = sortForReview(
    mergeRows(...queries.map((q) => q.data?.pages.flatMap((p) => p.items) ?? [])),
    rank,
  );
  // 마지막 한 장을 정리하면 재검 목록에서 먼저 빠지고 다른 판정 목록에 잠시 뒤 들어온다.
  // 그 사이 확인 창을 다시 만들면 방금 한 정리도 예전 기록이 되어 Z로 되돌릴 수 없다.
  const settled = useRef<{ project: string; run: string; row: InspectionRow } | null>(null);
  const last = settled.current;
  const between =
    reviewing &&
    !listed.length &&
    (fetching || changed) &&
    last?.project === projectId &&
    last.run === run.id;
  const rows = between ? [last.row] : listed;
  useEffect(() => {
    if (between) return;
    const only = listed.length === 1 ? listed[0] : undefined;
    settled.current =
      reviewing && only?.settlement?.last?.canUndo
        ? { project: projectId, run: run.id, row: only }
        : null;
  }, [reviewing, listed, between, projectId, run.id]);
  return {
    rows,
    includesPending,
    firstPending,
    // 대기 중인 사진에만 마감 안내를 붙인다. 아직 읽지 않은 쪽은 한 장씩 확인할 때 안내한다.
    hasProcessingFailure: pendingRows.some((row) => isPending(row) && isProcessingFailed(row)),
    syncError,
    allClaimed: othersOnly && !hasNextPage && !pendingError && !isFetching && !changed,
    pendingLoading: pending.isFetching || changed,
    pendingError: pending.error,
    retryPending: pending.refetch,
    total: listTotal(
      rows.length,
      queries,
      rest.data !== undefined,
      machine && (run.needsReviewCount ?? 0) > 0,
    ),
    /** 목록을 다시 읽는 중이다: 판정이 바뀐 사진이 잠시 어느 목록에도 없을 수 있다 */
    refreshing: fetching || changed,
    loading:
      !between && (queries.some((q) => q.isLoading) || (!rows.length && (changed || fetching))),
    error: queries.find((q) => q.isError)?.error ?? null,
    hasMore: queries.some((q) => q.hasNextPage),
    loadingMore: queries.some((q) => q.isFetchingNextPage),
    loadMore: () => {
      for (const q of queries) if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage();
    },
    retry: () => {
      for (const q of queries) if (q.isError) void q.refetch();
    },
  };
}

/**
 * 목록 전체의 장수 (아직 읽지 않은 쪽 포함). 서버는 판정마다 첫 쪽에 장수를 싣는다.
 * 재검토가 필요한 사진은 재검과 원래 판정 양쪽에 들어 있을 수 있어 더하면 겹친다: 그때는 모른다(null).
 */
export function listTotal(
  loaded: number,
  queries: readonly {
    data?: { pages: readonly { total?: number | null }[] };
    hasNextPage: boolean;
  }[],
  /** 종류 분류의 전체 목록(판정으로 거르지 않은 쪽)을 받는다: 그 장수가 곧 전체다 */
  whole: boolean,
  overlap: boolean,
): number | null {
  const active = queries.filter((q) => q.data !== undefined);
  if (!active.some((q) => q.hasNextPage)) return loaded;
  const totals = active.map((q) => q.data?.pages[0]?.total);
  if (totals.some((t) => typeof t !== 'number')) return null;
  if (whole) return Math.max(...(totals as number[]));
  if (overlap && active.length > 1) return null;
  return (totals as number[]).reduce((a, b) => a + b, 0);
}
