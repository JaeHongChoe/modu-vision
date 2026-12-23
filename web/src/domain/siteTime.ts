import { clock, wallText } from './clock';

/**
 * 현장 시간대: 사람이 읽는 모든 시각은 브라우저나 서버 컴퓨터가 아니라 설치한 현장의 시간대를 따른다.
 * 시간대는 화면을 그리기 전에 정해진다(로그인 확인 응답의 머리글, 로그인이 없는 설치는 /server/clock).
 * 화면은 domain/format의 함수를 쓰고, 여기서는 그 함수가 읽는 시간대와 형식을 정한다.
 */
export interface SiteClock {
  zone: string;
  /** 서버가 알려 준 시간대가 아니라 이 PC의 시간대를 쓰고 있다. 화면이 그 사실을 말해야 한다. */
  assumed: boolean;
  /** 화면을 그린 뒤에 서버의 시간대가 바뀌었다. 새로 고칠 때까지 이미 쓰던 시간대로 보인다. */
  changedTo: string | null;
}

let current: SiteClock | null = null;
const listeners = new Set<() => void>();

function set(next: SiteClock) {
  current = next;
  listeners.forEach((listener) => listener());
}

function readable(zone: string | null | undefined): zone is string {
  if (!zone) return false;
  try {
    clock(zone);
    return true;
  } catch {
    return false;
  }
}

/** 지금 쓰는 시간대. 정해지기 전에 시각을 그리면 이 PC의 시간대로 정하고 그 사실을 남긴다. */
export function siteClock(): SiteClock {
  current ??= {
    zone: new Intl.DateTimeFormat().resolvedOptions().timeZone,
    assumed: true,
    changedTo: null,
  };
  return current;
}

export const siteZone = (): string => siteClock().zone;

/** 시연 자료와 시험이 시간대를 정한다. 서버의 응답은 learnSiteZone으로 듣는다. */
export function setSiteZone(zone: string) {
  if (!readable(zone)) throw new RangeError(zone);
  if (current?.zone !== zone || current.assumed || current.changedTo)
    set({ zone, assumed: false, changedTo: null });
}

/** 서버의 응답이 알린 시간대. 처음 들으면 쓰고, 그 뒤에 달라지면 새로 고침을 안내하게 한다. */
export function learnSiteZone(zone: string | null | undefined) {
  if (!readable(zone)) return;
  if (!current) setSiteZone(zone);
  else if (current.zone === zone) setSiteZone(zone);
  else if (current.changedTo !== zone) set({ ...current, changedTo: zone });
}

export function onSiteClock(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** 순간 → "2026-12-24 06:08". 두 번 있는 시각에는 오프셋이 붙는다. */
export const siteText = (at: Date | number, seconds = false): string =>
  wallText(siteZone(), +at, seconds);

/** 순간이 속한 현장의 날짜 "2026-12-24" */
export const siteDay = (at: Date | number): string => clock(siteZone())(+at).slice(0, 10);

/** 파일 이름에 쓰는 시각 "2026-12-24_0608" (서버의 file_stamp와 같다) */
export const siteFileStamp = (at: Date | number): string =>
  clock(siteZone())(+at).slice(0, 16).replace(' ', '_').replace(':', '');

/** 서버가 이미 나눈 날짜("2026-12-02")를 그날 그대로 읽는다. 어느 시간대로도 옮기지 않는다. */
export function dayText(
  day: string,
  options: Pick<Intl.DateTimeFormatOptions, 'year' | 'month' | 'day' | 'weekday'>,
): string {
  const at = new Date(day + 'T00:00:00Z');
  if (Number.isNaN(at.getTime())) return day;
  return at.toLocaleDateString('ko-KR', { ...options, timeZone: 'UTC' });
}
