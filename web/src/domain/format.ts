import { confidenceWord as W } from '../messages';

/** 초 → "mm:ss" */
export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

export function confidenceWord(confidence: number): string {
  return confidence >= 90 ? W.high : confidence >= 70 ? W.mid : W.low;
}

/** 바이트 → "12 MB" (1 MB 미만은 KB, 1 GB 이상은 GB) */
export function formatBytes(n: number): string {
  if (n < 1024 * 1024) return `${Math.max(0, Math.round(n / 1024))} KB`;
  const mb = n / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb < 10 ? mb.toFixed(1) : Math.round(mb)} MB`;
}

/**
 * UTC ISO 시각 → 사용자 시간대의 "2026-12-02 15:07". 읽을 수 없으면 null.
 * 화면의 날짜·시각은 모두 이 한 형식으로 쓴다 (관리 화면의 표와 같다).
 */
export function formatDateTime(iso: string | null | undefined): string | null {
  return formatStamp(iso);
}

/** Unix 초 → 같은 형식 */
export function formatUnix(seconds: number | null | undefined): string | null {
  return seconds == null ? null : formatDateTime(new Date(seconds * 1000).toISOString());
}

/** 바이트 → "5.2 GB" (GiB, 소수 첫째 자리) */
export function formatGiB(n: number): string {
  return `${(n / 1024 ** 3).toFixed(1)} GB`;
}

/** UTC ISO 시각 → 사용자 시간대의 "10:02" (24시간). 읽을 수 없으면 null. */
export function formatTimeOfDay(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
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

const pad2 = (n: number) => String(n).padStart(2, '0');

/** UTC ISO 시각 → 사용자 시간대의 "2026-12-02 15:07" (관리 화면의 표 형식). 읽을 수 없으면 null. */
export function formatStamp(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return `${formatDay(d)} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/** Date → 사용자 시간대의 "2026-12-02" */
export function formatDay(d: Date): string {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

/**
 * "2026-12-02" → 사용자 시간대의 그날 0시(Date). 형식이 다르거나 없는 날짜(2월 30일 등)면 null.
 * 끝 날짜를 포함하려면 호출하는 쪽이 하루를 더한다.
 */
export function parseDay(text: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text.trim());
  if (!m) return null;
  const [y, mo, da] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const d = new Date(y, mo - 1, da);
  return d.getFullYear() === y && d.getMonth() === mo - 1 && d.getDate() === da ? d : null;
}
