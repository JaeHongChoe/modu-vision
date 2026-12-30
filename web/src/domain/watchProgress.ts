import type { WatchProgress } from '../api/generated';
import { watchProgress as M } from '../messages.watchProgress';
import { formatDateTime } from './format';

/** 아직 판정이 없는 사진: 사본을 확보하지 못한 사진과 확보했으나 판정하지 않은 사진 */
export const waitingPhotos = (p: Pick<WatchProgress, 'unsecured' | 'unjudged'>) =>
  p.unsecured + p.unjudged;

/**
 * 가장 오래 기다린 시간(초). 이 컴퓨터의 시계로 잰다. 시계가 서버와 어긋나 앞뒤가 맞지 않으면(미래의 시각이거나, 서버는 기준을
 * 넘었다는데 넘지 않았으면) 틀린 시간을 적지 않도록 null이다.
 */
export function waitedSeconds(p: WatchProgress, now: number): number | null {
  const seconds = elapsed(p.oldestWaitingAt, now);
  return p.behind && seconds !== null && seconds < p.behindLimitSeconds ? null : seconds;
}

/** 그 시각부터 지난 시간(초). 시각을 모르거나 미래의 시각이면 null */
export function elapsed(at: string | null | undefined, now: number): number | null {
  const seconds = at ? (now - Date.parse(at)) / 1000 : NaN;
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
}

/** 지연을 말하는 데 쓰는 값. 검사 화면, 운영 현황과 오늘이 같은 문장을 쓴다. */
export interface Lateness {
  waiting: number;
  oldestWaitingAt?: string | null;
  /** 가장 오래 기다린 시간(초). 모르면 null */
  seconds: number | null;
  receivedPerMinute?: number | null;
  finishedPerMinute?: number | null;
}

/** 속도의 문장. 두 수를 모두 알 때만 말하고, 하나라도 모르면 아무 말도 하지 않는다. */
export function paceSentences(p: Omit<Lateness, 'seconds'>): string[] {
  const received = p.receivedPerMinute;
  const finished = p.finishedPerMinute;
  if (received == null || finished == null) return [];
  const pace = M.pace(received, finished);
  if (received > finished) return [pace, M.grows];
  if (received === finished) return [pace, M.steady];
  return [pace, M.rest((p.waiting / (finished - received)) * 60)];
}

/** 지연 알림의 문장. 뒤처지지 않았으면 null */
export function behindSentences(p: WatchProgress, now: number): string[] | null {
  return p.behind
    ? behindText({ ...p, waiting: waitingPhotos(p), seconds: waitedSeconds(p, now) })
    : null;
}

export function behindText(late: Lateness): string[] {
  const at = formatDateTime(late.oldestWaitingAt);
  return [
    M.waiting(late.waiting),
    ...(at ? [M.oldest(at, late.seconds)] : []),
    ...paceSentences(late),
    M.hold,
  ];
}

/** 분으로 적은 기준을 초로. 서버가 받는 범위(60초~86,400초)를 벗어나거나 수가 아니면 null */
export function limitSeconds(minutes: string): number | null {
  const text = minutes.trim().replaceAll(',', '');
  if (!/^\d+(\.\d+)?$/.test(text)) return null;
  const seconds = Math.round(Number(text) * 60);
  return seconds >= 60 && seconds <= 86_400 ? seconds : null;
}
