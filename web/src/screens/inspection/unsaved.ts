import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ApiError, useApi, type InspectionRow, type InspectionRun } from '../../api';
import { isPending, saidDecision } from '../../domain/inspection';

export const disconnected = (error: unknown) =>
  error instanceof ApiError && error.code === 'unreachable';

interface FailedDecision {
  row: InspectionRow;
  revision: number;
  choice: string | null;
  note?: string;
}

export function newerVerdict(row: InspectionRow, prior: FailedDecision) {
  return (
    row.decisionRevision > prior.revision &&
    !isPending(row) &&
    row.decision !== null &&
    !row.decisionSourceRun
  );
}

/** 검사 주소를 벗어나면 버린다. 누른 값은 서버 기록과 대조할 때만 쓴다. */
export function useUnsavedDecisions() {
  const [failed, setFailed] = useState<ReadonlyMap<number, FailedDecision>>(new Map());
  const [lostAt, setLostAt] = useState(0);
  const fail = useCallback(
    (row: InspectionRow, choice: string | null, error: unknown, note?: string) => {
      if (disconnected(error)) setLostAt(Date.now());
      setFailed((previous) =>
        new Map(previous).set(row.id, { row, revision: row.decisionRevision, choice, note }),
      );
    },
    [],
  );
  const forget = useCallback((id: number) => {
    setFailed((previous) => {
      if (!previous.has(id)) return previous;
      const next = new Map(previous);
      next.delete(id);
      return next;
    });
  }, []);
  const reconcile = useCallback((row: InspectionRow) => {
    setFailed((previous) => {
      const prior = previous.get(row.id);
      if (!prior || row.decisionRevision < prior.row.decisionRevision) return previous;
      const next = new Map(previous);
      if (
        (prior.choice === null && row.handled) ||
        (prior.choice !== null && newerVerdict(row, prior) && saidDecision(row) === prior.choice)
      )
        next.delete(row.id);
      else if (row.decisionRevision > prior.row.decisionRevision)
        next.set(row.id, { ...prior, row });
      else return previous;
      return next;
    });
  }, []);
  return { failed, fail, forget, reconcile, lostAt };
}

export const Unsaved = createContext<ReturnType<typeof useUnsavedDecisions>>({
  failed: new Map(),
  fail: () => {},
  forget: () => {},
  reconcile: () => {},
  lostAt: 0,
});

/** 다른 사람이 확정하면 재검 목록에서 빠질 수 있다. 필터나 쪽 밖의 사진은 번호로 다시 읽는다. */
export function useReconcileDecisions(
  projectId: string,
  run: InspectionRun,
  rows: InspectionRow[],
) {
  const api = useApi();
  const { failed, reconcile } = useContext(Unsaved);
  const missing = [...failed.keys()].filter((id) => !rows.some((row) => row.id === id));
  const extra = useQuery<InspectionRow[]>({
    queryKey: ['unsavedRows', projectId, run.id, run.decisionVersion, missing],
    enabled: missing.length > 0,
    gcTime: 0,
    refetchInterval: (q) => (q.state.error ? 10_000 : false),
    queryFn: async ({ signal }) => {
      const found: InspectionRow[] = [];
      for (const id of missing) {
        signal.throwIfAborted();
        const page = await api.listInspectionRows(projectId, run.id, { after: id - 1, limit: 1 });
        const row = page.items.find((r) => r.id === id);
        if (row) found.push(row);
      }
      return found;
    },
  });
  useEffect(() => {
    if (!failed.size) return;
    for (const row of [...rows, ...(extra.data ?? [])]) {
      if (failed.has(row.id)) reconcile(row);
    }
  }, [rows, failed, reconcile, extra.data]);
}
