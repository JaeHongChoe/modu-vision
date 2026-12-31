import {
  askDecision,
  storedAfterLoss,
  Unsaved,
  type AskedDecision,
  type SentDecision,
} from './unsaved';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import { readError } from '../../messages.sfRun';
import { useQueryClient } from '@tanstack/react-query';
import { useContext, useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import {
  ApiError,
  settleDecision,
  useApi,
  useCloseInspectionRecord,
  useDecideInspection,
  useUndoInspection,
  type InspectionRow,
  type InspectionRun,
} from '../../api';
import {
  isRecheck,
  canOverride,
  canUndo,
  isCarried,
  isPending,
  rowVerdict,
} from '../../domain/inspection';
import type { SeenRecord } from '../../domain/seenRecord';
import { inspection as M } from '../../messages';

export interface LastDecision {
  rowId: number;
  /** 화면에 보일 판정 이름 */
  label: string;
  /** 서버가 확정을 기록하고 돌려준 행. 목록을 다시 읽기 전에도 이 번호로 되돌릴 수 있다. */
  row: InspectionRow;
}

/**
 * 이 화면에서 기록을 마친 확정과 되돌리기가 재검 수를 바꾼 값: 재검이 끝나면 -1, 재검이 되면 +1,
 * 재검 사진의 판정을 기록했지만 재검으로 남으면 0.
 * at: 줄면 보낸 시각, 늘면 서버가 기록을 돌려준 시각. 요약에 이미 들어갔는지 알 수 없을 때
 * 남은 수가 적은 쪽이 아니라 많은 쪽으로 어긋나게 한다.
 */
export interface DecisionEvent {
  at: number;
  delta: number;
}

/**
 * 한 장씩 확인의 확인 대기 수. 읽은 쪽이 전부면 읽은 행에서 센다.
 * 아직 읽지 않은 쪽이 있으면 서버가 센 수(검사 요약)를 쓰되, 요약을 받은 뒤에 보낸 확정을 뺀다. 그런 확정은 요약에
 * 들어 있을 수 없으므로 같은 한 장을 두 번 빼지 않는다. 요약보다 먼저 보낸 확정은 응답이 요약보다 늦게 와도 빼지 않고
 * 다음 요약을 기다린다(이미 들어갔는지 알 수 없다). 읽은 행에서 센 수보다 작게 보이지 않는다.
 */
export function remainingReview(input: {
  loaded: number;
  hasMore: boolean;
  serverCount: number;
  /** 검사 요약을 받은 시각 (react-query dataUpdatedAt) */
  summaryAt: number;
  /** 재검을 끝내는 확정 가운데 아직 서버 응답이 없는 것을 보낸 시각 */
  sending: readonly number[];
  events: readonly DecisionEvent[];
}): number {
  if (!input.hasMore) return input.loaded;
  const sending = input.sending.filter((at) => at > input.summaryAt).length;
  const unseen = input.events.reduce((n, e) => (e.at > input.summaryAt ? n + e.delta : n), 0);
  return Math.max(input.loaded, input.serverCount - sending + unseen);
}

/** 보낸 뒤 응답을 기다리는 확정 한 건 */
export interface OnTheWay {
  /** 보낸 시각 */
  at: number;
  /** 누를 때 재검이었다 */
  recheck: boolean;
  /** 기록되면 재검이 끝나는 판정이다. 합격은 두 번째 확인을 기다릴 수 있어 응답이 올 때까지 재검으로 센다. */
  leaves: boolean;
}

/** 이 화면이 보낸 확정의 상태 */
export interface DecisionMarks {
  /** 이 화면이 보낸 요청이 가고 있는 사진. 서버의 답을 알면 그 답이 무엇이든 여기에서 빠진다. */
  onWay: ReadonlyMap<number, OnTheWay>;
  /** 서버가 기록하고 돌려준 행 (목록을 다시 읽기 전에도 저장된 판정을 바로 보인다) */
  saved: ReadonlyMap<number, InspectionRow>;
  /** 기록을 마친 확정·되돌리기가 재검 수를 바꾼 값 (요약을 다시 읽기 전의 수를 맞춘다) */
  events: readonly DecisionEvent[];
}

export type MarkAction =
  | { type: 'sent'; row: InspectionRow; choice: string; at: number; sorting: boolean }
  | { type: 'stored'; row: InspectionRow; sorting: boolean }
  | { type: 'failed'; id: number }
  | {
      type: 'undone';
      row: InspectionRow;
      restored: InspectionRow;
      sentAt: number;
      at: number;
      sorting: boolean;
    }
  | { type: 'listed'; rows: readonly InspectionRow[] };

export const noMarks: DecisionMarks = { onWay: new Map(), saved: new Map(), events: [] };

const without = <T>(map: ReadonlyMap<number, T>, ids: readonly number[]) => {
  const next = new Map(map);
  for (const id of ids) next.delete(id);
  return next;
};

export function decisionMarks(state: DecisionMarks, action: MarkAction): DecisionMarks {
  switch (action.type) {
    case 'sent': {
      const { row, choice, at, sorting } = action;
      if (state.onWay.has(row.id)) return state;
      const recheck = isRecheck(row, sorting);
      const mark = { at, recheck, leaves: recheck && (sorting || choice !== 'OK') };
      return { ...state, onWay: new Map(state.onWay).set(row.id, mark) };
    }
    case 'stored': {
      const { row, sorting } = action;
      const sent = state.onWay.get(row.id);
      const saved = new Map(state.saved).set(row.id, row);
      const delta = isRecheck(row, sorting) ? 0 : -1;
      return {
        onWay: without(state.onWay, [row.id]),
        saved,
        events: sent?.recheck ? [...state.events, { at: sent.at, delta }] : state.events,
      };
    }
    case 'failed':
      return { ...state, onWay: without(state.onWay, [action.id]) };
    case 'undone': {
      const { row, restored, sorting } = action;
      const delta = Number(isRecheck(restored, sorting)) - Number(isRecheck(row, sorting));
      const at = delta < 0 ? action.sentAt : action.at;
      return {
        onWay: state.onWay,
        saved: without(state.saved, [row.id]),
        events: delta ? [...state.events, { at, delta }] : state.events,
      };
    }
    case 'listed': {
      // 방금 저장한 판정을 다른 창에서 되돌렸다면 이 창에서도 다시 확인할 수 있어야 한다.
      const superseded = action.rows.filter((r) => {
        const prior = state.saved.get(r.id);
        return prior && r.decisionRevision > prior.decisionRevision;
      });
      if (!superseded.length) return state;
      return {
        ...state,
        saved: without(
          state.saved,
          superseded.map((r) => r.id),
        ),
      };
    }
  }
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
 * 이견 정리 창에 보일 두 의견: 먼저 기록한 의견과 다른 사람의 의견. 서버가 이견으로 표시한 사진은 서버의 값을 쓴다.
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
 * 화면에 보일 행: 방금 저장한 응답이 목록의 행보다 새로우면 그것을 쓴다. 기록 번호가 같으면 목록의 행이다:
 * 두 번째 사람의 동의는 기록 번호를 바꾸지 않으므로 저장할 때의 응답이 더 오래된 상태일 수 있다.
 * 되돌린 뒤에는 저장한 응답을 지우므로 목록의 행으로 돌아간다.
 */
export function latestRow(row: InspectionRow, saved: ReadonlyMap<number, InspectionRow>) {
  const s = saved.get(row.id);
  return s && s.decisionRevision > row.decisionRevision ? { ...row, ...s } : row;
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
  const { failed, fail, forget, absent } = useContext(Unsaved);
  const failedNow = useRef(failed);
  failedNow.current = failed;
  const decide = useDecideInspection(projectId, run.id);
  const closeMutation = useCloseInspectionRecord(projectId, run.id);
  const undoMutation = useUndoInspection(projectId, run.id);
  const api = useApi();
  const qc = useQueryClient();
  const runId = run.id;
  const readRow = useCallback(
    async (rowId: number) => {
      const page = await api.listInspectionRows(projectId, runId, { after: rowId - 1, limit: 1 });
      return page.items.find((r) => r.id === rowId);
    },
    [api, projectId, runId],
  );
  /** 방금 기록한 확정 (Z로 되돌릴 수 있다) */
  const [last, setLast] = useState<LastDecision | null>(null);
  const order = useRef(0);
  // 같은 사진을 다시 저장하면 이전 오류와 되돌리기 안내는 더 이상 해당하지 않는다.
  const rowNotice = useRef<{ id: number; dismiss: () => void } | null>(null);
  const sorting = run.mode === 'sorting';
  const [marks, mark] = useReducer(decisionMarks, noMarks);
  const { onWay, saved, events } = marks;
  /** 보낸 요청의 답을 아직 모르는 사진. 화면을 다시 그리기 전에 온 두 번째 누름도 이것으로 막는다. */
  const sent = useRef(new Set<number>());
  useEffect(() => {
    if (decisionMarks(marks, { type: 'listed', rows }) !== marks) mark({ type: 'listed', rows });
  }, [rows, marks]);
  const policy = useRef(run.policyRevision);
  policy.current = run.policyRevision;

  /**
   * 답을 받지 못했거나 거절된 확정을 맺는다. 보낸 그대로 저장되어 있으면 저장된 것이고 화면의 목록과 요약도 그 행에 맞춘다.
   * 읽지 못했으면 저장되었는지 모르는 것으로 남기고, 사람이 누르면 다시 읽는다. 나중에 보낸 것이 거절되었다고 해서 앞서
   * 답을 잃은 것까지 저장되지 않았다고 하지 않는다.
   */
  const settleFailure = useCallback(
    async (
      row: InspectionRow,
      sentAs: SentDecision,
      error: unknown,
      onStored: (recorded: InspectionRow) => void,
      note = sentAs.closureReason,
    ) => {
      const earlier = failedNow.current.get(row.id)?.unknown?.sent ?? [];
      const lost = isUnknownOutcome(error) ? [sentAs, ...earlier] : earlier;
      /** 저장된 것이 마지막에 누른 판정이면 저장된 것이다. 앞서 누른 다른 판정이면 마지막 것은 저장되지 않았다. */
      const stored = (asked: AskedDecision) => {
        if (asked.is !== 'stored') return false;
        settleDecision(qc, projectId, runId, asked.row);
        const last =
          asked.sent.choice === sentAs.choice && asked.sent.closureReason === sentAs.closureReason;
        if (last) onStored(asked.row);
        return last;
      };
      const asked = await storedAfterLoss(error, sentAs, () => readRow(row.id), earlier);
      if (stored(asked)) return;
      sent.current.delete(row.id);
      const unknown = asked.is === 'unknown';
      const check = async () => {
        if (sent.current.has(row.id)) return;
        const again = await askDecision(lost, () => readRow(row.id));
        // 읽는 동안 다시 눌렀으면 그 확정이 정한다.
        if (sent.current.has(row.id) || again.is === 'unknown') return;
        if (!stored(again)) absent(row.id);
      };
      fail(
        row,
        sentAs.choice,
        error,
        note,
        unknown ? { sent: lost, at: Date.now(), check } : undefined,
      );
      mark({ type: 'failed', id: row.id });
      const reason = decisionError(error, row);
      const conflict = error instanceof ApiError && error.code === 'revision_conflict';
      const text = !unknown
        ? asked.is === 'stored'
          ? readError.storedEarlier
          : reason
        : isUnknownOutcome(error) || conflict
          ? readError.unknownOne
          : readError.refusedLater(reason);
      rowNotice.current = { id: row.id, dismiss: notify(`${M.rowNo(row.id)} · ${text}`) };
    },
    [absent, fail, notify, projectId, qc, readRow, runId],
  );

  const record = useCallback(
    (
      row: InspectionRow,
      choice: { decision: string; label: string; closureReason?: string },
      /** 확정을 누른 순간까지 사진이 화면에 보인 시간 (ms) */
      visibleMs?: number,
      seen?: SeenRecord,
    ) => {
      if (sent.current.has(row.id)) return;
      sent.current.add(row.id);
      // 응답이 뒤바뀌어도 마지막에 누른 사진만 '방금 확정'에 남긴다.
      const request = ++order.current;
      setLast(null);
      mark({ type: 'sent', row, choice: choice.decision, at: Date.now(), sorting });
      const onStored = (recorded: InspectionRow) => {
        sent.current.delete(row.id);
        forget(row.id);
        mark({ type: 'stored', row: recorded, sorting });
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
      };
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
            seen,
          },
        })
        .then(onStored, (e: unknown) =>
          // 답만 잃었으면 저장되었을 수 있다. 묻는 동안은 기록하는 중이고, 같은 사진의 누름은 받지 않는다.
          settleFailure(
            row,
            {
              revision: row.decisionRevision,
              choice: choice.decision,
              closureReason: choice.closureReason,
            },
            e,
            onStored,
          ),
        );
    },
    [decide, notify, sorting, forget, settleFailure],
  );

  /** 사진 없이 남은 기록을 닫는다. 판정이 아니므로 '방금 확정'과 되돌리기에는 남기지 않는다. */
  const close = useCallback(
    (row: InspectionRow, note: string) => {
      if (sent.current.has(row.id)) return;
      sent.current.add(row.id);
      mark({ type: 'sent', row, choice: 'handled', at: Date.now(), sorting });
      const onClosed = (closed: InspectionRow) => {
        sent.current.delete(row.id);
        forget(row.id);
        if (rowNotice.current?.id === row.id) {
          rowNotice.current.dismiss();
          rowNotice.current = null;
        }
        mark({ type: 'stored', row: closed, sorting });
      };
      closeMutation
        .mutateAsync({ rowId: row.id, note })
        .then(onClosed, (e: unknown) =>
          settleFailure(
            row,
            { revision: row.decisionRevision, choice: null, closureReason: note },
            e,
            onClosed,
          ),
        );
    },
    [closeMutation, sorting, forget, settleFailure],
  );

  /** 확정한 행을 되돌린다. 행의 최신 기록 번호가 필요하다. */
  const undo = useCallback(
    (row: InspectionRow) => {
      if (!canUndo(row) || undoMutation.isPending) return false;
      const sentAt = Date.now();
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
            mark({ type: 'undone', row, restored, sentAt, at: Date.now(), sorting });
            setLast((l) => (l?.rowId === row.id ? null : l));
            // 되돌리면 바로 앞의 상태가 된다: 앞선 사람의 판정, 재검 대기, 또는 자동 판정
            // 다른 사람의 확정에는 되돌리기가 아니라 다른 의견이 기록되었다 (서버가 같은 차수에서 알려 준 대로).
            const outcome =
              row.undoRecords === 'disagreement'
                ? M.undoDisagreed
                : restored.decision !== null && !restored.needsReview
                  ? rowVerdict(restored, sorting).waiting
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
    [undoMutation, notify, sorting],
  );

  /** 이 화면이 보낸 요청이 가고 있는 사진 */
  const claimed = useMemo<ReadonlySet<number>>(() => new Set(onWay.keys()), [onWay]);
  /** 이 화면에서 판정한 사진. 재검으로 남아도 다음 사진으로 저절로 다시 열지 않는다. */
  const visited = useMemo<ReadonlySet<number>>(
    () => new Set([...onWay.keys(), ...saved.keys()]),
    [onWay, saved],
  );
  const leaving = [...onWay].filter(([, m]) => m.leaves);

  return {
    last,
    clear: () => setLast(null),
    claimed,
    visited,
    saved,
    /** 저장 중인 재검 판정 수 */
    inFlight: [...onWay.values()].filter((m) => m.recheck).length,
    leaving: new Set(leaving.map(([id]) => id)),
    sending: leaving.map(([, m]) => m.at),
    events,
    record,
    close,
    undo,
    undoing: undoMutation.isPending,
    busy: decide.isPending || closeMutation.isPending || undoMutation.isPending,
  };
}
