import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useQuery } from '../../api/cacheWrite';
import { ApiError, useApi, type InspectionRow, type InspectionRun } from '../../api';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import { isPending, saidDecision } from '../../domain/inspection';
import { within } from '../../domain/within';

export const disconnected = (error: unknown) =>
  error instanceof ApiError && error.code === 'unreachable';

interface FailedDecision {
  row: InspectionRow;
  revision: number;
  choice: string | null;
  note?: string;
  /** 저장하지 못한 것이 아니라, 저장되었는지 모른다. 다시 읽어 확인한다. */
  unknown?: Unheard | undefined;
}

/** 답을 잃었고 다시 읽지도 못한 확정. 보낸 것과, 서버에 다시 묻는 일 */
export interface Unheard {
  sent: readonly SentDecision[];
  /** 모르게 된 시각. 그 뒤에 시작한 읽기만 이것을 맺는다. */
  at: number;
  check: () => Promise<void>;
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
  // 두 필드 모두 서버에서 앞뒤 공백만 제거한다. 처리 완료는 판 번호가 오르지 않는다.
  const reason = sent.closureReason?.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, '');
  if (sent.choice === null) return !!row.handled && row.handled.note === reason;
  if (row.decisionRevision <= sent.revision) return false;
  if ((row.closureReason ?? undefined) !== reason) return false;
  if (row.needsReview) return row.disputedOpinion === sent.choice;
  return (
    saidDecision(row) === sent.choice &&
    !row.decisionSourceRun &&
    row.undoRecords !== 'disagreement'
  );
}

/** 답을 잃은 확정을 서버에 물을 때 기다리는 시간. 이보다 늦으면 저장되었는지 모르는 것으로 두고 사람이 다시 묻는다. */
export const ASK_AGAIN_MS = 10_000;

/** stored: 보낸 그대로 있다. absent: 다른 판정이 있거나 판정이 없다. unknown: 읽지 못했다. */
export type AskedDecision =
  { is: 'stored'; row: InspectionRow; sent: SentDecision } | { is: 'absent' } | { is: 'unknown' };

/** 그 사진의 지금 기록을 한 번 읽어, 보낸 것 가운데 하나가 그대로 저장되어 있는지 본다. 다시 보내지는 않는다. */
export async function askDecision(
  sent: readonly SentDecision[],
  read: () => Promise<InspectionRow | undefined>,
): Promise<AskedDecision> {
  const row = await within(ASK_AGAIN_MS, read).catch(() => undefined);
  if (!row) return { is: 'unknown' };
  const found = sent.find((one) => storedAsSent(row, one));
  return found ? { is: 'stored', row, sent: found } : { is: 'absent' };
}

/**
 * 확정의 답을 받지 못했으면 실패라고 말하기 전에 그 사진의 지금 기록을 묻는다. 서버가 거절한 확정은 저장되지 않았으므로 묻지
 * 않는다. 다만 그 앞에 답을 잃은 확정(earlier)이 있으면, 나중 것의 거절로는 앞의 것을 알 수 없어 묻는다.
 */
export async function storedAfterLoss(
  error: unknown,
  sent: SentDecision,
  read: () => Promise<InspectionRow | undefined>,
  earlier: readonly SentDecision[] = [],
): Promise<AskedDecision> {
  const all = isUnknownOutcome(error) ? [sent, ...earlier] : earlier;
  return all.length ? askDecision(all, read) : { is: 'absent' };
}

/** 검사 주소를 벗어나면 버린다. 누른 값은 서버 기록과 대조할 때만 쓴다. */
export function useUnsavedDecisions() {
  const [failed, setFailed] = useState<ReadonlyMap<number, FailedDecision>>(new Map());
  const [lostAt, setLostAt] = useState(0);
  const fail = useCallback(
    (
      row: InspectionRow,
      choice: string | null,
      error: unknown,
      note?: string,
      unknown?: Unheard,
    ) => {
      if (disconnected(error)) setLostAt(Date.now());
      setFailed((previous) =>
        new Map(previous).set(row.id, {
          row,
          revision: row.decisionRevision,
          choice,
          note,
          ...(unknown ? { unknown } : {}),
        }),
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
  /** 다시 읽었더니 답을 잃었던 확정이 서버에 없다. 이제 저장되지 않은 판정이다. */
  const absent = useCallback((id: number) => {
    setFailed((previous) => {
      const prior = previous.get(id);
      if (!prior?.unknown) return previous;
      return new Map(previous).set(id, { ...prior, unknown: undefined });
    });
  }, []);
  const reconcile = useCallback((row: InspectionRow) => {
    setFailed((previous) => {
      const prior = previous.get(row.id);
      if (!prior || row.decisionRevision < prior.row.decisionRevision) return previous;
      const next = new Map(previous);
      if (
        prior.unknown?.sent.some((sent) => storedAsSent(row, sent)) ||
        storedAsSent(row, {
          revision: prior.revision,
          choice: prior.choice,
          closureReason: prior.note,
        }) ||
        // 다른 사람이 같은 일반 판정을 확정했으면 다시 확인할 필요가 없다. 마감 사유는 별개다.
        (prior.choice !== null &&
          !prior.note &&
          !row.closureReason &&
          newerVerdict(row, prior) &&
          saidDecision(row) === prior.choice)
      )
        next.delete(row.id);
      else if (
        row.decisionRevision > prior.row.decisionRevision ||
        (row.handled && !prior.row.handled)
      )
        // 새 기록이 보낸 것과 다르다: 답을 잃었던 확정은 저장되지 않았다.
        next.set(row.id, { ...prior, row, unknown: undefined });
      else return previous;
      return next;
    });
  }, []);
  return { failed, fail, forget, absent, reconcile, lostAt };
}

export const Unsaved = createContext<ReturnType<typeof useUnsavedDecisions>>({
  failed: new Map(),
  fail: () => {},
  forget: () => {},
  absent: () => {},
  reconcile: () => {},
  lostAt: 0,
});

/**
 * 다른 사람이 확정하면 재검 목록에서 빠질 수 있다. 필터나 쪽 밖의 사진은 번호로 다시 읽는다. 저장되었는지 모르는 사진은
 * 목록에 있어도 따로 다시 읽는다: 화면의 목록은 답을 잃기 전에 읽은 것일 수 있다.
 */
export function useReconcileDecisions(
  projectId: string,
  run: InspectionRun,
  rows: InspectionRow[],
) {
  const api = useApi();
  const { failed, reconcile, absent } = useContext(Unsaved);
  const missing = [...failed].flatMap(([id, { unknown }]) =>
    unknown || !rows.some((row) => row.id === id) ? id : [],
  );
  const since = [...failed.values()].map(({ unknown }) => unknown?.at ?? 0);
  const extra = useQuery<InspectionRow[]>({
    queryKey: ['unsavedRows', projectId, run.id, run.decisionVersion, missing, since],
    enabled: missing.length > 0,
    gcTime: 0,
    // 정상 응답에 행이 빠져도 판정을 확인한 것은 아니다.
    refetchInterval: (q) =>
      q.state.error || q.state.data?.length !== missing.length ? ASK_AGAIN_MS : false,
    queryFn: async ({ signal }) => {
      const found: InspectionRow[] = [];
      for (const id of missing) {
        signal.throwIfAborted();
        const page = await within(ASK_AGAIN_MS, () =>
          api.listInspectionRows(projectId, run.id, { after: id - 1, limit: 1 }),
        );
        if (!page) break;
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
    // 답을 잃은 뒤에 읽었는데 보낸 판정이 없으면 저장되지 않은 것이다. 있으면 위에서 이미 뺐다.
    for (const row of extra.data ?? []) absent(row.id);
  }, [rows, failed, reconcile, absent, extra.data]);
}
