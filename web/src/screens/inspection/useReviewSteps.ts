import { useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useApi, type InspectionRow } from '../../api';
import { decisionWord, saidDecision } from '../../domain/inspection';
import {
  awaitingList,
  decidedHere,
  noneDecided,
  settledOrder,
  verdictToTakeBack,
  type Step,
} from '../../domain/reviewSteps';
import { reviewFlow as RF } from '../../messages.review';
import type { LastDecision } from './useDecisions';

/** 되돌리기 단추의 누름: 두 번 누르기의 둘째 클릭과 누르고 있는 Enter는 새 누름이 아니다. */
export const onePress = (act: () => void) => ({
  onClick: (e: MouseEvent) => {
    if (e.detail <= 1) act();
  },
  onKeyDown: (e: KeyboardEvent) => {
    if (e.repeat && e.key === 'Enter') e.preventDefault();
  },
});

/** 한 번 더 누르라는 안내나 되돌리기 단추가 옆 칸의 아래로 밀려 있으면 나타날 때 한 번 보이는 곳까지 올린다. */
export const intoView = (note: HTMLElement | null) => note?.scrollIntoView({ block: 'nearest' });

/**
 * 한 장씩 확인에서 열린 사진과 이 창에서 판정한 순서 (domain/reviewSteps.ts의 규칙을 화면에 잇는다).
 * rows는 화면이 쓰는 목록이다: 기록 중인 사진은 답이 온 뒤의 자리에 있고, 이 창에서 판정하거나 되돌린 사진이 목록을 다시
 * 읽어 빠졌으면 연 동안만 맨 앞에 둔다. 목록에 없다는 이유로 다른 사진이 대신 열리지 않는다.
 */
export function useReviewSteps({
  projectId,
  runId,
  sorting,
  startId,
  loaded,
  prepended,
  rank,
  claimed,
  visited,
  saved,
  latest,
}: {
  projectId: string;
  runId: string;
  sorting: boolean;
  startId: number;
  loaded: InspectionRow[];
  prepended: boolean;
  rank?: (row: InspectionRow) => number | null;
  claimed: ReadonlySet<number>;
  visited: ReadonlySet<number>;
  saved: ReadonlyMap<number, InspectionRow>;
  /** 마지막으로 기록한 확정 */
  latest: LastDecision | null;
}) {
  const api = useApi();
  const [opened, show] = useState<Step>({ open: startId, from: null });
  const [before, setBefore] = useState(noneDecided);
  const here = decidedHere(before, claimed, saved);
  if (here !== before) setBefore(here);

  const { open } = opened;
  const apart = here.ever.has(open) && !loaded.some((r) => r.id === open);
  const read = useQuery({
    enabled: apart,
    queryKey: ['inspectionRows', projectId, runId, 'claimed', open],
    queryFn: () => api.listInspectionRows(projectId, runId, { after: open - 1, limit: 1 }),
  });
  /** 되돌리는 사이에 읽은 것이 없어도 마지막으로 안 행을 보인다 */
  const known = useRef<InspectionRow | null>(null);
  const stored = saved.get(open);
  const fetched = read.data?.items.find((r) => r.id === open);
  if (apart) {
    const newest =
      fetched && (!stored || fetched.decisionRevision >= stored.decisionRevision)
        ? fetched
        : stored;
    if (newest) known.current = newest;
  }
  const extra = apart && known.current?.id === open ? known.current : null;

  const rows = useMemo(() => {
    const list = settledOrder(
      loaded,
      (r) => awaitingList(r, visited, saved),
      rank,
      prepended ? 1 : 0,
    );
    return extra ? [extra, ...list] : [...list];
  }, [loaded, visited, saved, rank, prepended, extra]);

  // 기록 번호가 같으면 다시 읽은 행이 새롭다: 다른 사람의 동의가 이어졌으면 되돌리기가 남기는 기록이 달라져 있다.
  const listed = loaded.find((r) => r.id === open) ?? extra;
  const now =
    stored && listed && listed.decisionRevision >= stored.decisionRevision ? listed : stored;
  const own: LastDecision | null =
    stored && now && now.decision !== null && !now.needsReview
      ? {
          rowId: open,
          label: now.closureReason
            ? RF.closure.label
            : decisionWord(saidDecision(now) ?? now.decision, sorting),
          row: now,
        }
      : null;
  return {
    /** 열린 사진과, 되짚어 보기를 시작한 사진 */
    opened,
    show,
    rows,
    /** 맨 앞 사진이 목록 순서에 들지 않는다 */
    prepended: prepended || extra !== null,
    /** 이 창에서 판정한 사진 (누른 순서) */
    decided: here.order,
    recorded: verdictToTakeBack(open, here.order, own, latest),
  };
}
