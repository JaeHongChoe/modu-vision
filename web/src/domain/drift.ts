import type { DriftAlert, DriftDay, Thresholds } from '../api/generated';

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
  mix: VerdictMix;
  /** 사람이 확인한 장수와 그중 모델 판정을 바꾼 장수 */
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

function metricSummary(days: DriftDay[], metric: Metric, t: Thresholds): MetricSummary {
  const limit = limitOf(metric, t);
  const daily = days.map((d) => valueOf(d, metric));
  let peak: MetricSummary['peak'] = null;
  let outDays = 0;
  let knownDays = 0;
  daily.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) return;
    knownDays += 1;
    if (v > limit) outDays += 1;
    if (!peak || v > peak.value) peak = { day: days[i]!.day, value: v };
  });
  let overall: number | null = null;
  if (metric === 'reviewRate') {
    // 재검률 = 모델이 재검으로 본 장수 / 검사 장수. 날마다 rate × volume이 그날의 재검 장수다.
    let num = 0;
    let den = 0;
    days.forEach((d) => {
      if (d.reviewRate == null || d.volume <= 0) return;
      num += d.reviewRate * d.volume;
      den += d.volume;
    });
    overall = den > 0 ? num / den : null;
  }
  const state: MetricState = outDays > 0 ? 'out' : knownDays > 0 ? 'ok' : 'unknown';
  return { metric, daily, overall, peak, limit, outDays, knownDays, state };
}

export function summarizeWindow(days: DriftDay[], t: Thresholds): WindowSummary {
  const mix: VerdictMix = { pass: 0, review: 0, fail: 0 };
  let volume = 0;
  let reviewed = 0;
  let overturned = 0;
  let passToFail = 0;
  let failToPass = 0;
  for (const d of days) {
    const m = verdictMix(d);
    mix.pass += m.pass;
    mix.review += m.review;
    mix.fail += m.fail;
    volume += d.volume;
    reviewed += d.reviewed;
    if (d.overrideRate != null) overturned += Math.round(d.overrideRate * d.reviewed);
    passToFail += d.passToFail;
    failToPass += d.failToPass;
  }
  const rates = RATE_METRICS.map((m) => metricSummary(days, m, t));
  const inputs = INPUT_METRICS.map((m) => metricSummary(days, m, t));
  const alerts = days.flatMap((d) => d.alerts.map((alert) => ({ day: d.day, alert }))).reverse();
  const all = [...rates, ...inputs];
  const outCount = all.filter((m) => m.state === 'out').length;
  const state: MetricState = outCount
    ? 'out'
    : rates.every((m) => m.state === 'ok')
      ? 'ok'
      : 'unknown';
  return {
    days,
    volume,
    mix,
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

/**
 * 서버의 날짜 칸("2026-12-02")은 세계 표준시 0시에 시작한다. 사용자에게는 그 칸이 시작하는
 * 이 컴퓨터 시간대의 날짜로 보인다 ("12월 2일"). 시간대 이름은 보이지 않는다.
 */
export function dayLabel(day: string, style: 'long' | 'short' = 'long'): string {
  const d = new Date(day + 'T00:00:00Z');
  if (Number.isNaN(d.getTime())) return day;
  return style === 'short'
    ? d.toLocaleDateString('ko-KR', { month: 'numeric', day: 'numeric' })
    : d.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' });
}

/** 0.0612 → "6.1%". 소수 첫째 자리까지, 정수면 소수점 없이. */
export function percent(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '';
  return (
    (value * 100).toLocaleString('ko-KR', {
      maximumFractionDigits: value * 100 < 10 ? 1 : 0,
    }) + '%'
  );
}
