import type { RoutingForecast } from '../api/routingForecast';
import { evidence as E } from '../messages.evidence';
import { progress as M } from '../messages.counts';
import { perThousand } from './resultDecision';

export type PassProgress = NonNullable<RoutingForecast['progress']>;
export type PassCondition = PassProgress['conditions'][number];

/** 놓친 수처럼 필요한 값이 0인 조건. 많을수록 좋은 수와 달리 `이상`을 붙이지 않는다. */
const isLimit = (row: PassCondition) => row.required === 0;

/** 조건 한 줄의 세 칸. 재지 않은 값은 0으로 쓰지 않는다. */
export function conditionCells(row: PassCondition) {
  const fact = M.fact[row.key];
  const required = fact
    ? fact.required
    : isLimit(row)
      ? M.amount(0, row.unit)
      : M.atLeast(M.amount(row.required ?? 0, row.unit));
  const has = fact
    ? row.state === 'met'
      ? fact.met
      : fact.unmet
    : row.has == null
      ? M.unmeasured
      : row.reason === 'deleted_review'
        ? M.countHeld
        : row.state === 'waiting' && row.has === 0
          ? M.countWaiting
          : M.amount(row.has, row.unit);
  const left = row.remaining == null ? null : M.amount(row.remaining, row.unit);
  const remaining =
    row.state === 'met'
      ? M.met
      : row.state === 'unmeasured'
        ? M.unmeasured
        : row.state === 'blocked'
          ? row.key === 'field_stop' || row.key === 'field_defects' || row.key === 'reentry_missed'
            ? M.stopped
            : M.blocked
          : row.state === 'waiting'
            ? M.waiting(left ?? '')
            : (left ?? M.unmet);
  return { required, has, remaining };
}

/** 충족하지 못한 조건의 이유나 다음 행동 한 문장. 서버의 사유 문장이 있으면 그것을 쓴다. */
export function conditionNote(row: PassCondition): string | null {
  if (row.state === 'met') return null;
  if (row.key === 'stored_defects') return M.reason.stored_defects!;
  if (row.key === 'stored_missed' || row.key === 'stored_misclassified')
    return row.state === 'blocked' ? M.reason[row.key]! : null;
  if (row.key === 'stored_locations')
    return row.state === 'blocked' ? E.reason.insufficient_localization! : null;
  if (row.key === 'reentry_missed') return M.reason.reentry_missed!;
  if (!row.reason) return null;
  return (
    M.reason[row.reason] ??
    (row.key === 'drift' ? E.summary.held.drift_hold : E.reason[row.reason]) ??
    M.reason.unknown!
  );
}

export function progressSummary(p: PassProgress) {
  const met = p.conditions.filter((row) => row.state === 'met').length;
  return { met, total: p.conditions.length };
}

/** 허용 뒤 1,000장당 사람이 확인할 장수와 그 범위. 서버가 근거가 없다고 하면 null이다. */
export function openedLoad(p: PassProgress) {
  const o = p.opened;
  if (!o) return null;
  return {
    per: perThousand(o.personShare, 1)!,
    low: o.personShareLow == null ? null : perThousand(o.personShareLow, 1),
    high: o.personShareHigh == null ? null : perThousand(o.personShareHigh, 1),
  };
}

const YEAR = 365;
/** 1년이 넘는 예상은 날짜처럼 보이는 숫자로 쓰지 않는다. */
export const withinYear = (days: number | null | undefined) =>
  days == null || days > YEAR ? null : days;
