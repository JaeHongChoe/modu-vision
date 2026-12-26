import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  useCloseInspectionRecord,
  useDecideInspection,
  useUndoInspection,
  type InspectionRow,
  type InspectionRun,
} from '../../api';
import {
  asksDecision,
  canOverride,
  canUndo,
  isCarried,
  isPending,
  rowVerdict,
} from '../../domain/inspection';
import { inspection as M } from '../../messages';

export interface LastDecision {
  rowId: number;
  /** 화면에 보일 판정 이름 */
  label: string;
  /** 서버가 확정을 기록하고 돌려준 행. 목록을 다시 읽기 전에도 이 번호로 되돌릴 수 있다. */
  row: InspectionRow;
}

/** 이 화면에서 기록한 확정·되돌리기가 남은 재검 수를 바꾼 값(-1, +1)과 서버가 기록을 돌려준 시각 */
export interface DecisionEvent {
  at: number;
  delta: number;
}

/**
 * 한 장씩 확인의 남은 재검 수. 읽은 쪽이 전부면 읽은 행에서 센다.
 * 아직 읽지 않은 쪽이 있으면 서버가 센 수(검사 요약)를 쓰되, 요약을 받은 뒤에 기록한 확정과 아직 기록 중인 확정을 빼서
 * 빠르게 확정하는 동안 요약을 다시 읽기를 기다리지 않고 수가 줄어든다. 읽은 행에서 센 수보다 작게 보이지 않는다.
 */
export function remainingReview(input: {
  loaded: number;
  hasMore: boolean;
  serverCount: number;
  /** 검사 요약을 받은 시각 (react-query dataUpdatedAt) */
  summaryAt: number;
  /** 보낸 뒤 아직 서버 응답이 없는 확정 수 (재검 대기였던 사진만) */
  inFlight: number;
  events: readonly DecisionEvent[];
}): number {
  if (!input.hasMore) return input.loaded;
  const unseen = input.events.reduce((n, e) => (e.at > input.summaryAt ? n + e.delta : n), 0);
  return Math.max(input.loaded, input.serverCount - input.inFlight + unseen, 0);
}

/**
 * 되돌릴 행. 확정을 기록한 응답과 목록의 행 중 기록 번호가 더 새로운 쪽이다.
 * 목록은 확정 뒤 다시 읽을 때까지 확정 전 행(판정 없음, 옛 번호)을 들고 있어, 그것만 보면
 * "기록했습니다"가 보인 직후의 되돌리기가 아무 일도 하지 않거나 오래된 번호로 거절된다.
 */
export function undoTarget(
  last: LastDecision | null,
  rows: readonly InspectionRow[],
): InspectionRow | undefined {
  if (!last) return undefined;
  const live = rows.find((r) => r.id === last.rowId);
  return live && live.decisionRevision >= last.row.decisionRevision ? live : last.row;
}

/** 방금 확정한 기록만 단축키로 되돌린다. 다른 창의 정정은 해당 사진을 다시 열어 확인해야 한다. */
export function currentLast(last: LastDecision | null, rows: readonly InspectionRow[]) {
  const latest = undoTarget(last, rows);
  return last &&
    latest?.decisionRevision === last.row.decisionRevision &&
    latest.decision === last.row.decision
    ? last
    : null;
}

/**
 * 누른 단추가 아니라 서버가 저장한 것. 저장한 뒤의 문장과 되돌리기 단추는 이 값만 따른다.
 * disagreement: 다른 사람의 판정과 달라 다른 의견으로 남았다. review: 기록했지만 사진은 재검으로 돌아갔다.
 * waiting: 이 사람의 합격이 남았으나 지금 판정은 재검이다(두 번째 확인, 내보낼 수 없는 합격).
 */
export function storedAs(
  recorded: InspectionRow,
  choice: string,
): 'decided' | 'waiting' | 'disagreement' | 'review' {
  if (recorded.needsReview) return recorded.disputedOpinion === choice ? 'disagreement' : 'review';
  return recorded.decision === 'REVIEW' ? 'waiting' : 'decided';
}

/**
 * 이견 정리 창에 보일 두 판정: 효력이 남아 있는 판정과 다른 사람의 의견. 서버가 이견으로 표시한 사진은 서버의 값을 쓴다.
 * 그 밖에는 기록된 확정이 앞의 것이다. 확정한 합격이 다른 사람의 불합격 의견 때문에 보류된 사진은 decision이 REVIEW로
 * 오므로(재검으로 바뀌는 확정은 합격뿐이다) 합격과 불합격이다.
 */
export function settlementSides(
  row: Pick<InspectionRow, 'decision' | 'disputedDecision' | 'disputedOpinion'>,
): { standing: string; opinion?: string | null } {
  if (row.disputedDecision) return { standing: row.disputedDecision, opinion: row.disputedOpinion };
  const passed = row.decision === 'OK' || row.decision === 'REVIEW';
  return passed ? { standing: 'OK', opinion: 'NG' } : { standing: 'NG', opinion: 'OK' };
}

/** 서버가 거절한 이유를 사용자 문장으로 (모르는 오류는 서버 문장). */
export function decisionError(e: unknown, row?: InspectionRow): string {
  if (!(e instanceof ApiError)) return M.decisionFailed;
  switch (e.code) {
    case 'already_decided':
      return M.alreadyDecided;
    case 'policy_changed':
      return M.policyChanged;
    case 'revision_conflict':
      return row && isCarried(row) ? M.carriedRevisionConflict : M.revisionConflict;
    case 'claimed':
      return M.claimedByOther;
    case 'no_decision':
      return M.noDecision;
    case 'not_found':
    case 'http-404':
      return M.runChanged;
    default:
      return e.message;
  }
}

/**
 * 화면에 보일 행: 방금 저장한 응답이 목록의 행보다 새로우면 그것을 쓴다.
 * 되돌린 뒤에는 저장한 응답을 지우므로 목록의 행으로 돌아간다.
 */
export function latestRow(row: InspectionRow, saved: ReadonlyMap<number, InspectionRow>) {
  const s = saved.get(row.id);
  return s && s.decisionRevision >= row.decisionRevision ? { ...row, ...s } : row;
}

/**
 * 재검 확정과 되돌리기. 둘 다 서버에 감사 기록(누가, 언제, 어떤 값에서 어떤 값으로)으로 남고,
 * 행의 확정 기록 번호와 검사 기준 번호를 함께 보내므로 오래된 화면의 저장은 409로 거절된다.
 * 거절되면 조용히 다시 시도하지 않고 이유를 알린 뒤 최신 상태를 다시 읽는다(훅이 쿼리를 무효화한다).
 */
export function useDecisions(
  projectId: string,
  run: InspectionRun,
  rows: readonly InspectionRow[],
  notify: (message: string) => () => void,
) {
  const decide = useDecideInspection(projectId, run.id);
  const closeMutation = useCloseInspectionRecord(projectId, run.id);
  const undoMutation = useUndoInspection(projectId, run.id);
  /** 방금 기록한 확정 (Z로 되돌릴 수 있다) */
  const [last, setLast] = useState<LastDecision | null>(null);
  const order = useRef(0);
  // 같은 사진을 다시 저장하면 이전 오류와 되돌리기 안내는 더 이상 해당하지 않는다.
  const rowNotice = useRef<{ id: number; dismiss: () => void } | null>(null);
  /** 기록하는 중이거나 기록한 번호 (목록을 다시 읽기 전에 같은 사진을 또 확정하지 않게 한다) */
  const [claimed, setClaimed] = useState<ReadonlySet<number>>(new Set());
  /** 서버가 기록하고 돌려준 행 (목록을 다시 읽기 전에도 저장된 판정을 바로 보인다) */
  const [saved, setSaved] = useState<ReadonlyMap<number, InspectionRow>>(new Map());
  // 방금 저장한 판정을 다른 창에서 되돌렸다면 이 창에서도 다시 확인할 수 있어야 한다.
  useEffect(() => {
    if (!saved.size) return;
    const superseded = rows.filter((r) => {
      const prior = saved.get(r.id);
      return prior && r.decisionRevision > prior.decisionRevision;
    });
    if (!superseded.length) return;
    setClaimed((old) => {
      const next = new Set(old);
      for (const row of superseded) next.delete(row.id);
      return next;
    });
    setSaved((old) => {
      const next = new Map(old);
      for (const row of superseded) next.delete(row.id);
      return next;
    });
  }, [rows, saved]);
  /** 보낸 뒤 응답을 기다리는 확정 중 재검 대기였던 사진 번호 */
  const [inFlight, setInFlight] = useState<ReadonlySet<number>>(new Set());
  /** 기록을 마친 확정·되돌리기가 남은 재검 수를 바꾼 값 (요약을 다시 읽기 전의 수를 맞춘다) */
  const [events, setEvents] = useState<readonly DecisionEvent[]>([]);
  const settle = useCallback((rowId: number, delta: number) => {
    setInFlight((s) => {
      if (!s.has(rowId)) return s;
      const next = new Set(s);
      next.delete(rowId);
      return next;
    });
    if (delta !== 0) setEvents((list) => [...list, { at: Date.now(), delta }]);
  }, []);
  const policy = useRef(run.policyRevision);
  policy.current = run.policyRevision;
  const release = useCallback((rowId: number) => {
    setClaimed((c) => {
      const next = new Set(c);
      next.delete(rowId);
      return next;
    });
  }, []);

  const record = useCallback(
    (
      row: InspectionRow,
      choice: { decision: string; label: string; closureReason?: string },
      /** 확정을 누른 순간까지 사진이 화면에 보인 시간 (ms) */
      visibleMs?: number,
    ) => {
      if (claimed.has(row.id)) return;
      // 응답이 뒤바뀌어도 마지막에 누른 사진만 '방금 확정'에 남긴다.
      const request = ++order.current;
      setLast(null);
      setClaimed((c) => new Set(c).add(row.id));
      const wasPending = asksDecision(row);
      if (wasPending) setInFlight((s) => new Set(s).add(row.id));
      // mutate()에 넘긴 콜백은 연달아 누르면 마지막 요청에서만 불린다(react-query v5). 빠르게 확정하는 동안
      // 앞선 확정의 기록·남은 수 정리가 빠지지 않도록 요청마다 끝나는 약속(promise)으로 받는다.
      decide
        .mutateAsync({
          rowId: row.id,
          decision: choice.decision,
          guard: {
            revision: row.decisionRevision,
            policyRevision: policy.current,
            closureReason: choice.closureReason,
            override: canOverride(row) && !isPending(row) && !isCarried(row) ? true : undefined,
            visibleMs,
          },
        })
        .then(
          (recorded) => {
            settle(row.id, wasPending && !asksDecision(recorded) ? -1 : 0);
            // 확정이 아닌 것은 '방금 확정'에 올리지 않는다. 화면은 저장된 것 한 가지만 말한다.
            const stored = storedAs(recorded, choice.decision);
            if (stored === 'disagreement')
              notify(choice.decision === 'NG' ? M.rejectedAsDisagreement : M.decidedAsDisagreement);
            if (stored === 'review') notify(`${M.rowNo(row.id)} · ${M.decidedStaysReview}`);
            if (rowNotice.current?.id === row.id) {
              rowNotice.current.dismiss();
              rowNotice.current = null;
            }
            if (request === order.current && (stored === 'decided' || stored === 'waiting'))
              setLast({ rowId: row.id, label: choice.label, row: recorded });
            setSaved((m) => new Map(m).set(row.id, recorded));
          },
          (e: unknown) => {
            settle(row.id, 0);
            release(row.id);
            rowNotice.current = {
              id: row.id,
              dismiss: notify(`${M.rowNo(row.id)} · ${decisionError(e, row)}`),
            };
          },
        );
    },
    [claimed, decide, notify, release, settle],
  );

  /** 사진 없이 남은 기록을 닫는다. 판정이 아니므로 '방금 확정'과 되돌리기에는 남기지 않는다. */
  const close = useCallback(
    (row: InspectionRow, note: string) => {
      if (claimed.has(row.id)) return;
      setClaimed((c) => new Set(c).add(row.id));
      setInFlight((s) => new Set(s).add(row.id));
      closeMutation.mutateAsync({ rowId: row.id, note }).then(
        (closed) => {
          settle(row.id, -1);
          setSaved((m) => new Map(m).set(row.id, closed));
        },
        (e: unknown) => {
          settle(row.id, 0);
          release(row.id);
          rowNotice.current = {
            id: row.id,
            dismiss: notify(`${M.rowNo(row.id)} · ${decisionError(e, row)}`),
          };
        },
      );
    },
    [claimed, closeMutation, notify, release, settle],
  );

  /** 확정한 행을 되돌린다. 행의 최신 기록 번호가 필요하다. */
  const undo = useCallback(
    (row: InspectionRow) => {
      if (!canUndo(row) || undoMutation.isPending) return false;
      undoMutation.mutate(
        {
          rowId: row.id,
          guard: {
            revision: row.decisionRevision,
            policyRevision: policy.current,
            records: row.undoRecords ?? undefined,
          },
        },
        {
          onSuccess: (restored) => {
            settle(row.id, asksDecision(restored) && !asksDecision(row) ? 1 : 0);
            release(row.id);
            setSaved((m) => {
              const next = new Map(m);
              next.delete(row.id);
              return next;
            });
            setLast((l) => (l?.rowId === row.id ? null : l));
            // 되돌리면 바로 앞의 상태가 된다: 앞선 사람의 판정, 재검 대기, 또는 자동 판정
            // 다른 사람의 확정에는 되돌리기가 아니라 다른 의견이 기록되었다 (서버가 같은 차수에서 알려 준 대로).
            const outcome =
              row.undoRecords === 'disagreement'
                ? M.undoDisagreed
                : restored.decision !== null && !restored.needsReview
                  ? rowVerdict(restored, run.mode === 'sorting').waiting
                    ? M.undoRestoredWaiting
                    : M.undoRestored
                  : restored.verdict === 'REVIEW' || restored.needsReview
                    ? M.undone
                    : M.undoAutomatic;
            rowNotice.current = {
              id: row.id,
              dismiss: notify(`${M.rowNo(row.id)} · ${outcome}`),
            };
          },
          onError: (e) => {
            setLast((l) => (l?.rowId === row.id ? null : l));
            notify(`${M.rowNo(row.id)} · ${decisionError(e)}`);
          },
        },
      );
      return true;
    },
    [undoMutation, release, notify, settle, run.mode],
  );

  return {
    last,
    clear: () => setLast(null),
    claimed,
    saved,
    inFlight: inFlight.size,
    events,
    record,
    close,
    undo,
    undoing: undoMutation.isPending,
    busy: decide.isPending || closeMutation.isPending || undoMutation.isPending,
  };
}
