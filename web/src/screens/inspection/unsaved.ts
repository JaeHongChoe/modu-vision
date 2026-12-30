import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ApiError, useApi, type InspectionRow, type InspectionRun } from '../../api';
import { isUnknownOutcome } from '../../api/unknownOutcome';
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

/** 이 화면이 보낸 확정 한 건. choice가 null이면 사진 없이 남은 기록을 닫은 것이다. */
export interface SentDecision {
  revision: number;
  choice: string | null;
  closureReason?: string;
}

/**
 * 서버의 지금 기록이 이 화면이 보낸 확정 그대로인가. 같은 판정이라도 다른 사람이 남긴 것이면(undoRecords) 아니다.
 * 다른 사람의 판정과 달라 다른 의견으로 남은 것도 보낸 그대로 기록된 것이다.
 */
export function storedAsSent(row: InspectionRow, sent: SentDecision): boolean {
  if (sent.choice === null) return !!row.handled;
  if (row.decisionRevision <= sent.revision) return false;
  if (row.needsReview) return row.disputedOpinion === sent.choice;
  return (
    saidDecision(row) === sent.choice &&
    !row.decisionSourceRun &&
    row.undoRecords !== 'disagreement' &&
    !row.closureReason === !sent.closureReason
  );
}

/** 답을 잃은 확정을 서버에 물을 때 기다리는 시간. 이보다 늦으면 저장하지 못한 것으로 두고 다음에 읽는 목록과 맞춘다. */
export const ASK_AGAIN_MS = 10_000;

/**
 * 확정의 답을 받지 못했으면 실패라고 말하기 전에 그 사진의 지금 기록을 한 번 묻는다. 보낸 그대로 저장되어 있으면 그 행을,
 * 아니거나 알 수 없으면 null을 돌려준다. 확정을 다시 보내지는 않는다. 서버가 거절한 확정은 묻지 않는다.
 */
export async function storedAfterLoss(
  error: unknown,
  sent: SentDecision,
  read: () => Promise<InspectionRow | undefined>,
): Promise<InspectionRow | null> {
  if (!isUnknownOutcome(error)) return null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<undefined>((resolve) => {
    timer = setTimeout(() => resolve(undefined), ASK_AGAIN_MS);
  });
  try {
    const row = await Promise.race([read(), late]);
    return row && storedAsSent(row, sent) ? row : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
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
