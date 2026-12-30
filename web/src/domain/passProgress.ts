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
  // 서버는 부호 대신 문장을 줄 때가 있다 (저장 평가의 선별 기준 안내)
  if (/[가-힣]/.test(row.reason)) return row.reason;
  return (
    M.reason[row.reason] ??
    (row.key === 'drift' ? E.summary.held[row.reason] : E.reason[row.reason]) ??
    E.summary.held[row.reason] ??
    M.reason.unknown!
  );
}

export function progressSummary(p: PassProgress) {
  const met = p.conditions.filter((row) => row.state === 'met').length;
  return { met, total: p.conditions.length };
}

/**
 * 허용 뒤 1,000장당 사람이 확인할 장수와, 지금(now)보다 줄지 않는지(noGain). 서버가 근거가 없다고 하면 null이다.
 * 범위는 싣지 않는다. 같은 사진으로 다른 범위를 하나 더 보이면 어느 쪽이 맞는지 알 수 없다.
 */
export function openedLoad(p: PassProgress, now: number | null) {
  const o = p.opened;
  if (!o) return null;
  const per = perThousand(o.personShare, 1)!;
  return { per, noGain: now !== null && per >= now };
}

const YEAR = 365;
/** 1년이 넘는 예상은 날짜처럼 보이는 숫자로 쓰지 않는다. */
export const withinYear = (days: number | null | undefined) =>
  days == null || days > YEAR ? null : days;
