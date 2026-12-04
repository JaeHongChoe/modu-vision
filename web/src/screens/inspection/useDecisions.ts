import { useCallback, useRef, useState } from 'react';
import {
  ApiError,
  useDecideInspection,
  useUndoInspection,
  type InspectionRow,
  type InspectionRun,
} from '../../api';
import { inspection as M } from '../../messages';

export interface LastDecision {
  rowId: number;
  /** 화면에 보일 판정 이름 */
  label: string;
  /** 서버가 확정을 기록하고 돌려준 행. 목록을 다시 읽기 전에도 이 번호로 되돌릴 수 있다. */
  row: InspectionRow;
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
  return live && live.decision !== null && live.decisionRevision >= last.row.decisionRevision
    ? live
    : last.row;
}

/** 서버가 거절한 이유를 사용자 문장으로 (모르는 오류는 서버 문장). */
export function decisionError(e: unknown): string {
  if (!(e instanceof ApiError)) return M.decisionFailed;
  switch (e.code) {
    case 'already_decided':
      return M.alreadyDecided;
    case 'policy_changed':
      return M.policyChanged;
    case 'revision_conflict':
      return M.revisionConflict;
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
 * 재검 확정과 되돌리기. 둘 다 서버에 감사 기록(누가, 언제, 어떤 값에서 어떤 값으로)으로 남고,
 * 행의 확정 기록 번호와 검사 기준 번호를 함께 보내므로 오래된 화면의 저장은 409로 거절된다.
 * 거절되면 조용히 다시 시도하지 않고 이유를 알린 뒤 최신 상태를 다시 읽는다(훅이 쿼리를 무효화한다).
 */
export function useDecisions(
  projectId: string,
  run: InspectionRun,
  notify: (message: string) => void,
) {
  const decide = useDecideInspection(projectId, run.id);
  const undoMutation = useUndoInspection(projectId, run.id);
  /** 방금 기록한 확정 (Z로 되돌릴 수 있다) */
  const [last, setLast] = useState<LastDecision | null>(null);
  /** 기록하는 중이거나 기록한 번호 (목록을 다시 읽기 전에 같은 사진을 또 확정하지 않게 한다) */
  const [claimed, setClaimed] = useState<ReadonlySet<number>>(new Set());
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
    (row: InspectionRow, choice: { decision: string; label: string }) => {
      if (claimed.has(row.id)) return;
      setClaimed((c) => new Set(c).add(row.id));
      decide.mutate(
        {
          rowId: row.id,
          decision: choice.decision,
          guard: { revision: row.decisionRevision, policyRevision: policy.current },
        },
        {
          onSuccess: (recorded) => {
            setLast({ rowId: row.id, label: choice.label, row: recorded });
            notify(M.recorded(choice.label));
          },
          onError: (e) => {
            release(row.id);
            notify(decisionError(e));
          },
        },
      );
    },
    [claimed, decide, notify, release],
  );

  /** 확정한 행을 되돌린다. 행의 최신 기록 번호가 필요하다. */
  const undo = useCallback(
    (row: InspectionRow) => {
      if (row.decision === null || undoMutation.isPending) return false;
      undoMutation.mutate(
        {
          rowId: row.id,
          guard: { revision: row.decisionRevision, policyRevision: policy.current },
        },
        {
          onSuccess: () => {
            release(row.id);
            setLast((l) => (l?.rowId === row.id ? null : l));
            notify(M.undone);
          },
          onError: (e) => notify(decisionError(e)),
        },
      );
      return true;
    },
    [undoMutation, release, notify],
  );

  return {
    last,
    clear: () => setLast(null),
    claimed,
    record,
    undo,
    busy: decide.isPending || undoMutation.isPending,
  };
}
