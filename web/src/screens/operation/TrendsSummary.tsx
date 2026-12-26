import { PartialTrends, PendingNotice } from './PartialTrends';
import { Link } from 'react-router-dom';
import type { Project } from '../../api';
import { useApi } from '../../api/context';
import type { useOverviewTrends } from '../../api/trendsHooks';
import { Card } from '../../components/Card';
import { ReadFailure } from '../StorageReadNotice';
import { countText, holdState, pendingShare, rateText } from '../../domain/trends';
import { deletedInspection } from '../../messages.deleted';
import { designatedModel } from '../../messages.designated';
import { trends as T } from '../../messages.trends';
import { operatePath } from './paths';

export function TrendsLink({ project }: { project: Project }) {
  const available = Boolean(useApi().trends);
  return available ? (
    <div>
      <Link className="link" to={operatePath(project.id, 'trends')}>
        {T.overview.open}
      </Link>
    </div>
  ) : null;
}

/** 운영 현황의 운영 추이 칸: 최근 14일의 수율·재검률·불합격과 보류 기간 대조 한 줄 */
export function TrendsSummary({
  project,
  query: q,
}: {
  project: Project;
  query: ReturnType<typeof useOverviewTrends>;
}) {
  const available = Boolean(useApi().trends);
  if (!available) return null;
  const O = T.overview;
  const data = q.data;
  const hold = data?.hold ?? null;
  const state = holdState(hold);
  return (
    <Card pad className="stack" role="region" aria-labelledby="op-trends">
      <div className="row between">
        <div>
          <h2 id="op-trends" className="h3">
            {O.title}
          </h2>
          <p className="small muted">{O.lead}</p>
        </div>
        <Link className="btn" to={operatePath(project.id, 'trends')}>
          {O.open}
        </Link>
      </div>
      {q.isError ? (
        <ReadFailure error={q.error} message={O.failed} onRetry={() => void q.refetch()} />
      ) : !data ? (
        <p className="small muted" role="status">
          {T.loading}
        </p>
      ) : data.preparing ? (
        <p className="small muted" role="status">
          {O.preparing}
        </p>
      ) : (
        <PartialTrends data={data}>
          {data.totals.total === 0 ? (
            <p className="muted">{O.empty}</p>
          ) : (
            <>
              <p className="small muted">
                {data.start} ~ {data.end} · {T.zone(data.timeZone)}
                {!!data.deletedPhotos && ` · ${deletedInspection.included(data.deletedPhotos)}`}
              </p>
              <div className="stat-row op-stats op-trend-stats">
                <div>
                  <b>{rateText(data.totals.yieldRate)}</b>
                  <span>{O.yield}</span>
                  <small className="muted">
                    {T.confirmed(data.totals.passed, data.totals.failed)}
                  </small>
                  <small className="muted">
                    {T.pendingShare(rateText(pendingShare(data.totals)))}
                  </small>
                </div>
                <div>
                  <b>{rateText(data.totals.reviewRate)}</b>
                  <span>{O.review}</span>
                  <small className="muted">{T.routed(data.totals.routed, data.totals.total)}</small>
                  <small className="muted">{O.pending(data.totals.pending)}</small>
                </div>
                <div>
                  <b>{countText(data.totals.failed)}</b>
                  <span>{O.failedCount}</span>
                  <small className="muted">{O.final}</small>
                </div>
              </div>
              <PendingNotice data={data} />
              {hold && hold.basisUnknown > 0 && (
                <p className="small muted">{T.hold.unknown(hold.basisUnknown)}</p>
              )}
              {hold && state !== 'none' && (
                <p className={state === 'missed' ? 'small hold-line miss' : 'small hold-line'}>
                  {state === 'missed'
                    ? O.hold.missed(hold.confirmedFail)
                    : state === 'agreed'
                      ? data.uncertainRecords
                        ? T.partial.agreed(hold.confirmedPass)
                        : O.hold.agreed(hold.confirmedPass)
                      : O.hold.open(hold.open)}
                </p>
              )}
              {hold?.earlier && (
                <p
                  className={
                    hold.earlier.confirmedFail > 0 ? 'small hold-line miss' : 'small hold-line'
                  }
                >
                  {designatedModel.earlier(hold.earlier)}
                </p>
              )}
            </>
          )}
        </PartialTrends>
      )}
    </Card>
  );
}
