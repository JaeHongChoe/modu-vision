import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useInspectionRows, type InspectionRow, type InspectionRun } from '../../api';
import { filterVerdicts, mergeRows, sortForReview, type RowFilter } from '../../domain/inspection';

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
) {
  const qc = useQueryClient();
  // 검사가 진행되거나 상태가 바뀔 때마다(끝나는 순간 포함) 읽은 쪽을 처음부터 다시 읽는다.
  useEffect(() => {
    void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, run.id] });
  }, [qc, projectId, run.id, run.processed, run.state, run.reviewCount]);
  const wants = new Set(filterVerdicts(filter));
  const id = (on: boolean) => (on ? run.id : undefined);
  const review = useInspectionRows(projectId, id(wants.has('REVIEW')), 'REVIEW', order);
  const fail = useInspectionRows(projectId, id(wants.has('NG')), 'NG', order);
  const pass = useInspectionRows(
    projectId,
    id(wants.has('OK') && run.mode === 'inspection'),
    'OK',
    order,
  );
  // 종류 분류: 판정이 비어 있는 사진(예측한 종류가 답)은 판정으로 거를 수 없어 전체에서 받는다.
  const rest = useInspectionRows(
    projectId,
    id(run.mode === 'sorting' && filter === 'all'),
    undefined,
  );
  const queries = [review, fail, pass, rest];
  const rows: InspectionRow[] = sortForReview(
    mergeRows(...queries.map((q) => q.data?.pages.flatMap((p) => p.items) ?? [])),
    rank,
  );
  return {
    rows,
    loading: queries.some((q) => q.isLoading),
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
