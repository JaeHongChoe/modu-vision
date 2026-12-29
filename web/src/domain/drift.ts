import type { DriftAlert, DriftDay, Thresholds } from '../api/generated';
import { dayText } from './siteTime';

/**
 * 변화 감지 요약: 서버가 날마다 준 값(DriftDay)을 최근 n일 하나로 묶는다.
 * 서버의 경보는 하루 단위로 판단하므로(그날 값 > 허용 범위), 기간의 상태도 "벗어난 날이 있었는가"로 정한다.
 */

/** 정상 범위 · 벗어남 · 아직 알 수 없음 */
export type MetricState = 'ok' | 'out' | 'unknown';

export const RATE_METRICS = ['reviewRate', 'passToFailRate'] as const;
export const INPUT_METRICS = ['brightness', 'sharpness', 'pixels'] as const;
export type Metric = (typeof RATE_METRICS)[number] | (typeof INPUT_METRICS)[number];

export const DEFAULT_THRESHOLDS = {
  reviewRate: 0.2,
  passToFailRate: 0.02,
  inputRelativeChange: 0.25,
} as const;

export interface MetricSummary {
  metric: Metric;
  /** 날마다의 값 (없으면 null). 그래프에 쓴다. */
  daily: (number | null)[];
  /** 기간 전체 값. 장수로 정확히 묶을 수 있는 재검률만 준다. */
  overall: number | null;
  /** 값이 가장 높았던 날과 그 값 */
  peak: { day: string; value: number } | null;
  limit: number;
  /** 허용 범위를 넘은 날 수 */
  outDays: number;
  /** 값이 있는 날 수 */
  knownDays: number;
  /** 검사했지만 이 항목을 계산할 수 없는 날 수 */
  missingDays: number;
  /** 자동 합격을 보류해 합격 후보를 모두 사람에게 보낸 날 수. 그날의 재검률에는 허용 범위를 적용하지 않는다. */
  closedDays: number;
  /** 표시 중인 값과 같은 범위의 실제 장수. 알 수 없으면 비워 둔다. */
  count: { part: number; total: number } | null;
  state: MetricState;
}

export interface VerdictMix {
  pass: number;
  review: number;
  fail: number;
}

export interface WindowSummary {
  days: DriftDay[];
  volume: number;
  /** 읽을 수 없는 판정 기록 수. 다른 숫자에는 들어 있지 않다. */
  unreadable: number;
  /** 다른 운영 모델이 판정한 사진. 서버가 아직 세고 있으면 null이며 어느 수에도 들어가지 않는다. */
  otherModels: number | null;
  mix: VerdictMix;
  sortingCount: number;
  sortedByPerson: number | null;
  classified: number;
  categories: [string, number][];
  /** 사람이 확인한 장수와 그중 모델의 합격·불합격 판정을 뒤집은 장수. 재검으로 온 사진의 확정은 뒤집은 것이 아니다. */
  reviewed: number;
  overturned: number;
  passToFail: number;
  failToPass: number;
  rates: MetricSummary[];
  inputs: MetricSummary[];
  /** 새 날짜부터 */
  alerts: { day: string; alert: DriftAlert }[];
  /** 벗어난 항목 수 (재검률·합격→불합격·사진 특성) */
  outCount: number;
  state: MetricState;
}

/** 서버의 판정 구성 열쇠는 한국어 판정 이름이다 (결정 기록의 verdict). */
export function verdictMix(day: Pick<DriftDay, 'verdictMix'>): VerdictMix {
  const m = day.verdictMix;
  return { pass: m['합격'] ?? 0, review: m['재검'] ?? 0, fail: m['불합격'] ?? 0 };
}

// 종류 이름 ‘합격’과 판정 ‘합격’을 합치지 않는다. 서버가 붙인 앞부분 한 번만 뗀다.
const CATEGORY = '분류 · ';
function categoriesOf(day: DriftDay) {
  return Object.entries(day.verdictMix).filter(([key]) => key.startsWith(CATEGORY));
}

export function classifiedCount(day: DriftDay): number {
  return categoriesOf(day).reduce((sum, [, count]) => sum + count, 0);
}

function limitOf(metric: Metric, t: Thresholds): number {
  if (metric === 'reviewRate') return t.reviewRate ?? DEFAULT_THRESHOLDS.reviewRate;
  if (metric === 'passToFailRate') return t.passToFailRate ?? DEFAULT_THRESHOLDS.passToFailRate;
  return t.inputRelativeChange ?? DEFAULT_THRESHOLDS.inputRelativeChange;
}

function valueOf(day: DriftDay, metric: Metric): number | null {
  if (metric === 'reviewRate') return day.reviewRate;
  if (metric === 'passToFailRate') return day.passToFailRate;
  return day.inputs[metric]?.relativeChange ?? null;
}

function rateCount(day: DriftDay, metric: Metric): MetricSummary['count'] {
  if (metric === 'passToFailRate') {
    return day.passReviewed && day.passToFailRate === day.passToFail / day.passReviewed
      ? { part: day.passToFail, total: day.passReviewed }
      : null;
  }
  if (metric !== 'reviewRate' || day.reviewRate == null || day.volume <= 0) return null;
  const part = Math.round(day.reviewRate * day.volume);
  // 서버는 정수 장수로 나눈 값을 그대로 보낸다. 반올림한 비율에서 장수를 짐작하지 않는다.
  return part >= 0 && part <= day.volume && part / day.volume === day.reviewRate
    ? { part, total: day.volume }
    : null;
}

function metricSummary(days: DriftDay[], metric: Metric, t: Thresholds): MetricSummary {
  const limit = limitOf(metric, t);
  const daily = days.map((d) => valueOf(d, metric));
  let peak: MetricSummary['peak'] = null;
  let outDays = 0;
  let knownDays = 0;
  let missingDays = 0;
  let closedDays = 0;
  let count: MetricSummary['count'] = null;
  daily.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      if (days[i]!.volume > 0) missingDays++;
      return;
    }
    knownDays += 1;
    if (metric === 'reviewRate' && days[i]!.reviewJudged === false) closedDays += 1;
    else if (v > limit) outDays += 1;
    if (!peak || v > peak.value) {
      peak = { day: days[i]!.day, value: v };
      count = rateCount(days[i]!, metric);
    }
  });
  let overall: number | null = null;
  if (metric === 'reviewRate' && !missingDays) {
    const counts = days.filter((d) => d.volume > 0).map((d) => rateCount(d, metric));
    if (counts.length && counts.every((c) => c !== null)) {
      count = counts.reduce((a, c) => ({ part: a.part + c.part, total: a.total + c.total }));
      overall = count.part / count.total;
    }
  }
  const state: MetricState = outDays > 0 ? 'out' : knownDays > closedDays ? 'ok' : 'unknown';
  return {
    metric,
    daily,
    overall,
    peak,
    limit,
    outDays,
    knownDays,
    missingDays,
    closedDays,
    count,
    state,
  };
}

export function summarizeWindow(days: DriftDay[], t: Thresholds): WindowSummary {
  const mix: VerdictMix = { pass: 0, review: 0, fail: 0 };
  const categories = new Map<string, number>();
  let sortingCount = 0;
  let sortedByPerson: number | null = 0;
  let classified = 0;
  let volume = 0;
  let unreadable = 0;
  let otherModels: number | null = 0;
  let reviewed = 0;
  let passToFail = 0;
  let failToPass = 0;
  for (const d of days) {
    const m = verdictMix(d);
    mix.pass += m.pass;
    mix.review += m.review;
    mix.fail += m.fail;
    for (const [key, count] of categoriesOf(d)) {
      const name = key.slice(CATEGORY.length);
      categories.set(name, (categories.get(name) ?? 0) + count);
      classified += count;
    }
    sortingCount += d.sortingCount ?? classifiedCount(d);
    if (d.volume && d.sortedByPerson == null) sortedByPerson = null;
    else if (sortedByPerson != null) sortedByPerson += d.sortedByPerson ?? 0;
    volume += d.volume;
    unreadable += d.unreadableRecords ?? 0;
    if (d.otherModels == null) otherModels = null;
    else if (otherModels != null) otherModels += d.otherModels;
    reviewed += d.reviewed;
    passToFail += d.passToFail;
    failToPass += d.failToPass;
  }
  const overturned = passToFail + failToPass;
  const rates = RATE_METRICS.map((m) => metricSummary(days, m, t));
  const inputs = INPUT_METRICS.map((m) => metricSummary(days, m, t));
  const alerts = days.flatMap((d) => d.alerts.map((alert) => ({ day: d.day, alert }))).reverse();
  const all = [...rates, ...inputs];
  const outCount = all.filter((m) => m.state === 'out').length;
  const sortingOnly = volume > 0 && sortingCount === volume;
  const state: MetricState = outCount
    ? 'out'
    : rates.some((m) => m.state === 'ok') &&
        rates.every(
          (m) =>
            m.state === 'ok' ||
            (m.closedDays > 0 && m.closedDays === m.knownDays) ||
            (sortingOnly && m.metric === 'passToFailRate'),
        )
      ? 'ok'
      : 'unknown';
  return {
    days,
    volume,
    unreadable,
    otherModels,
    mix,
    sortingCount,
    sortedByPerson,
    classified,
    categories: [...categories].sort(([a], [b]) => a.localeCompare(b, 'ko-KR')),
    reviewed,
    overturned,
    passToFail,
    failToPass,
    rates,
    inputs,
    alerts,
    outCount,
    state,
  };
}

/** 이미 서버에서 나눈 날짜다. 브라우저 시간대에 따라 전날로 밀리지 않게 한다. */
export function dayLabel(day: string, style: 'long' | 'short' = 'long'): string {
  return style === 'short'
    ? dayText(day, { month: 'numeric', day: 'numeric' })
    : dayText(day, { month: 'long', day: 'numeric', weekday: 'short' });
}

function roundedPercent(value: number) {
  const scale = value < 0.1 || (value >= 0.995 && value <= 1.005) ? 1000 : 100;
  return Math.round(value * scale) / scale;
}

/** 0.0612 → "6.1%". 소수 첫째 자리까지, 정수면 소수점 없이. */
export function percent(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '';
  if (value > 0 && value < 0.001) return '0.1% 미만';
  if (value > 0.999 && value < 1) return '99.9% 초과';
  if (value > 1 && value < 1.001) return '100% 초과';
  return limitPercent(roundedPercent(value));
}

/** 소수점 위치만 옮긴다. 입력값을 100으로 나누면서 경계값이 한 단계 달라지지 않게 한다. */
export function shiftLimit(value: number, places: 2 | -2): number {
  const [digits, exponent = 0] = String(value).split('e');
  return Number(`${digits}e${Number(exponent) + places}`);
}

export function limitPercent(value: number): string {
  return value.toLocaleString('ko-KR', { style: 'percent', maximumSignificantDigits: 17 });
}

/** 설정한 허용 범위와 반올림한 측정값이 반대로 읽히거나 같아 보이지 않게 한다. */
export function comparedPercent(value: number, limit: number): string {
  if (value === limit) return limitPercent(limit);
  if (Math.sign(roundedPercent(value) - limit) === Math.sign(value - limit)) return percent(value);
  const precise = Math.round(value * 10000) / 10000;
  if (
    Math.sign(precise - limit) === Math.sign(value - limit) &&
    (precise !== 0 || value === 0) &&
    (precise !== 1 || value === 1)
  )
    return limitPercent(precise);
  return `${limitPercent(limit)} ${value > limit ? '초과' : '미만'}`;
}
