/**
 * 한 장씩 확인에서 재검으로 남은 사진을 센다. 지금 판정이 재검이면 누가 무엇을 눌렀든 센다.
 * 이 사람이 더 확정할 수 있는 사진과 다른 사람을 기다리는 사진은 그 안에서 나눈다.
 */
import type { InspectionRow, InspectionRun } from '../../api';
import { isActiveRun } from '../../api/inspection';
import {
  canDecide,
  isRecheck,
  isUnconfirmedReject,
  opinionsDiffer,
  runHeadline,
  unprocessedCount,
} from '../../domain/inspection';
import { remainingReview, type DecisionEvent } from './useDecisions';

export interface ReviewTally {
  /** 지금 재검인 사진 (머리의 `남은 사진`) */
  total: number;
  /** 두 번째 사람의 확인을 기다리는 합격 */
  second: number;
  /** 이 화면에서 의견을 냈고 의견이 갈려 재검으로 남은 사진 */
  disputed: number;
  /** 이 화면에서 판정을 기록했으나 다른 까닭으로 재검으로 남은 사진 */
  kept: number;
  /** 합격으로 확정한 뒤 재검이 되었고 이 화면에서 다시 확정할 수 없는 사진 */
  stopped: number;
  /** 다른 사람이 맡은 사진 */
  others: number;
  /** 이 사람이 아직 확정하지 않았고 확정할 수 있는 사진 */
  mine: number;
}

type Wait = Exclude<keyof ReviewTally, 'total'>;

/** 재검인 사진 한 장이 무엇을 기다리는가 */
export function waitOf(
  row: InspectionRow,
  answered: ReadonlyMap<number, InspectionRow>,
  otherClaims: ReadonlySet<number>,
): Wait {
  if (!canDecide(row)) return row.secondCheck === 'pending' ? 'second' : 'stopped';
  if (answered.has(row.id))
    return opinionsDiffer(row) || row.disputedOpinion != null || row.settlement?.toSettle
      ? 'disputed'
      : 'kept';
  return otherClaims.has(row.id) ? 'others' : 'mine';
}

export function reviewTally(input: {
  /** 목록의 행. 이 화면에서 저장한 응답이 더 새로우면 그 응답이다 (latestRow) */
  rows: readonly InspectionRow[];
  sorting: boolean;
  /** 이 화면에서 서버가 기록하고 돌려준 행 */
  answered: ReadonlyMap<number, InspectionRow>;
  /** 재검을 끝내는 판정을 보내고 응답을 기다리는 사진. 머리에 `저장 중`으로 따로 적는다 */
  leaving: ReadonlySet<number>;
  otherClaims: ReadonlySet<number>;
  /** 재검을 모두 읽지 않았으면 서버가 센 수를 쓴다 */
  hasMore: boolean;
  run: Pick<InspectionRun, 'reviewCount' | 'unconfirmedPassCount'>;
  summaryAt: number;
  sending: readonly number[];
  events: readonly DecisionEvent[];
}): ReviewTally {
  const n: Record<Wait, number> = {
    second: 0,
    disputed: 0,
    kept: 0,
    stopped: 0,
    others: 0,
    mine: 0,
  };
  let loaded = 0;
  for (const row of input.rows) {
    if (!isRecheck(row, input.sorting) || input.leaving.has(row.id)) continue;
    loaded++;
    n[waitOf(row, input.answered, input.otherClaims)]++;
  }
  if (!input.hasMore) return { ...n, total: loaded };
  const total = remainingReview({
    loaded,
    hasMore: true,
    serverCount: input.run.reviewCount,
    summaryAt: input.summaryAt,
    sending: input.sending,
    events: input.events,
  });
  // 읽지 않은 쪽의 두 번째 확인 대기는 서버가 알려 줄 때만 안다. 검사자에게는 알리지 않으므로 자기 합격만 센다.
  const second = Math.min(total, Math.max(n.second, input.run.unconfirmedPassCount ?? 0));
  const known = second + n.disputed + n.kept + n.stopped + n.others;
  return { ...n, total, second, mine: Math.max(n.mine, total - known) };
}

/**
 * 재검을 확인한 뒤 마침 안내를 보일 때인가. 처리 중이거나 이 사람이 확정할 사진이나 저장 중인 판정이 남은 경우에는 보이지 않는다. 검사 요약이 목록보다 많은 재검을 세면 다른 사람이 돌려보낸 사진을 아직
 * 읽지 못한 것이므로, 목록이나 요약을 다시 읽어 맞을 때까지 기다린다.
 */
export function reviewClosing(
  run: InspectionRun,
  tally: ReviewTally,
  inFlight: number,
  events: readonly DecisionEvent[],
): boolean {
  if (tally.mine > 0 || inFlight > 0) return false;
  if (!events.some((e) => e.delta <= 0)) return false;
  if (run.reviewCount > tally.total) return false;
  const headline = runHeadline(run);
  if (headline === 'done' || headline === 'secondCheck') return true;
  return (
    tally.total > 0 &&
    (headline === 'attention' || headline === 'needsReview') &&
    unprocessedCount(run) === 0
  );
}

/** 사람이 확정하지 않은 불합격 사진: 이 사람이 이어서 볼 사진과 다른 사람이 맡은 사진 */
export interface RejectsLeft {
  mine: number;
  others: number;
}

export function rejectsLeft(
  rows: readonly InspectionRow[],
  /** 이 화면에서 확정을 보냈거나 확정한 사진 */
  visited: ReadonlySet<number>,
  otherClaims: ReadonlySet<number>,
): RejectsLeft {
  const left = { mine: 0, others: 0 };
  for (const row of rows)
    if (isUnconfirmedReject(row) && !visited.has(row.id))
      left[otherClaims.has(row.id) ? 'others' : 'mine']++;
  return left;
}

/**
 * 불합격 사진을 확인한 뒤 마침 안내를 보일 때인가. 재검의 마침 안내와 같이 처리하지 못한 사진, 저장 중인 판정, 이 목록에서
 * 이 사람이 확정할 사진이 남았으면 보이지 않는다. 검사 요약이 목록보다 많이 세면 맞을 때까지 기다린다.
 */
export function rejectsClosing(input: {
  run: InspectionRun;
  /** 읽은 목록의 재검 (목록에 재검이 없으면 0) */
  tally: ReviewTally;
  left: RejectsLeft;
  decided: boolean;
  storing: boolean;
  hasMore: boolean;
  /** 목록이 재검 사진도 담는다 */
  includesPending: boolean;
}): boolean {
  const { run, tally, left } = input;
  if (!input.decided || input.storing || input.hasMore) return false;
  if (left.mine > 0 || tally.mine > 0) return false;
  if (isActiveRun(run.state) || unprocessedCount(run) > 0) return false;
  if ((run.uncheckedRejects?.count ?? 0) > left.others) return false;
  return !input.includesPending || run.reviewCount <= tally.total;
}
