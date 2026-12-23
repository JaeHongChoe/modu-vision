import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useApi, type InspectionRow, type InspectionRun } from '../../api';
import { Button } from '../../components/Button';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { VerdictBadge } from '../../components/VerdictBadge';
import { decisionStatus, rowVerdict, secondCheckText } from '../../domain/inspection';
import { common, inspection as M } from '../../messages';
import { reviewFlow as RF } from '../../messages.review';
import { reviewLeft as RL } from '../../messages.reviewleft';
import { limited } from '../../messages.access';
import { runPages } from '../../messages.inspect';
import { usePersonName } from '../TeamSession';

interface Props {
  projectId: string;
  run: InspectionRun;
}

/** 두 번째 확인을 기다리는 사진의 확정 단추를 누를 수 없는 이유 */
export const pendingReason = (row: InspectionRow): string =>
  row.decision !== 'REVIEW'
    ? RF.savedTeam
    : row.undoRecords === 'disagreement'
      ? RL.othersPass
      : RL.ownPass;

/** 동의만 바뀌면 판정 번호는 그대로다. 한 장씩 확인의 순서를 바꾸지 않고 이 사진만 대조한다. */
export function CurrentSecondCheck({ projectId, run, row }: Props & { row: InspectionRow }) {
  const api = useApi();
  const q = useQuery({
    queryKey: [
      'inspectionOpinion',
      projectId,
      run.id,
      row.id,
      row.decisionRevision,
      row.decision,
      run.secondCheckVersion,
      run.secondChecks,
    ],
    gcTime: 0,
    queryFn: async () => {
      const [current] = (
        await api.listInspectionRows(projectId, run.id, {
          after: row.id - 1,
          limit: 1,
          order: 'id',
        })
      ).items;
      if (
        !current ||
        current.id !== row.id ||
        current.decisionRevision !== row.decisionRevision ||
        current.decision !== row.decision ||
        current.needsReview ||
        current.decisionSourceRun
      )
        return null;
      return { outcome: current.secondCheck };
    },
  });
  if (q.isPending) return RF.checkingSecond;
  if (q.isError)
    return (
      <>
        {RF.secondFailed}{' '}
        <Button size="sm" disabled={q.isFetching} onClick={() => void q.refetch()}>
          {common.retry}
        </Button>
      </>
    );
  if (!q.data) return RF.secondChanged;
  const check = q.data.outcome;
  if (!check) return RF.savedNote;
  return (
    <>
      <strong>{secondCheckText(check)}</strong>
      {check === 'pending' && <> · {pendingReason(row)}</>}
      {check === 'agreed' && <> · {RF.agreedTeam}</>}
      {(check === 'disagreed' || check === 'unmatched') && <> · {M.secondCheckAsk}</>}
    </>
  );
}

export function SecondCheckNotice({ projectId, run }: Props) {
  const [open, setOpen] = useState(false);
  if (!run.secondChecks) return null;
  const { pending, agreed, disagreed, unmatched } = run.secondChecks;
  return (
    <>
      <p className="small" role="status">
        <strong>{M.secondCheckSummary(pending, agreed, disagreed, unmatched)}</strong>
        {pending > 0 && <> · {M.secondCheckNext}</>}
        {(disagreed > 0 || unmatched > 0) && <> · {M.secondCheckAsk}</>}
      </p>
      {pending > 0 && (
        <details className="adv" onToggle={(event) => setOpen(event.currentTarget.open)}>
          <summary>{M.secondCheckList}</summary>
          {open && <PendingPhotos projectId={projectId} run={run} />}
        </details>
      )}
    </>
  );
}

/** 첫 판정 목록의 거르기와 독립적으로 조회한다. 두 번째 확인을 맡을 권한은 '오늘'에서만 판단한다. */
function PendingPhotos({ projectId, run }: Props) {
  const api = useApi();
  const person = usePersonName();
  const [cursor, setCursor] = useState<{ before: number } | { after: number }>({ after: 0 });
  const q = useQuery({
    queryKey: [
      'pendingSecondChecks',
      projectId,
      run.id,
      cursor,
      run.decisionVersion,
      run.secondCheckVersion,
      run.secondChecks,
    ],
    queryFn: () =>
      api.listInspectionRows(projectId, run.id, { awaitingSecond: true, ...cursor, limit: 10 }),
    gcTime: 0,
  });
  const rows = q.data?.items;
  const next = q.data?.nextCursor;
  const preceding = q.data?.pendingBefore ?? 0;
  const first = rows?.[0]?.id;
  const invalid = q.isError || rows?.some((r) => r.secondCheck !== 'pending');
  return (
    <div className="body stack">
      <p className="small muted">{M.secondCheckListHint}</p>
      {rows && !invalid && first != null && (preceding > 0 || next != null) && (
        <div className="bin-more" role="group" aria-label={M.secondCheckPages}>
          <Button size="sm" disabled={!preceding} onClick={() => setCursor({ before: first })}>
            {runPages.prev}
          </Button>
          <span className="small muted" aria-live="polite">
            {runPages.range(preceding + 1, preceding + rows.length, q.data?.total ?? null)}
          </span>
          <Button
            size="sm"
            disabled={next == null}
            onClick={() => next != null && setCursor({ after: next })}
          >
            {runPages.next}
          </Button>
        </div>
      )}
      {invalid ? (
        <ErrorBlock message={M.listFailed} onRetry={() => void q.refetch()} />
      ) : !rows ? (
        <LoadingBlock />
      ) : !rows.length ? (
        <div className="row">
          <p role="status">{M.secondCheckPageEmpty}</p>
          <Button
            size="sm"
            onClick={() => {
              setCursor({ after: 0 });
              if ('after' in cursor && !cursor.after) void q.refetch();
            }}
          >
            {M.secondCheckRefresh}
          </Button>
        </div>
      ) : (
        <div className="table-scroll">
          <table className="data-table second-check-table">
            <caption className="sr">{M.secondCheckList}</caption>
            <thead>
              <tr>
                <th scope="col">{limited.rows.number}</th>
                <th scope="col">{limited.rows.photo}</th>
                <th scope="col">{M.firstDecision}</th>
                <th scope="col">{M.firstReviewer}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                // 이 열은 첫 확인자의 판정이다. 사진의 판정은 재검이므로 배지로는 재검을 보여 준다.
                const sorting = run.mode === 'sorting';
                const verdict = rowVerdict(row, sorting);
                return (
                  <tr key={row.id}>
                    <td className="mono">{M.rowNo(row.id)}</td>
                    <th scope="row">{row.name}</th>
                    <td>
                      {row.decision == null ? (
                        '앞선 판정 가림'
                      ) : (
                        <>
                          <VerdictBadge tone={verdict.tone}>{verdict.text}</VerdictBadge>
                          {verdict.waiting && (
                            <span className="small"> {decisionStatus(row, null, sorting)}</span>
                          )}
                        </>
                      )}
                    </td>
                    <td>{person(row.reviewer)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
