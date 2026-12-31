import type { QueryClient } from '@tanstack/react-query';
import type { WithdrawalBook } from '../domain/withdrawal';
import { common } from '../messages';
import type { OperationsStatus } from './generated';
import { ApiError, type Api } from './types';
import { withdrawalBook } from './withdrawalWarnings';

/**
 * 운영 현황의 답을 읽는 한 길. 합격 취소의 경고가 이 답으로 나타나고 없어지므로, 여러 화면과 시계가 겹쳐 물어도 답의
 * 차례가 뒤바뀌지 않게 한다.
 *
 * 1. 새로 물은 요청은 가고 있던 요청을 기다리지 않는다. 앞의 요청도 답이 오면 쓴다.
 * 2. 나중에 보낸 요청의 답을 썼으면 그 앞의 요청은 거둔다. 늦게 온 앞의 답은 쓰지 않는다.
 * 3. 가고 있는 요청은 둘까지이다. 셋째를 보낼 때는 둘 가운데 나중 것을 거둔다. 먼저 것을 거두면 서버가 느릴 때 어느
 *    답도 오지 못한다.
 */
type Reading = { turn: number; stop: AbortController };
interface Reads {
  /** 마지막으로 보낸 요청의 차례. 0이면 보낸 적이 없다. */
  last: number;
  /** 그 요청을 보낸 때 (performance.now) */
  sentAt: number;
  open: Reading[];
}
const MOST_OPEN = 2;
/** 같은 경고를 적는 Api는 읽는 차례도 하나이다. */
const byBook = new WeakMap<WithdrawalBook, Map<string, Reads>>();

export function statusReads(api: Api, projectId: string): Readonly<Reads> {
  return readsOf(api, projectId);
}
function readsOf(api: Api, projectId: string): Reads {
  const book = withdrawalBook(api);
  let projects = byBook.get(book);
  if (!projects) byBook.set(book, (projects = new Map()));
  let reads = projects.get(projectId);
  if (!reads) projects.set(projectId, (reads = { last: 0, sentAt: 0, open: [] }));
  return reads;
}

export const statusKey = (projectId: string) => ['operations-status', projectId] as const;

/** 운영 현황을 읽는 모든 조회가 쓴다. */
export const statusQuery = (api: Api, projectId: string) => ({
  queryKey: statusKey(projectId),
  queryFn: ({ client }: { client: QueryClient }) => read(api, client, projectId),
});

async function read(api: Api, client: QueryClient, projectId: string): Promise<OperationsStatus> {
  const reads = readsOf(api, projectId);
  if (reads.open.length >= MOST_OPEN) reads.open.pop()!.stop.abort();
  const mine: Reading = { turn: ++reads.last, stop: new AbortController() };
  reads.sentAt = performance.now();
  reads.open.push(mine);
  try {
    const answer = await api.operationsStatus(projectId, mine.stop.signal);
    if (mine.stop.signal.aborted) throw new ApiError('aborted', common.cancelled);
    for (const older of reads.open) if (older.turn < mine.turn) older.stop.abort();
    reads.open = reads.open.filter((one) => one.turn >= mine.turn);
    // 조회 도구는 마지막 요청의 답만 받는다. 앞의 요청의 답은 여기서 적는다. 그사이 나중 요청이 실패했으면 그 실패를
    // 남기고, 로그인이 끝나 조회가 지워졌으면 다시 만들지 않는다.
    const key = statusKey(projectId);
    const now = client.getQueryState(key);
    if (mine.turn !== reads.last && now && now.status !== 'error') client.setQueryData(key, answer);
    return answer;
  } finally {
    reads.open = reads.open.filter((one) => one !== mine);
  }
}

/** 가고 있는 요청과 별개로 지금 새로 읽는다. 첫 답이 오기 전에는 조회 도구가 가고 있던 요청에 합치므로 먼저 놓는다. */
export async function readStatusNow(client: QueryClient, projectId: string) {
  const which = { queryKey: statusKey(projectId), exact: true };
  await client.cancelQueries(which);
  await client.refetchQueries(which);
}
