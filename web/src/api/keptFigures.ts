import { useEffect, useState } from 'react';

/** 서버가 조금 전에 읽은 수를 보일 수 있는 시간. 읽기를 시작한 때부터 센다 (backend/api/v2/shared_cards.py의 LATEST_SECONDS) */
export const KEPT_MS = 10_000;
/** 기한보다 이만큼 먼저 다시 묻는다. 새 답이 제때 오면 수가 사라지지 않는다. */
const AHEAD_MS = 2_000;
const SHORTEST_MS = 1_000;
/** 답이 오는 동안 지날 수 있는 시간. 이보다 오래되었다고 나오면 이 기기와 서버의 시계가 다르다. */
const ON_THE_WAY_MS = 5_000;

/** `readAt`에 읽은 수를 언제까지 보일 수 있는가. 시계가 서버와 다르면 답을 받은 때부터 센다. */
export function keptUntil(readAt: string, receivedAt: number): number {
  const age = receivedAt - Date.parse(readAt);
  return receivedAt + KEPT_MS - (age >= 0 && age <= KEPT_MS + ON_THE_WAY_MS ? age : 0);
}

export const isOver = (readAt: string | null | undefined, receivedAt: number) =>
  !!readAt && keptUntil(readAt, receivedAt) <= Date.now();

type Times = readonly (string | null | undefined)[];

/** 다음에 물을 때까지의 시간: 보통의 간격이나, 조금 전에 읽은 수가 있으면 그 기한에 앞선 때 */
export function askAgainIn(usual: number, times: Times, receivedAt: number): number {
  const ends = times.filter((at) => !!at).map((at) => keptUntil(at!, receivedAt));
  return Math.max(SHORTEST_MS, Math.min(usual, ...ends.map((end) => end - AHEAD_MS - Date.now())));
}

/** 새 답이 오지 않아도 기한이 되는 순간에 화면을 다시 그린다. */
export function useKeptBounds(times: Times, receivedAt: number) {
  const [, draw] = useState(0);
  const ends = times.filter((at) => !!at && !isOver(at, receivedAt));
  const next = Math.min(...ends.map((at) => keptUntil(at!, receivedAt)));
  useEffect(() => {
    if (!Number.isFinite(next)) return;
    const timer = setTimeout(() => draw((n) => n + 1), Math.max(0, next - Date.now()) + 1);
    return () => clearTimeout(timer);
  }, [next]);
}
