import { PartialTrends, PendingNotice } from './PartialTrends';
import { Link } from 'react-router-dom';
import type { Project } from '../../api';
import { useApi } from '../../api/context';
import type { useOverviewTrends } from '../../api/trendsHooks';
import { Card } from '../../components/Card';
import { ReadFailure } from '../StorageReadNotice';
import { countText, holdState, pendingShare, rateText, yieldText } from '../../domain/trends';
import type { TrendCounts } from '../../api/generated';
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

/** 수율의 근거 장수. 기다리는 합격 후보가 많아 수율이 없으면 기다리는 장수를 적는다. */
export const yieldBasis = (t: TrendCounts) =>
  t.yieldRate === null && t.pending > 0 ? T.waiting(t.pending) : T.confirmed(t.passed, t.failed);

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
        <h2 id="op-trends" className="h3">
          {O.title}
        </h2>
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
                  <b>{yieldText(data.totals)}</b>
                  <span>{O.yield}</span>
                  <small className="muted">{yieldBasis(data.totals)}</small>
                  {data.totals.yieldRate !== null && data.totals.pending > 0 && (
                    <small className="muted">
                      {T.pendingShare(rateText(pendingShare(data.totals)))}
                    </small>
                  )}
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
                </div>
              </div>
              <PendingNotice data={data} />
              {hold && hold.basisUnknown > 0 && (
                <p className="small muted">{T.hold.unknown(hold.basisUnknown)}</p>
              )}
              {hold && (state === 'missed' || state === 'agreed') && (
                <p className={state === 'missed' ? 'small hold-line miss' : 'small hold-line'}>
                  {state === 'missed'
                    ? O.hold.missed(hold.confirmedFail)
                    : data.uncertainRecords
                      ? T.partial.agreed(hold.confirmedPass)
                      : O.hold.agreed(hold.confirmedPass)}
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
