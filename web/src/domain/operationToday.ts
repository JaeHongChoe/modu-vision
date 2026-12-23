import type { Decision } from '../api/line';
import { parseDay } from './format';

/**
 * 운영 현황의 "오늘 검사": 오늘(서버 시간대 0시부터) 결정 기록을 센다. 서버가 이미 가진 기록만 쓴다.
 * 결정 기록 한 건은 사진 한 장이며, 판정은 사람이 확정했으면 그 판정이다(서버가 같은 기록을 고쳐 쓴다).
 * 비운영 검사(운영 모델이 아닌 모델의 일회 검사)는 운영의 수가 아니므로 따로 센다.
 */
export interface TodayCounts {
  inspected: number;
  pass: number;
  fail: number;
  sorted: number;
  /** 아직 사람이 확정하지 않은 재검 */
  waiting: number;
  /** 이 검사에서 사람이 확정하거나 고친 판정이 남아 있는 사진 */
  confirmed: number;
  /** 세지 않은 비운영 검사 사진 */
  trial: number;
  /** 라인 판정(source api)의 오늘 마지막 요청 시각 (UTC ISO) */
  lineLast: string | null;
  /** 검사 번호별 오늘 마지막 판정 시각 (실시간 검사·폴더 검사. 결정 번호가 `검사번호-사진번호`) */
  lastByRun: Map<string, string>;
  /** 판정 이력을 해석할 수 없어 재검으로 센 기록의 결정 번호. 서버의 하루 집계만 알려 준다 */
  unreadable?: string[];
}

const PASS = new Set(['합격', 'OK']);
const FAIL = new Set(['불합격', 'NG']);
const REVIEW = new Set(['재검', 'REVIEW']);

/** 결정 번호 `검사번호-사진번호`에서 검사 번호. 라인 판정은 검사가 없다 */
export function runOfDecision(d: Pick<Decision, 'decisionId' | 'source'>): string | null {
  if (d.source === 'api') return null;
  const cut = d.decisionId.lastIndexOf('-');
  return cut > 0 ? d.decisionId.slice(0, cut) : null;
}

export function directConfirmation(row: Decision) {
  const last = row.overrideHistory.at(-1);
  if (
    !last ||
    REVIEW.has(row.verdict) ||
    row.decisionSourceRun ||
    row.carriedDecision ||
    last.event === 'undo'
  )
    return false;
  return last.decision === undefined
    ? Boolean(last.actor || last.reviewer)
    : typeof last.decision === 'string' && last.decision !== '';
}

export function todayCounts(decisions: readonly Decision[]): TodayCounts {
  const out: TodayCounts = {
    inspected: 0,
    pass: 0,
    fail: 0,
    sorted: 0,
    waiting: 0,
    confirmed: 0,
    trial: 0,
    lineLast: null,
    lastByRun: new Map(),
  };
  const later = (a: string | null | undefined, b: string) =>
    !a || Date.parse(b) > Date.parse(a) ? b : a;
  for (const d of decisions) {
    const run = runOfDecision(d);
    if (run) out.lastByRun.set(run, later(out.lastByRun.get(run), d.time));
    else if (d.source === 'api') out.lineLast = later(out.lineLast, d.time);
    if (d.trial) {
      out.trial += 1;
      continue;
    }
    out.inspected += 1;
    if (PASS.has(d.verdict)) out.pass += 1;
    else if (FAIL.has(d.verdict)) out.fail += 1;
    else if (REVIEW.has(d.verdict)) {
      out.waiting += 1;
      continue;
    } else if (d.verdict.startsWith('분류 · ')) out.sorted += 1;
    if (directConfirmation(d)) out.confirmed += 1;
  }
  return out;
}

/** 이 컴퓨터 시간대의 오늘 0시 (UTC ISO) */
export function startOfToday(now = new Date()): string {
  const d = new Date(now);
  d.setHours(0, 0, 0, 0);
  return d.toISOString();
}

export function nextMidnight(start: string): string {
  return startOfTomorrow(new Date(start));
}

/** 다음 날 0시. 일광 절약 시간 전환일에는 하루가 24시간이 아닐 수 있다. */
export function startOfTomorrow(now = new Date()): string {
  const day = new Date(now);
  day.setHours(24, 0, 0, 0);
  return day.toISOString();
}

export function countableToday(d: Decision, lower: number, upper: number) {
  const timestamp =
    /^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/;
  if (
    !['api', 'run', 'watch'].includes(d.source) ||
    (d.trial != null && typeof d.trial !== 'boolean') ||
    typeof d.modelId !== 'string' ||
    typeof d.verdict !== 'string' ||
    (d.sorting != null && typeof d.sorting !== 'boolean') ||
    typeof d.time !== 'string' ||
    !timestamp.test(d.time) ||
    !parseDay(d.time.slice(0, 10))
  )
    return false;
  const at = Date.parse(d.time);
  return (
    at >= lower &&
    at < upper &&
    (PASS.has(d.verdict) ||
      FAIL.has(d.verdict) ||
      REVIEW.has(d.verdict) ||
      (d.sorting === true &&
        d.verdict.startsWith('분류 · ') &&
        d.verdict.slice(5).trim().length > 0))
  );
}
