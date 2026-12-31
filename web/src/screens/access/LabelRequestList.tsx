import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useApi, useProject } from '../../api';
import { REQUEST_PAGE } from '../../api/labelRequests';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { formatDateTime } from '../../domain/format';
import { common } from '../../messages';
import { list as M, status as S } from '../../messages.labelRequests';
import { usePersonName } from '../TeamSession';
import { changeText, readRequests, RequestState } from './LabelRequest';

const PAGE = 50;

/** 이름표 품질의 확인 요청 목록: 기다리는 요청이 먼저, 그다음 끝난 요청. 끝난 요청도 지우지 않는다. */
export function LabelRequestList({ projectId }: { projectId: string }) {
  const api = useApi().labelRequests!;
  const task = useProject(projectId).data?.task;
  const person = usePersonName();
  const [limit, setLimit] = useState(PAGE);
  const q = useQuery({
    queryKey: ['label-requests', projectId, 'page', limit],
    queryFn: () => readRequests(api, projectId, limit),
    placeholderData: (previous) => previous,
  });
  if (q.error) return <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <LoadingBlock />;
  const { items, unreadable, total, totals } = q.data;
  const read = items.length + unreadable.length;
  const names = unreadable.flatMap((row) => row.photoName ?? []);
  return (
    <Card pad className="stack">
      <h2>{M.title}</h2>
      <p className="muted">{M.lead}</p>
      {total === 0 ? (
        // 앞서 받은 목록으로는 요청이 없다고 말하지 않는다
        <p role="status">{q.isFetchedAfterMount ? M.empty : common.loading}</p>
      ) : (
        <>
          <p>
            {M.totals(
              totals.open,
              totals.confirmed,
              totals.kept,
              totals.withdrawn + totals.outdated,
            )}
          </p>
          {unreadable.length > 0 && (
            <p role="status">
              {M.unreadable(unreadable.length)}
              {names.length > 0 && (
                <bdi className="small muted note-line mono">{names.join(', ')}</bdi>
              )}
            </p>
          )}
          <div className="table-scroll">
            <table className="data-table label-requests">
              <thead>
                <tr>
                  <th scope="col">{M.state}</th>
                  <th scope="col">{M.photo}</th>
                  <th scope="col">{M.change}</th>
                  <th scope="col">{M.reason}</th>
                  <th scope="col">{M.people}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <RequestState state={row.state} />
                    </td>
                    <td>
                      <bdi className="mono">{row.photoName}</bdi>
                      {!row.photoAvailable && (
                        <span className="small muted note-line">{M.gone}</span>
                      )}
                    </td>
                    <td>{changeText(task, row)}</td>
                    <td>
                      {row.reason}
                      {row.note && (
                        <span className="small muted note-line">{S.note(row.note)}</span>
                      )}
                    </td>
                    <td>
                      {S.asked(person(row.requestedBy))}
                      <span className="small muted note-line">
                        {formatDateTime(row.requestedAt)}
                      </span>
                      {row.decidedBy && row.decidedAt && (
                        <>
                          {(row.state === 'withdrawn' ? S.withdrawnBy : S.decided)(
                            person(row.decidedBy),
                          )}
                          <span className="small muted note-line">
                            {formatDateTime(row.decidedAt)}
                          </span>
                          {typeof row.reducedScale === 'number' && (
                            <span className="small lq-miss note-line">
                              {S.reduced(row.reducedScale)}
                            </span>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {read < total && (
            <div className="bin-more">
              <span className="small muted">{M.shown(read, total)}</span>
              <Button
                size="sm"
                onClick={() => setLimit(limit + (limit < REQUEST_PAGE ? 100 : REQUEST_PAGE))}
              >
                {M.more}
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
