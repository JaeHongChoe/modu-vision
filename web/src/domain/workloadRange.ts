import type { RoutingForecast } from '../api/generated';
import { calibration } from '../messages.calibration';
import { routing } from '../messages.routing';
import { reviewLoad } from './resultDecision';

export const noGoodPass = '양품을 가리지 못합니다';

export function perThousandRange(
  row?: { personShareLow?: number | null; personShareHigh?: number | null } | null,
) {
  if (row?.personShareLow == null || row.personShareHigh == null) return null;
  const low = Math.round(row.personShareLow * 1000);
  const high = Math.round(row.personShareHigh * 1000);
  return low === high
    ? calibration.dailyRange(low, high)
    : `95% 범위 ${low.toLocaleString('ko-KR')}~${high.toLocaleString('ko-KR')}장`;
}

export function workloadRange(f?: RoutingForecast | null) {
  const ev = f?.evaluation;
  const daily = f?.daily;
  const range = perThousandRange(ev);
  const dailyRange =
    daily?.toPersonLow != null && daily.toPersonHigh != null
      ? calibration.dailyRange(daily.toPersonLow, daily.toPersonHigh)
      : null;
  return { range, dailyRange, only: f?.modelUse?.rangeOnly, none: f?.modelUse?.noGoodPass };
}

export function dailyForecast(f: RoutingForecast, afterDesignation?: boolean) {
  const { all, gap } = reviewLoad(f);
  const { none, only, dailyRange } = workloadRange(f);
  const daily = f.daily;
  if (none) return noGoodPass;
  if (gap) return routing.missingSample(gap, f.evaluation?.split);
  if (!daily) return null;
  if (all)
    return f.auditPercent === 100
      ? routing.dailyAll(daily.photos)
      : routing.dailyHeldAll(daily.photos);
  if (only)
    return dailyRange
      ? `하루 ${daily.photos.toLocaleString('ko-KR')}장 중 ${dailyRange}`
      : routing.deferred;
  return daily.source === 'recent'
    ? routing.daily(daily.toPerson, daily.photos, afterDesignation)
    : routing.dailyExample(daily.toPerson, daily.photos, afterDesignation);
}
