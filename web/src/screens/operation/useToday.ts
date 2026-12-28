import { useOperationDay } from '../../api/operationDay';
import { useQuery } from '@tanstack/react-query';
import { ApiError, useApi, type Decision } from '../../api';
import { countableToday, todayCounts, type TodayCounts } from '../../domain/operationToday';

/** 한 번에 읽는 결정 기록 수 (서버 상한)와 오늘 세는 쪽 수의 상한 */
const PAGE = 1000;
const MAX_PAGES = 10;

export interface TodayState {
  counts: TodayCounts;
  /** 상한까지 읽고도 기록이 더 있다 (그 뒤는 세지 않았다) */
  capped: boolean;
  excluded: boolean;
  /** 센 기록 수 (상한에 걸렸을 때 화면이 말한다) */
  read: number;
  day: string;
  timeZone: string;
  legacy: boolean;
}

/**
 * 오늘(서버 시간대 0시부터)의 결정 기록을 읽어 센다. 서버가 결정 기록을 주지 않으면 읽지 않는다.
 * 같은 결정 기록 캐시(`decisions`)를 쓰므로 재검 확정 뒤 다시 읽힌다.
 */
export function useToday(projectId: string, active = true) {
  const site = useApi().site;
  const calendar = useOperationDay(projectId, active);
  const clock = calendar.data;
  const result = useQuery({
    queryKey: ['decisions', projectId, 'today', clock?.start, clock?.end, clock?.timeZone],
    enabled: Boolean(site && active && clock && !calendar.error),
    refetchInterval: 30_000,
    queryFn: async (): Promise<TodayState> => {
      const api = site as NonNullable<typeof site>;
      const { start, end, day, timeZone, legacy } = clock!;
      try {
        // 새 서버는 오늘 전체를 한 번에 센다. 불완전하거나 실패한 집계를 0으로 바꾸지 않는다.
        const { passed, failed, lastByWatch, ...counts } = await api.decisionSummary(projectId, {
          start,
          end,
        });
        return {
          counts: {
            ...counts,
            pass: passed,
            fail: failed,
            lastByRun: new Map(Object.entries(lastByWatch)),
          },
          day,
          timeZone,
          legacy,
          capped: false,
          excluded: false,
          read: counts.inspected + counts.trial,
        };
      } catch (error) {
        // 집계 경로가 없는 이전 서버에서만 기존 쪽별 조회와 하한 표시를 사용한다.
        if (!(error instanceof ApiError && error.code === 'http-404')) throw error;
      }
      const items: Decision[] = [];
      let after: string | undefined;
      const lower = Date.parse(start),
        upper = Date.parse(end);
      let read = 0;
      for (let i = 0; i < MAX_PAGES; i += 1) {
        const page = await api.listDecisions(projectId, {
          start,
          end,
          limit: PAGE,
          ...(after ? { after } : {}),
        });
        read += page.items.length;
        items.push(...page.items.filter((item) => countableToday(item, lower, upper)));
        after = page.nextCursor ?? undefined;
        if (!after) break;
      }
      return {
        counts: todayCounts(items),
        capped: !!after,
        read,
        excluded: items.length !== read,
        day,
        timeZone,
        legacy,
      };
    },
  });
  if (!clock || calendar.error)
    return {
      data: undefined,
      isLoading: calendar.isLoading,
      isError: calendar.isError,
      error: calendar.error,
      refetch: calendar.refetch,
    };
  return result;
}

export type TodayQuery = ReturnType<typeof useToday>;
