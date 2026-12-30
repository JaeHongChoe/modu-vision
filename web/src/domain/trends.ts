import type { HoldComparison, ParetoItem, TrendDay } from '../api/generated';
import { parseDay } from './format';
import { dayText } from './siteTime';

/**
 * 운영 추이: 서버가 날마다 준 합계(TrendDay)를 화면의 점으로 묶는다.
 * 수율 = 합격 ÷ (합격 + 불합격). 합격 후보가 기다리면 모두 불합격일 때(yieldRate)와 모두 합격일 때(yieldHigh)의 범위다.
 * 재검률 = 사람에게 보낸 장수 ÷ 검사 장수.
 */

export const PERIODS = [7, 30, 90, 365] as const;
export type Period = (typeof PERIODS)[number];
export type Grain = 'day' | 'week';

/** 92일까지는 날마다, 93일 이상은 주마다 묶는다. */
export const grainFor = (days: number): Grain => (days > 92 ? 'week' : 'day');

export interface TrendPoint {
  /** 첫날 (YYYY-MM-DD) */
  from: string;
  /** 마지막 날 (YYYY-MM-DD, 하루면 from과 같다) */
  to: string;
  total: number;
  passed: number;
  failed: number;
  pending: number;
  /** 확인 대기 중 모델이나 첫 확인자가 합격으로 본 사진. 서버가 보내지 않은 날이 있으면 null */
  candidates: number | null;
  routed: number;
  /** 수율. 합격 후보가 기다리면 범위의 낮은 쪽 */
  yieldRate: number | null;
  /** 범위의 높은 쪽. 기다리는 합격 후보가 없으면 yieldRate와 같다 */
  yieldHigh: number | null;
  reviewRate: number | null;
}

/** 이보다 넓은 범위는 말하지 않는다 (서버의 review_counts.YIELD_WIDTH) */
const YIELD_WIDTH = 0.05;

/** 서버의 review_counts.rates와 같은 규칙. 하루와 기간의 값은 서버가 주며, 화면은 주마다 묶을 때만 이 규칙을 쓴다. */
export function yieldRange(passed: number, failed: number, candidates: number) {
  const base = passed + failed + candidates;
  const told = passed + failed > 0 && candidates <= base * YIELD_WIDTH;
  return {
    yieldRate: told ? passed / base : null,
    yieldHigh: told ? (passed + candidates) / base : null,
  };
}

/** 기간의 수율도, 그 안의 어느 날의 수율도 없을 때만 ‘확정하면 표시합니다’라고 말한다. 하루라도 있으면 선이 그려진다. */
export const noYieldDrawn = (
  totals: Pick<TrendPoint, 'yieldRate'>,
  points: readonly Pick<TrendPoint, 'yieldRate'>[],
) => totals.yieldRate == null && points.every((p) => p.yieldRate == null);

function point(days: TrendDay[]): TrendPoint {
  const sum = days.reduce(
    (a, d) => ({
      total: a.total + d.total,
      passed: a.passed + d.passed,
      failed: a.failed + d.failed,
      pending: a.pending + d.pending,
      // 기다리는 사진이 없는 날에는 후보도 없다. 그 밖에 서버가 보내지 않은 수는 0장이 아니라 모르는 수다.
      candidates: plus(a.candidates, d.candidates ?? (d.pending ? null : 0)),
      routed: a.routed + d.routed,
    }),
    { total: 0, passed: 0, failed: 0, pending: 0, candidates: 0 as number | null, routed: 0 },
  );
  return {
    from: days[0]!.day,
    to: days.at(-1)!.day,
    ...sum,
    ...rates(days, sum),
  };
}

const plus = (a: number | null, b: number | null) => (a === null || b === null ? null : a + b);

/** 하루의 비율은 서버가 준 값 그대로다. 여러 날을 묶을 때만 합계에서 계산하며, 모르는 수가 있으면 비워 둔다. */
function rates(
  days: TrendDay[],
  sum: Pick<TrendPoint, 'total' | 'passed' | 'failed' | 'candidates' | 'routed'>,
) {
  const [only] = days;
  if (days.length === 1 && only)
    return {
      yieldRate: only.yieldRate,
      yieldHigh: only.yieldHigh ?? only.yieldRate,
      reviewRate: only.reviewRate,
    };
  const range =
    sum.candidates === null
      ? { yieldRate: null, yieldHigh: null }
      : yieldRange(sum.passed, sum.failed, sum.candidates);
  return { ...range, reviewRate: sum.total ? sum.routed / sum.total : null };
}

/** 월요일에 시작하는 주. 기간의 처음과 끝 주는 짧을 수 있다. */
function weekKey(day: string): string {
  const d = new Date(day + 'T12:00:00Z');
  const back = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - back);
  return d.toISOString().slice(0, 10);
}

export function trendPoints(days: TrendDay[], grain: Grain): TrendPoint[] {
  if (days.length === 0) return [];
  if (grain === 'day') return days.map((d) => point([d]));
  const groups = new Map<string, TrendDay[]>();
  for (const d of days) {
    const k = weekKey(d.day);
    groups.set(k, [...(groups.get(k) ?? []), d]);
  }
  return [...groups.values()].map(point);
}

export interface ParetoRow {
  /** null이면 모델이 종류를 남기지 않은 불합격 (사람이 불합격으로 확정한 사진 등) */
  type: string | null;
  /** 접은 나머지 종류 수 (기타 행만) */
  folded: number;
  count: number;
  share: number;
  cumulative: number;
}

/**
 * 많은 순서의 불량 종류와 누적 비율. 종류가 많으면 `limit - 1`개만 두고 나머지는 기타로 접는다.
 * 비율의 분모는 종류별 장수의 합이다 (한 사진에 종류가 둘이면 두 번 센다).
 */
export function paretoRows(items: ParetoItem[], limit = 8): ParetoRow[] {
  const sorted = [...items]
    .filter((i) => i.count > 0)
    .sort((a, b) => b.count - a.count || (a.type === null ? 1 : b.type === null ? -1 : 0));
  const total = sorted.reduce((a, i) => a + i.count, 0);
  if (!total) return [];
  const shown =
    sorted.length > limit
      ? [
          ...sorted.slice(0, limit - 1).map((i) => ({ ...i, folded: 0 })),
          {
            type: OTHER,
            folded: sorted.length - (limit - 1),
            count: sorted.slice(limit - 1).reduce((a, i) => a + i.count, 0),
          },
        ]
      : sorted.map((i) => ({ ...i, folded: 0 }));
  let running = 0;
  return shown.map((i) => {
    running += i.count;
    return {
      type: i.type,
      folded: i.folded,
      count: i.count,
      share: i.count / total,
      cumulative: running / total,
    };
  });
}

/** 기타 행의 표시. 불량 종류 이름과 겹치지 않게 제어 문자를 쓴다. */
export const OTHER = '\u0000other';

/** 누적 80%에 처음 닿는 행까지가 "주요 종류"다 */
export function vitalFew(rows: ParetoRow[]): number {
  const i = rows.findIndex((r) => r.cumulative >= 0.8 - 1e-9);
  return i < 0 ? rows.length : i + 1;
}

export type HoldState =
  /** 보류 중 모델이 합격으로 본 사진이 기간 안에 없다 */
  | 'none'
  /** 사람이 불합격으로 확정한 사진이 있다 (모델 판단대로였다면 놓쳤을 불량) */
  | 'missed'
  /** 확정한 사진은 모두 합격이었다 */
  | 'agreed'
  /** 아직 아무것도 확정하지 않았다 */
  | 'open';

export function holdState(h: HoldComparison | null | undefined): HoldState {
  if (!h || h.held === 0) return 'none';
  if (h.confirmedFail > 0) return 'missed';
  if (h.confirmedPass > 0) return 'agreed';
  return 'open';
}

/** 마지막으로 놓쳤을 불량이 나온 날(없으면 보류를 시작한 날)부터 오늘까지 지난 날 수 */
export function daysWithoutMiss(h: HoldComparison, today: string): number | null {
  const from = h.lastMissDay ?? h.firstHeldDay;
  if (!from || !parseDay(from) || !parseDay(today) || from > today) return null;
  const ms = Date.parse(today + 'T00:00:00Z') - Date.parse(from + 'T00:00:00Z');
  return Number.isFinite(ms) ? ms / 86_400_000 : null;
}

/** "2026-12-02" → "12월 2일 (수)" 또는 짧게 "12. 2." (날짜 그대로, 시간대 변환 없이) */
export function dayName(day: string, style: 'long' | 'short' | 'full' = 'long'): string {
  return style === 'short'
    ? dayText(day, { month: 'numeric', day: 'numeric' })
    : dayText(day, {
        year: style === 'full' ? 'numeric' : undefined,
        month: 'long',
        day: 'numeric',
        weekday: style === 'full' ? 'long' : 'short',
      });
}

/** 주마다 묶은 그림의 가로축 이름: 해가 바뀌는 기간이므로 연도를 붙인다 ("25. 12. 1.") */
export function weekTick(day: string): string {
  return dayText(day, { year: '2-digit', month: 'numeric', day: 'numeric' });
}

/** 주별 표에서는 한 해 전 연말도 보인다. 해를 넘는 주는 양쪽 연도를 적는다. */
export function pointName(
  p: Pick<TrendPoint, 'from' | 'to'>,
  style: 'long' | 'short' | 'year' = 'long',
) {
  if (style === 'short') return dayName(p.from, 'short');
  if (p.from === p.to && style !== 'year') return dayName(p.from);
  const fromYear = p.from.slice(0, 4);
  const toYear = p.to.slice(0, 4);
  const start = `${fromYear}년 ${dayName(p.from)}`;
  if (p.from === p.to) return start;
  const end = fromYear === toYear ? dayName(p.to) : `${toYear}년 ${dayName(p.to)}`;
  return `${start} ~ ${end}`;
}

/** 결정 기록 화면을 여는 주소의 조건 (기록 화면의 날짜 칸에 그대로 들어간다) */
export function recordsQuery(q: {
  from?: string;
  to?: string;
  type?: string | null;
  verdict?: string;
  held?: boolean;
  q?: string;
}): string {
  const p = new URLSearchParams();
  if (q.from) p.set('from', q.from);
  if (q.to) p.set('to', q.to);
  if (q.type !== undefined) p.set('type', q.type ?? '');
  if (q.verdict) p.set('verdict', q.verdict);
  if (q.held) p.set('held', '1');
  if (q.q) p.set('q', q.q);
  return p.toString();
}

/** 0~1 비율 → "97.4%" (소수 한 자리. 99.95% 이상은 반올림해도 100%가 되지 않게 99.9%) */
export function rateText(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const p = v * 100;
  if (p >= 99.95 && p < 100) return '99.9%';
  if (p > 0 && p < 0.05) return '0.1% 미만';
  return `${p.toFixed(1)}%`;
}

/** 확정분 수율. 합격 후보가 기다리면 "96.8%~97.1%", 두 값이 같게 읽히면 하나만 적는다. */
export function yieldText(t: { yieldRate: number | null; yieldHigh?: number | null }): string {
  const low = rateText(t.yieldRate);
  const high = rateText(t.yieldHigh ?? t.yieldRate);
  return low === high ? low : `${low}~${high}`;
}

/** 축의 간격은 0.25%p까지 작아진다. 점의 측정값과 달리 눈금은 반올림하지 않는다. */
export function rateTick(v: number): string {
  const hundredths = Math.round(v * 10_000);
  return `${(hundredths / 100).toFixed(hundredths % 10 === 0 ? 1 : 2)}%`;
}

export const countText = (n: number) => `${n.toLocaleString('ko-KR')}장`;

/** 확인 대기가 검사의 이만큼 이상이면 확정분 수율이 라인의 양품 비율과 다를 수 있다고 함께 말한다 */
export const PENDING_CAUTION = 0.2;

/** 검사 중 확인 대기의 몫 (0~1). 검사가 없으면 null */
export function pendingShare(t: { total: number; pending: number }): number | null {
  return t.total > 0 ? t.pending / t.total : null;
}
