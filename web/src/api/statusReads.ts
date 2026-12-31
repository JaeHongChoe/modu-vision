import type { QueryClient } from '@tanstack/react-query';
import type { WithdrawalBook } from '../domain/withdrawal';
import { common, withdrawal } from '../messages';
import type { OperationsStatus } from './generated';
import { ApiError, type Api } from './types';
import { withdrawalBook } from './withdrawalWarnings';

/**
 * 운영 현황의 답을 읽는 한 길. 합격 취소의 경고가 이 답으로 나타나고 없어지므로, 여러 화면과 시계가 겹쳐 물어도 답의
 * 차례가 뒤바뀌지 않고 답을 잃지 않게 한다.
 *
 * 1. 새로 물은 요청은 가고 있던 요청을 기다리지도 거두지도 않는다. 답은 오는 대로 쓴다.
 * 2. 이미 쓴 답보다 먼저 물은 요청만 거둔다. 그 답은 지난 것이므로 늦게 와도 쓰지 않는다.
 * 3. 가고 있는 요청은 넷까지이고, 넷째 자리는 30초의 시계만 쓴다. 답이 2분 안에 오면 시계는 자리를 기다리지 않는다.
 *    자리가 없을 때 물은 것은 하나로 기억했다가 요청 하나가 끝나는 대로 보낸다.
 * 4. 2분 동안 답이 없는 요청은 읽지 못한 것으로 끝낸다.
 */
export const MOST_OPEN = 4;
const MOST_BESIDE_CLOCK = MOST_OPEN - 1;
export const STATUS_READ_LIMIT_MS = 120_000;

type Reading = { turn: number; began: number; stop: AbortController };
type Later = {
  clock: boolean;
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
  if (!reads) {
    reads = { last: 0, sentAt: 0, open: [], later: null, used: null, failed: null };
    projects.set(projectId, reads);
  }
  return reads;
}

export const statusKey = (projectId: string) => ['operations-status', projectId] as const;

/** 운영 현황을 읽는 모든 조회가 쓴다. */
export const statusQuery = (api: Api, projectId: string) => ({
  queryKey: statusKey(projectId),
  queryFn: ({ client }: { client: QueryClient }) => ask(api, client, projectId, false),
});

/** 지금 묻는다. 자리가 없으면 기억해 둔다. 돌려주는 답은 이 물음이나 그 뒤의 물음의 것이다. */
function ask(api: Api, client: QueryClient, projectId: string, clock: boolean) {
  const reads = readsOf(api, projectId);
  if (reads.open.length < (clock ? MOST_OPEN : MOST_BESIDE_CLOCK))
    return send(api, client, projectId, reads);
  if (!reads.later) {
    let resolve!: Later['resolve'], reject!: Later['reject'];
    const promise = new Promise<OperationsStatus>((yes, no) => {
      resolve = yes;
      reject = no;
    });
    reads.later = { clock, promise, resolve, reject };
  }
  reads.later.clock ||= clock;
  return reads.later.promise;
}

function send(api: Api, client: QueryClient, projectId: string, reads: Reads) {
  const later = reads.later;
  reads.later = null;
  const mine: Reading = {
    turn: ++reads.last,
    began: withdrawalBook(api).begin(),
    stop: new AbortController(),
  };
  reads.sentAt = performance.now();
  reads.open.push(mine);
  const answer = read(api, client, projectId, reads, mine);
  // 기억해 둔 물음은 이 요청의 답을 함께 받는다.
  later?.resolve(answer);
  return answer;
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
    if (client.getQueryState(key)) client.setQueryData(key, answer);
    return answer;
  } catch (error) {
    if (reads.used && reads.used.turn > mine.turn) return reads.used.answer;
    if (reads.used?.turn !== mine.turn && !(reads.failed && reads.failed.turn > mine.turn))
      reads.failed = { turn: mine.turn, error };
    // 더 나중 물음을 조회 도구가 기다리고 있으면 그 물음이 스스로 끝난다. 아니면 여기서 읽지 못했다고 적는다.
    const query = client.getQueryCache().find({ queryKey: key, exact: true });
    if (query && (mine.turn === reads.last || query.state.fetchStatus !== 'fetching'))
      query.setState({ status: 'error', error: error as Error, errorUpdatedAt: Date.now() });
    throw error;
  } finally {
    reads.open = reads.open.filter((one) => one !== mine);
    const { later } = reads;
    if (later && !client.getQueryState(key)) {
      reads.later = null;
      later.reject(new ApiError('aborted', common.cancelled));
    } else if (later && reads.open.length < (later.clock ? MOST_OPEN : MOST_BESIDE_CLOCK))
      void send(api, client, projectId, reads).catch(() => undefined);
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
      reject(new ApiError('aborted', common.cancelled));
    });
    api
      .operationsStatus(projectId, stop.signal)
      .then(resolve, reject)
      .finally(() => clearTimeout(timer));
  });
}

/** 가고 있는 요청과 별개로 지금 새로 읽는다. 답과 실패는 조회에 적힌다. `clock`은 30초의 시계가 물을 때이다. */
export async function readStatusNow(
  api: Api,
  client: QueryClient,
  projectId: string,
  clock = false,
) {
  await ask(api, client, projectId, clock).catch(() => undefined);
}
