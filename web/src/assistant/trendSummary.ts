import { rateText, yieldRange, yieldText, PENDING_CAUTION } from '../domain/trends';
import { num } from '../domain/num';
import { trends as T } from '../messages.trends';

const count = (v: unknown): v is number =>
  typeof v === 'number' && Number.isSafeInteger(v) && v >= 0;

function calendarDay(value: unknown) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = Date.parse(value + 'T00:00:00Z');
  return Number.isFinite(date) && new Date(date).toISOString().slice(0, 10) === value ? date : null;
}

export function trendPeriod(result: Record<string, unknown> | null) {
  const n = result?.periodDays;
  const from = calendarDay(result?.start),
    to = calendarDay(result?.end);
  return count(n) &&
    n >= 1 &&
    n <= 366 &&
    from !== null &&
    to !== null &&
    to - from === (n - 1) * 86_400_000
    ? n
    : null;
}

/** 과거 조회에서 일별 목록만 남은 경우, 처음 100일의 합계를 전체로 간주하지 않는다. */
export function trendLines(r: Record<string, unknown>) {
  const missing = {
    lines: ['이 기간의 집계 결과를 확인할 수 없습니다. 운영 추이에서 확인하십시오.'],
    warningLines: [0],
  };
  if (
    !trendPeriod(r) ||
    typeof r.timeZone !== 'string' ||
    !/^[A-Za-z0-9_+/.: -]{1,64}$/.test(r.timeZone)
  )
    return missing;
  const dates = `${r.start} ~ ${r.end} · ${r.timeZone}`;
  if (r.preparing === true)
    return {
      lines: [dates, T.preparing.title + '. 운영 현황을 열어 정리가 끝난 뒤 확인하십시오.'],
      warningLines: [1],
    };
  if (count(r.uncertainRecords) && r.uncertainRecords > 0) {
    const lines = [
      dates,
      `전체 기간 중 ${num(r.uncertainRecords)}건을 읽지 못했습니다. 운영 추이의 집계 범위를 확인하십시오.`,
    ];
    if (count(r.knownFailed) && r.knownFailed) lines.push(T.partial.failed(r.knownFailed));
    if (count(r.knownMisses) && r.knownMisses) lines.push(T.hold.headline.missed(r.knownMisses));
    if (count(r.knownDeletedPending) && r.knownDeletedPending)
      lines.push(T.partial.deleted(r.knownDeletedPending));
    return { lines, warningLines: lines.slice(1).map((_, i) => i + 1) };
  }
  if (r.uncertainRecords !== 0 || r.partial || !r.totals || typeof r.totals !== 'object')
    return missing;
  const { total, passed, failed, pending, routed, yieldRate, reviewRate, ...rest } =
    r.totals as Record<string, unknown>;
  // 이전 서버의 조회에는 없다.
  const candidates = rest.candidates ?? 0;
  const yieldHigh = 'yieldHigh' in rest ? rest.yieldHigh : yieldRate;
  if (!count(passed) || !count(failed) || !count(candidates)) return missing;
  const range = yieldRange(passed, failed, candidates);
  if (
    !count(total) ||
    !count(pending) ||
    !count(routed) ||
    candidates > pending ||
    total !== passed + failed + pending ||
    routed > total ||
    yieldRate !== range.yieldRate ||
    yieldHigh !== range.yieldHigh ||
    reviewRate !== (total ? routed / total : null) ||
    !count(r.deletedPending) ||
    r.deletedPending > pending
  )
    return missing;
  if (!total) return { lines: [dates, '이 기간에 운영 검사 기록이 없습니다.'] };
  const lines = [
    dates,
    `운영 검사 ${num(total)}장 · 불합격 ${num(failed)}장 · 확인 대기 ${num(pending)}장`,
    yieldRate !== null
      ? `확정분 수율 ${yieldText(range)} · ${T.confirmed(passed, failed)}`
      : `확정분 수율은 ${T.yieldChart.unavailable}`,
    `재검률 ${rateText(routed / total)} · 처음 재검으로 보낸 사진 ${num(routed)}장`,
  ];
  const warningLines: number[] = [];
  const warn = (text: string) => {
    warningLines.push(lines.length);
    lines.push(text);
  };
  if (r.deletedPending) warn(T.deletedPending(r.deletedPending));
  if (pending / total >= PENDING_CAUTION && yieldRate !== null)
    warn(T.yieldCaution(rateText(pending / total), passed + failed, candidates));
  if (r.hold && typeof r.hold === 'object') {
    const { held, confirmedPass, confirmedFail, open, basisUnknown } = r.hold as Record<
      string,
      unknown
    >;
    if (
      count(held) &&
      count(confirmedPass) &&
      count(confirmedFail) &&
      count(open) &&
      confirmedPass + confirmedFail + open === held &&
      held <= total
    ) {
      const checked = confirmedPass + confirmedFail;
      if (confirmedFail)
        warn(
          `자동 합격 보류 중 현재 모델이 합격으로 본 사진을 사람이 ${num(checked)}장 확인해 ${num(confirmedFail)}장을 불합격으로 확정했습니다.`,
        );
      if (open) warn(`보류 기간의 모델 판단 대조를 기다리는 사진 ${num(open)}장`);
    } else warn('보류 기간의 모델 판단 대조 결과를 확인할 수 없습니다.');
    if (count(basisUnknown) && basisUnknown)
      warn(`모델 판단을 알 수 없어 대조에서 제외한 사진 ${num(basisUnknown)}장`);
  }
  return { lines, warningLines };
}
