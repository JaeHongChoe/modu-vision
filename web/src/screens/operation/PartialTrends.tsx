import type { ReactNode } from 'react';
import type { OperationTrends } from '../../api/generated';
import { designatedModel } from '../../messages.designated';
import { trends as T } from '../../messages.trends';
import { PENDING_CAUTION, pendingShare, rateText } from '../../domain/trends';

/** 삭제해도 미확정 기록은 검사 수에 남는다. 수율 주의 기준 미만이라도 삭제 사실을 알린다. */
export function PendingNotice({ data }: { data: OperationTrends }) {
  const { totals: t } = data;
  const share = pendingShare(t);
  // 수율을 표시하지 않는 동안에는 그 자리가 확인 대기 장수를 말한다.
  const caution = t.yieldRate !== null && (share ?? 0) >= PENDING_CAUTION;
  const deleted = data.deletedPending ?? 0;
  if (!caution && !deleted) return null;
  return (
    <div className="small trends-caution" data-testid={caution ? 'yield-caution' : undefined}>
      {caution && (
        <div>{T.yieldCaution(rateText(share), t.passed + t.failed, t.candidates ?? 0)}</div>
      )}
      {deleted > 0 && <div>{T.deletedPending(deleted)}</div>}
    </div>
  );
}

/** 시각을 모르는 기록은 기간에 넣을 수 없다. 확인된 위험은 펼치기 전에도 표시한다. */
export function PartialTrends({ data, children }: { data: OperationTrends; children: ReactNode }) {
  const count = data.uncertainRecords;
  if (!count) return <>{children}</>;
  const missed = data.hold?.confirmedFail ?? 0;
  const earlier = data.hold?.earlier;
  return (
    <>
      <div role="alert" className="prelabel-note warn">
        <p>{T.partial.warning(count)}</p>
        {!!data.deletedPending && <p>{T.partial.deleted(data.deletedPending)}</p>}
        {data.totals.failed > 0 && (
          <p>
            <strong>{T.partial.failed(data.totals.failed)}</strong>
          </p>
        )}
        {missed > 0 && (
          <p>
            <strong>{T.hold.headline.missed(missed)}</strong>
          </p>
        )}
        {!!earlier?.confirmedFail && <p>{designatedModel.earlier(earlier)}</p>}
      </div>
      {data.totals.total > 0 ? (
        <details className="adv">
          <summary>{T.partial.show}</summary>
          <div className="body stack">
            <p className="warn">{T.partial.detail}</p>
            {children}
          </div>
        </details>
      ) : (
        <p>{T.partial.empty}</p>
      )}
    </>
  );
}
