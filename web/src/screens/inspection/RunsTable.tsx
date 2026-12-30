import { Link } from 'react-router-dom';
import type { InspectionRun } from '../../api';
import { Pill } from '../../components/Tag';
import { formatDateTime, formatRunName, formatShortId } from '../../domain/format';
import { runSource, unprocessedCount } from '../../domain/inspection';
import { watchHistory } from '../../messages.inspect';
import { inspection as M } from '../../messages';
import { limited as L } from '../../messages.access';
import { lifecycle } from '../../messages.lifecycle';
import { runStart as RS } from '../../messages.review';
import { RunStatus } from './RunStatus';
import { ReadFailure } from '../StorageReadNotice';
import { receptionFailed } from '../../messages.inputState';
import { useReception } from './useReception';

const count = (n: number | undefined) => (n ?? 0).toLocaleString('ko-KR');

/** 검사 목록. 담당자와 검사자가 같은 표를 본다. 합격·불합격·재검 장수는 서버의 검사 요약 그대로다. */
export function RunsTable({
  projectId,
  runs,
  unreadable,
  manage = false,
}: {
  projectId: string;
  runs: readonly InspectionRun[];
  unreadable: readonly string[];
  /** 삭제가 끝나지 않은 검사의 파일 정리를 이어서 할 수 있는 사람 */
  manage?: boolean;
}) {
  const reception = useReception(projectId, runs);
  return (
    <div className="table-scroll">
      {reception.error && (
        <ReadFailure
          error={reception.error}
          message={receptionFailed}
          onRetry={reception.retry}
          projectId={projectId}
        />
      )}
      <table className="data-table inspector-runs" aria-label={M.runsTitle}>
        <thead>
          <tr>
            <th scope="col">{L.result.run}</th>
            <th scope="col">{L.result.source}</th>
            <th scope="col">{L.rows.status}</th>
            {(['OK', 'NG', 'REVIEW'] as const).map((v) => (
              <th scope="col" className="num" key={v}>
                {M.verdict[v]}
              </th>
            ))}
            <th scope="col">
              <span className="sr">{L.result.open}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {unreadable.map((id) => (
            <tr key={id}>
              <td className="warn" colSpan={7}>
                {M.unreadableRun(formatShortId(id))}
              </td>
            </tr>
          ))}
          {runs.map((r) => {
            const to = `/p/${projectId}/operate/inspect/${r.id}`;
            const number = RS.runIdTitle(formatShortId(r.id));
            const name = formatRunName(r.createdAt, r.id);
            const cleanup = Boolean(r.deletedAt && r.cleanupPending);
            const unprocessed = unprocessedCount(r);
            const inspected = r.mode === 'inspection';
            return (
              <tr key={r.id}>
                <th scope="row">
                  {r.deletedAt ? (
                    <>
                      {name} <span className="small">· {number}</span>
                    </>
                  ) : (
                    <Link className="link" to={to}>
                      {name} <span className="small">· {number}</span>
                    </Link>
                  )}
                </th>
                <td>{runSource(r) || '—'}</td>
                <td>
                  <RunStatus run={r} reception={reception.of(r.id)} />{' '}
                  {r.deletedAt ? (
                    <Pill tone="bad">{M.deletedTag}</Pill>
                  ) : r.archivedAt ? (
                    <Pill>{M.archivedTag}</Pill>
                  ) : null}
                  <div className="small muted">
                    {r.watch
                      ? watchHistory.processed(r.processed)
                      : M.runProgress(r.processed, r.total)}
                    {unprocessed > 0 && ` · ${M.unprocessed(unprocessed)}`}
                    {r.deletedAt &&
                      r.reviewCount > 0 &&
                      ` · ${M.unconfirmedReviews(r.reviewCount)}`}
                    {r.deletedAt
                      ? ` · ${M.deletedAt(formatDateTime(r.deletedAt) ?? '')}`
                      : r.archivedAt
                        ? ` · ${M.archivedAt(formatDateTime(r.archivedAt) ?? '')}`
                        : ''}
                  </div>
                  {cleanup && (
                    <div className="small warn-text">
                      {lifecycle.pending} {!manage && lifecycle.pendingRole}
                    </div>
                  )}
                </td>
                <td className="num">{inspected ? count(r.counts.OK) : '—'}</td>
                <td className="num">{inspected ? count(r.counts.NG) : '—'}</td>
                <td className="num">{count(r.reviewCount)}</td>
                <td>
                  {(!r.deletedAt || (cleanup && manage)) && (
                    <Link
                      className="btn sm"
                      to={to}
                      aria-label={`${cleanup ? lifecycle.pendingAction : M.runOpen} · ${number}`}
                    >
                      {cleanup ? lifecycle.pendingAction : M.runOpen}
                    </Link>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
