import { confidenceWord as W } from '../messages.format';
import { siteDay, siteText, siteZone } from './siteTime';

/** 초 → "mm:ss" */
export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

export function confidenceWord(confidence: number): string {
  return confidence >= 90 ? W.high : confidence >= 70 ? W.mid : W.low;
}

/** 서버의 1024 기준을 그대로 쓴다. 소량의 파일과 측정하지 못한 값을 0으로 반올림하지 않는다. */
export function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n < 0) return '미측정';
  if (n < 1024) return `${n.toLocaleString('ko-KR')} B`;
  const gib = n >= 1024 ** 3;
  const mib = n >= 1024 ** 2;
  const value = n / (gib ? 1024 ** 3 : mib ? 1024 ** 2 : 1024);
  const digits = gib || (mib && value < 10) ? 1 : 0;
  const amount = value.toLocaleString('ko-KR', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${amount} ${gib ? 'GiB' : mib ? 'MiB' : 'KiB'}`;
}

/** 모델 비교·학습 설정·패키지에서는 큰 모델끼리도 0.1 MiB 차이를 대조할 수 있게 한다. */
export function formatModelSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 1024 ** 2) return formatBytes(bytes);
  const amount = (bytes / 1024 ** 2).toLocaleString('ko-KR', {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return `${amount} MiB`;
}

/**
 * UTC ISO 시각 → 현장 시간대의 "2026-12-02 15:07". 읽을 수 없으면 null.
 * 일반 시각은 분까지 표시한다. 연속 작업을 대조해야 하는 기록은 formatEventTime을 쓴다.
 */
export function formatDateTime(iso: string | null | undefined): string | null {
  return formatStamp(iso);
}

/** 서버 로그와 대조하는 시각. 같은 분에 여러 번 전송하거나 백업할 수 있다. */
export function formatEventTime(iso: string | null | undefined, withZone = false): string | null {
  const stamp = formatStampSeconds(iso);
  return stamp && withZone ? `${stamp} (${siteZone()})` : stamp;
}

/** Unix 초 → 같은 형식 */
export function formatUnix(seconds: number | null | undefined): string | null {
  return seconds == null ? null : formatDateTime(new Date(seconds * 1000).toISOString());
}

/** 저장 공간·학습 메모리·전송량은 같은 기준으로 표시한다. */
export const formatGiB = formatBytes;

/** UTC ISO 시각 → 현장 시간대의 "10:02" (24시간). 읽을 수 없으면 null. */
export function formatTimeOfDay(iso: string | null | undefined): string | null {
  return formatStamp(iso)?.slice(11) ?? null;
}

/** 방금 읽은 값의 시각: 현장 시간대의 "10:02:31". 읽을 수 없으면 null. */
export function formatSecondOfDay(iso: string | null | undefined): string | null {
  return formatStampSeconds(iso)?.slice(11) ?? null;
}

/** 서버 번호(검사·모델·작업)를 화면에 줄여 보일 때의 한 형식: 앞 6자리 */
export function formatShortId(id: string): string {
  return id.slice(0, 6);
}

/** 검사 이름: 시작한 날짜와 시각 ("2026-12-02 06:01 검사"). 시각을 읽을 수 없으면 짧은 번호로 구별한다. */
export function formatRunName(iso: string | null | undefined, id: string): string {
  const when = formatStamp(iso);
  return when ? `${when} 검사` : `검사 ${formatShortId(id)}`;
}

function stampOf(iso: string | null | undefined, seconds: boolean): string | null {
  const at = iso ? Date.parse(iso) : NaN;
  return Number.isNaN(at) ? null : siteText(at, seconds);
}

/** UTC ISO 시각 → 현장 시간대의 "2026-12-02 15:07" (관리 화면의 표 형식). 읽을 수 없으면 null. */
export function formatStamp(iso: string | null | undefined): string | null {
  return stampOf(iso, false);
}

/** 확정과 되돌림이 한 분 안에 이어지는 수정 이력에는 초까지 표시한다. */
export function formatStampSeconds(iso: string | null | undefined): string | null {
  return stampOf(iso, true);
}

/** Date → 현장 시간대의 "2026-12-02" */
export function formatDay(d: Date): string {
  return siteDay(d);
}

/**
 * "2026-12-02" → 그 날짜(UTC 0시의 Date). 형식이 다르거나 없는 날짜(2월 30일 등)면 null.
 * 날짜가 맞는지만 본다. 현장의 그날이 시작하는 순간은 operationBound로 구한다.
 */
export function parseDay(text: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text.trim());
  if (!m) return null;
  const [y, mo, da] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const d = new Date(Date.UTC(y, mo - 1, da));
  return d.getUTCFullYear() === y && d.getUTCMonth() === mo - 1 && d.getUTCDate() === da ? d : null;
}
