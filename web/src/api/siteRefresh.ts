import { useEffect, useRef } from 'react';
import { useQuery } from '@tanstack/react-query';
import { operationBound, operationStamp } from '../domain/operationTime';
import { siteZone } from '../domain/siteTime';
import type { ServerClock } from './generated';
import { readServerClock, siteClockSource } from './siteClock';

const fiveMinutes = 5 * 60_000;
export const periodicRead = {
  refetchInterval: fiveMinutes,
  refetchOnWindowFocus: 'always',
} as const;

export const diskRead = {
  refetchOnWindowFocus: ({ state }: { state: { dataUpdatedAt: number } }) =>
    Date.now() - state.dataUpdatedAt > 10 * 60_000,
};

function siteDate(clock: ServerClock) {
  return operationStamp(clock.now, clock.timeZone)?.slice(0, 10);
}

/** 자정이 가까우면 가벼운 서버 시계만 그때 한 번 더 읽는다. */
export function clockInterval(clock: ServerClock | undefined, elapsed: number) {
  if (!clock) return 60_000;
  const day = siteDate(clock);
  const end = day && operationBound(day, true, clock.timeZone);
  return end
    ? Math.max(500, Math.min(fiveMinutes, Date.parse(end) - Date.parse(clock.now) - elapsed + 1))
    : 60_000;
}

/** 프로젝트가 하나도 없는 저장 공간에서도 머리글과 같은 현장 시계를 본다. */
export function useRefreshAtMidnight(
  refetch: (options: { cancelRefetch: false }) => Promise<unknown>,
  enabled = true,
) {
  const previous = useRef<string>();
  const { data: day } = useQuery({
    queryKey: ['server-clock'],
    queryFn:
      siteClockSource === 'demo'
        ? async () => ({ timeZone: siteZone(), now: new Date().toISOString() })
        : readServerClock,
    enabled,
    refetchInterval: ({ state }) =>
      clockInterval(
        state.error ? undefined : state.data,
        Math.max(0, Date.now() - state.dataUpdatedAt),
      ),
    refetchOnWindowFocus: 'always',
    select: siteDate,
  });
  useEffect(() => {
    if (!enabled || !day) return;
    if (previous.current && previous.current !== day) void refetch({ cancelRefetch: false });
    previous.current = day;
  }, [day, enabled, refetch]);
}
