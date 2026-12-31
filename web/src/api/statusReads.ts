import type { QueryClient } from '@tanstack/react-query';
import type { WithdrawalBook } from '../domain/withdrawal';
import { common, withdrawal } from '../messages';
import { beginRequest, storeFailure, storeRead } from './cacheWrite';
import type { OperationsStatus } from './generated';
import { ApiError, type Api } from './types';
import { withdrawalBook } from './withdrawalWarnings';

/**
 * 운영 현황의 답을 읽는 한 길. 합격 취소의 경고가 이 답으로 나타나고 없어지므로, 여러 화면과 시계가 겹쳐 물어도 답의
 * 차례가 뒤바뀌지 않고 답을 잃지 않게 한다.
 *
 * 1. 새로 물은 요청은 가고 있던 요청을 기다리지도 거두지도 않는다. 답은 오는 대로 쓴다.
 * 2. 이미 쓴 답보다 먼저 물은 요청만 거둔다. 그 답은 지난 것이므로 늦게 와도 쓰지 않는다.
 * 3. 가고 있는 요청은 한 창에서 프로젝트와 화면을 모두 합해 둘까지이다. 브라우저는 서버 하나에 연결을 여섯까지만 여므로
 *    (HTTP/1.1) 느린 조회가 사진과 목록과 확정의 연결을 차지하지 않게 한다. 자리가 없을 때 물은 것은 프로젝트마다 하나로
 *    기억했다가 물은 차례대로, 요청 하나가 끝나는 대로 보낸다.
 * 4. 2분 동안 답이 없는 요청은 읽지 못한 것으로 끝낸다.
 * 5. 보는 화면이 없어진 프로젝트의 요청은 끝낸다. 새로 연 프로젝트가 그 답을 기다리지 않는다.
 *
 * 그래서 보고 있는 동안 생긴 경고는 (30초와 답 한 번 가운데 긴 것) + 답 한 번 안에 보인다.
 */
export const MOST_OPEN = 2;
export const STATUS_READ_LIMIT_MS = 120_000;

type Reading = {
  turn: number;
  since: number;
  began: number;
  stop: AbortController;
  left?: boolean;
};
type Later = {
  promise: Promise<OperationsStatus>;
  resolve: (answer: OperationsStatus | Promise<OperationsStatus>) => void;
  reject: (error: unknown) => void;
};
interface Reads {
  /** 마지막으로 보낸 요청의 차례. 0이면 보낸 적이 없다. */
  last: number;
  /** 그 요청을 보낸 때 (performance.now) */
  sentAt: number;
  open: Reading[];
  /** 자리가 나면 보낼 것 */
  later: Later | null;
  /** 마지막으로 쓴 답과 그 차례 */
  used: { turn: number; answer: OperationsStatus } | null;
  /** 쓴 답보다 나중에 물었으나 읽지 못한 마지막 요청 */
  failed: { turn: number; error: unknown } | null;
}
/** 한 창의 조회. 같은 경고를 적는 Api는 읽는 차례와 자리도 하나이다. */
interface Desk {
  projects: Map<string, Reads>;
  /** 자리를 기다리는 물음을 물은 차례대로 보내는 일 */
  line: { reads: Reads; seen: () => boolean; send: () => void; drop: () => void }[];
}
const byBook = new WeakMap<WithdrawalBook, Desk>();

export function statusReads(api: Api, projectId: string): Readonly<Reads> {
  return readsOf(api, projectId);
}
function deskOf(api: Api): Desk {
  const book = withdrawalBook(api);
  let desk = byBook.get(book);
  if (!desk) byBook.set(book, (desk = { projects: new Map(), line: [] }));
  return desk;
}
function readsOf(api: Api, projectId: string): Reads {
  const { projects } = deskOf(api);
  let reads = projects.get(projectId);
  if (!reads) {
    reads = { last: 0, sentAt: 0, open: [], later: null, used: null, failed: null };
    projects.set(projectId, reads);
  }
  return reads;
}
const free = (desk: Desk) =>
  [...desk.projects.values()].reduce((n, { open }) => n + open.length, 0) < MOST_OPEN;

/** 자리가 나는 대로 기억해 둔 물음을 보낸다. 보는 화면이 없는 프로젝트의 것은 버린다. */
function next(desk: Desk) {
  while (desk.line.length && free(desk)) {
    const one = desk.line.shift()!;
    if (one.seen()) one.send();
    else one.drop();
  }
}

export const statusKey = (projectId: string) => ['operations-status', projectId] as const;

/** 운영 현황을 읽는 모든 조회가 쓴다. */
export const statusQuery = (api: Api, projectId: string) => ({
  queryKey: statusKey(projectId),
  queryFn: ({ client }: { client: QueryClient }) => ask(api, client, projectId),
});

const watched = (client: QueryClient, projectId: string) =>
  (client
    .getQueryCache()
    .find({ queryKey: statusKey(projectId), exact: true })
    ?.getObserversCount() ?? 0) > 0;
const cancelled = () => new ApiError('aborted', common.cancelled);

/** 지금 묻는다. 자리가 없으면 기억해 둔다. 돌려주는 답은 이 물음이나 그 뒤의 물음의 것이다. */
function ask(api: Api, client: QueryClient, projectId: string) {
  const desk = deskOf(api);
  const reads = readsOf(api, projectId);
  if (reads.later) return reads.later.promise;
  if (free(desk)) return send(api, client, projectId, reads);
  let resolve!: Later['resolve'], reject!: Later['reject'];
  const promise = new Promise<OperationsStatus>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  reads.later = { promise, resolve, reject };
  desk.line.push({
    reads,
    seen: () => watched(client, projectId),
    send: () => {
      reads.later = null;
      resolve(send(api, client, projectId, reads));
    },
    drop: () => {
      reads.later = null;
      reject(cancelled());
    },
  });
  return promise;
}

function send(api: Api, client: QueryClient, projectId: string, reads: Reads) {
  const mine: Reading = {
    turn: ++reads.last,
    since: beginRequest(),
    began: withdrawalBook(api).begin(),
    stop: new AbortController(),
  };
  reads.sentAt = performance.now();
  reads.open.push(mine);
  return read(api, client, projectId, reads, mine);
}

async function read(
  api: Api,
  client: QueryClient,
  projectId: string,
  reads: Reads,
  mine: Reading,
): Promise<OperationsStatus> {
  const key = statusKey(projectId);
  try {
    const answer = await answered(api, projectId, mine.stop);
    if (reads.used && reads.used.turn > mine.turn) return reads.used.answer;
    reads.used = { turn: mine.turn, answer };
    const older = reads.open.filter((one) => one.turn < mine.turn);
    reads.open = reads.open.filter((one) => one.turn > mine.turn);
    for (const one of older) one.stop.abort();
    // 나중에 물은 것을 읽지 못했으면 그 말을 남긴다. 이 답의 경고는 이미 적혔다.
    if (reads.failed && reads.failed.turn > mine.turn) throw reads.failed.error;
    reads.failed = null;
    // 로그인이 끝나 조회가 지워졌으면 다시 만들지 않는다.
    if (client.getQueryState(key)) storeRead(client, key, mine.since, () => answer);
    return answer;
  } catch (error) {
    if (mine.left) throw error;
    if (reads.used && reads.used.turn > mine.turn) return reads.used.answer;
    if (reads.used?.turn !== mine.turn && !(reads.failed && reads.failed.turn > mine.turn))
      reads.failed = { turn: mine.turn, error };
    // 더 나중 물음을 조회 도구가 기다리고 있으면 그 물음이 스스로 끝난다. 아니면 여기서 읽지 못했다고 적는다.
    const query = client.getQueryCache().find({ queryKey: key, exact: true });
    if (query && (mine.turn === reads.last || query.state.fetchStatus !== 'fetching'))
      storeFailure(query, error as Error);
    throw error;
  } finally {
    reads.open = reads.open.filter((one) => one !== mine);
    next(deskOf(api));
  }
}

/** 답, 거둠, 시간의 끝 가운데 먼저 온 것. 끝난 요청은 자리를 차지하지 않는다. */
function answered(api: Api, projectId: string, stop: AbortController) {
  return new Promise<OperationsStatus>((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(new ApiError('timeout', withdrawal.readFailed));
      stop.abort();
    }, STATUS_READ_LIMIT_MS);
    stop.signal.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(cancelled());
    });
    api
      .operationsStatus(projectId, stop.signal)
      .then(resolve, reject)
      .finally(() => clearTimeout(timer));
  });
}

/** 가고 있는 요청과 별개로 지금 새로 읽는다. 답과 실패는 조회에 적힌다. */
export async function readStatusNow(api: Api, client: QueryClient, projectId: string) {
  await ask(api, client, projectId).catch(() => undefined);
}

/** 프로젝트의 화면을 떠났다. 보는 곳이 없으면 가고 있는 요청과 기억해 둔 물음을 끝내고 자리를 내준다. */
export function leaveStatus(api: Api, client: QueryClient, projectId: string) {
  if (watched(client, projectId)) return;
  const desk = deskOf(api);
  const reads = readsOf(api, projectId);
  const waiting = desk.line.filter((one) => one.reads === reads);
  desk.line = desk.line.filter((one) => one.reads !== reads);
  for (const one of waiting) one.drop();
  for (const one of reads.open) {
    one.left = true;
    one.stop.abort();
  }
  // 조회는 묻기 전의 상태로 돌아가고 실패로 남지 않는다.
  void client.cancelQueries({ queryKey: statusKey(projectId), exact: true });
}
