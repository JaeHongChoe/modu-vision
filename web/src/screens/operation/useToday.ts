import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ApiError, useApi, type Decision } from '../../api';
import {
  countableToday,
  startOfToday,
  nextMidnight,
  todayCounts,
  type TodayCounts,
} from '../../domain/operationToday';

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
  start: string;
}

/**
 * 오늘(이 컴퓨터 시간대 0시부터)의 결정 기록을 읽어 센다. 서버가 결정 기록을 주지 않으면 읽지 않는다.
 * 같은 결정 기록 캐시(`decisions`)를 쓰므로 재검 확정 뒤 다시 읽힌다.
 */
export function useToday(projectId: string, active = true) {
  const site = useApi().site;
  const [start, setStart] = useState(() => startOfToday());
  const end = nextMidnight(start);
  useEffect(() => {
    const update = () => setStart(startOfToday());
    const timer = window.setTimeout(update, Math.max(0, Date.parse(end) - Date.now()) + 1);
    document.addEventListener('visibilitychange', update);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', update);
    };
  }, [end]);
  return useQuery({
    queryKey: ['decisions', projectId, 'today', start, end],
    enabled: Boolean(site && active),
    refetchInterval: 30_000,
    queryFn: async (): Promise<TodayState> => {
      const api = site as NonNullable<typeof site>;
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
          start,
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
        start,
      };
    },
  });
}

export type TodayQuery = ReturnType<typeof useToday>;
