import { reviewLoad } from '../../domain/resultDecision';
import { Link } from 'react-router-dom';
import type { RoutingForecast } from '../../api/routingForecast';
import { calibration as M } from '../../messages.calibration';
import { operatePath } from './paths';
import '../../styles/calibration.css';

/**
 * 결과 화면의 "사람이 확인할 양"에 붙이는 정직한 단서: 평가 사진이 이후 생산을 얼마나 대표하는지, 하루 양의 95% 범위,
 * 확인 없이 불합격될 양품의 95% 상한, 그리고 사람이 확인한 현장 사진이 있으면 그 현장 기준 숫자.
 * 서버: backend/api/v2/routing_forecast.py (basis, personShareLow/High, goodRejectUpper95, fieldBatch).
 */
export function ForecastBasis({
  forecast: f,
  projectId,
}: {
  forecast: RoutingForecast;
  projectId?: string;
}) {
  const ev = f.evaluation;
  const daily = f.daily;
  const batch = f.fieldBatch;
  const { all, gap } = reviewLoad(f);
  return (
    <div className="stack small forecast-basis" data-testid="forecast-basis">
      {!f.modelUse?.noGoodPass &&
        !f.modelUse?.rangeOnly &&
        !all &&
        !gap &&
        daily?.toPersonLow != null &&
        daily.toPersonHigh != null && (
          <p className="muted">{M.dailyRange(daily.toPersonLow, daily.toPersonHigh)}</p>
        )}
      {ev && ev.good != null && ev.good > 0 && ev.goodRejected != null && (
        <p>
          {M.goodRejectBound(
            ev.split,
            ev.good,
            ev.goodRejected,
            ev.goodRejectUpper95,
            f.auditPercent > 0,
          )}
        </p>
      )}
      {ev && <p className="muted">{M.basis(ev.split, f.basis === 'random_within_training')}</p>}
      {batch && (
        <p>
          <strong>
            {M.fieldBatch(
              batch.photos,
              batch.personShare,
              batch.goodRejected,
              batch.goodRejectShare,
              f.auditPercent > 0,
            )}
          </strong>
          {projectId && (
            <>
              {' '}
              <Link to={operatePath(projectId, 'model/calibration')}>{M.fieldBatchLink}</Link>
            </>
          )}
        </p>
      )}
    </div>
  );
}
