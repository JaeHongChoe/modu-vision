import { preparingRecords, waitForRecords } from './recordPreparation';
import { useEffect, useRef } from 'react';
import { useQuery } from '../../api/cacheWrite';
import { useLocation } from 'react-router-dom';
import { useApi } from '../../api';
import type { QueueItem } from '../../api/projectAccess';

/** 도우미가 오늘에서 열어 달라고 한 질문. 답은 사람이 화면에서 적는다. */
export interface AskedQuestion {
  project: string;
  item: string;
}

/** 이동과 함께 받은 질문. 형식이 다르면 없는 것으로 본다. */
export function askedQuestion(state: unknown): AskedQuestion | null {
  const asked = (state as { question?: Partial<AskedQuestion> } | null)?.question;
  return typeof asked?.project === 'string' &&
    typeof asked.item === 'string' &&
    asked.item.startsWith('expert/')
    ? { project: asked.project, item: asked.item }
    : null;
}

/** 목록이 다른 항목으로 답했으면 그 질문은 이제 없거나 다른 사람이 맡았다. */
export const exactly = (items: readonly QueueItem[], id: string) =>
  items.find((item) => item.id === id && item.kind === 'expert') ?? null;

/**
 * 오늘은 프로젝트마다 전문가 확인을 한 줄로 묶고 첫 질문을 연다. 도우미가 가리킨 질문이 아직 목록에 있으면 그 줄이 그 질문을 열게 한다.
 */
export function useAskedQuestion(listed: boolean) {
  const api = useApi().projectAccess;
  const asked = askedQuestion(useLocation().state);
  const { data, failureReason } = useQuery({
    ...waitForRecords,
    queryKey: ['review-queue', 'question', asked?.project, asked?.item],
    queryFn: async () =>
      exactly(
        (await api!.queue(asked!.project, { summary: true, kind: 'expert', focus: asked!.item }))
          .items,
        asked!.item,
      ),
    enabled: Boolean(api && asked && listed),
    staleTime: 0,
    gcTime: 0,
    refetchInterval: 30_000,
  });
  return {
    asked: asked && data ? { project: asked.project, item: data } : null,
    preparing: preparingRecords(failureReason),
    failureReason,
  };
}

/** 가리킨 줄이 나오면 한 번만 그 줄로 옮긴다. 목록을 다시 읽어도 초점을 빼앗지 않는다. */
export function useArrival(ready: boolean) {
  const row = useRef<HTMLLIElement>(null);
  const arrived = useRef(false);
  useEffect(() => {
    if (!ready || arrived.current || !row.current) return;
    arrived.current = true;
    row.current.scrollIntoView({ block: 'center' });
    row.current.focus({ preventScroll: true });
  }, [ready]);
  return row;
}
