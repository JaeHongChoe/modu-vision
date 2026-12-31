import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { shownAt } from '../domain/withdrawal';
import {
  MOST_OPEN,
  readStatusNow,
  STATUS_READ_LIMIT_MS,
  statusKey,
  statusQuery,
  statusReads,
} from './statusReads';
import type { OperationsStatus } from './generated';
import type { Api } from './types';
import { withdrawalBook, withWithdrawals } from './withdrawalWarnings';

const COPY = '사본이 남았습니다.';
const warned = { passCopyWarning: COPY } as unknown as OperationsStatus;
const quiet = {} as OperationsStatus;

let stop = () => {};
afterEach(() => {
  stop();
  vi.useRealTimers();
});

/** 답을 손으로 보내는 서버와, 그 답을 보고 있는 화면 하나 */
function desk() {
  const sent: {
    answer: (data: OperationsStatus) => void;
    fail: () => void;
    signal: AbortSignal;
    done: boolean;
  }[] = [];
  const api = withWithdrawals({
    operationsStatus: (_: string, signal: AbortSignal) =>
      new Promise<OperationsStatus>((resolve, reject) => {
        const one = { answer: resolve, fail: () => reject(new Error('실패')), signal, done: false };
        sent.push(one);
      }),
  } as unknown as Api);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const watching = new QueryObserver(client, statusQuery(api, 'p'));
  stop = watching.subscribe(() => {});
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  return {
    sent,
    again: (clock = false) => readStatusNow(api, client, 'p', clock),
    refetch: () => watching.refetch(),
    settle,
    answer: async (at: number, data: OperationsStatus) => {
      sent[at]!.answer(data);
      await settle();
    },
    fail: async (at: number) => {
      sent[at]!.fail();
      await settle();
    },
    /** 아직 거두지 않은 요청의 차례 */
    alive: () => sent.flatMap((one, at) => (one.signal.aborted ? [] : [at])),
    state: () => client.getQueryState<OperationsStatus>(statusKey('p'))!,
    signOut: () => {
      stop();
      client.removeQueries();
    },
    said: () => shownAt(withdrawalBook(api).snapshot(), 'p').sentences,
    last: () => statusReads(api, 'p').last,
  };
}

describe('운영 현황을 읽는 차례', () => {
  it('첫 답이 오기 전에도 새로 물으면 새 요청을 보내고, 앞의 답도 오면 쓴다', async () => {
    const d = desk();
    void d.again();
    await d.settle();
    expect(d.sent).toHaveLength(2);
    expect(d.alive()).toEqual([0, 1]);
    await d.answer(0, warned);
    expect(d.state().data).toEqual(warned);
    expect(d.said()).toEqual([COPY]);
    // 이 요청은 앞의 경고가 도착하기 전에 보냈으므로 경고를 거두지 않는다. 다음 요청이 거둔다.
    await d.answer(1, quiet);
    expect(d.state().data).toEqual(quiet);
    expect(d.said()).toEqual([COPY]);
    void d.again();
    await d.settle();
    await d.answer(2, quiet);
    expect(d.said()).toEqual([]);
  });

  it('나중에 보낸 요청의 답을 쓴 뒤에는 앞의 요청을 거두고, 늦게 온 답은 화면과 경고에 쓰지 않는다', async () => {
    const d = desk();
    void d.again();
    await d.settle();
    await d.answer(1, warned);
    expect(d.alive()).toEqual([1]);
    await d.answer(0, quiet);
    expect(d.state().data).toEqual(warned);
    expect(d.said()).toEqual([COPY]);

    void d.again();
    await d.settle();
    void d.again();
    await d.settle();
    await d.answer(3, quiet);
    await d.answer(2, warned);
    expect(d.state().data).toEqual(quiet);
    expect(d.said()).toEqual([]);
  });

  it('셋째 요청도 앞의 둘을 거두지 않고, 온 답은 모두 차례대로 쓴다', async () => {
    const d = desk();
    void d.again();
    void d.again();
    await d.settle();
    expect(d.alive()).toEqual([0, 1, 2]);
    await d.answer(0, quiet);
    expect(d.said()).toEqual([]);
    await d.answer(1, warned);
    expect(d.said()).toEqual([COPY]);
    expect(d.state().data).toEqual(warned);
    expect(d.alive()).toEqual([0, 1, 2]);
  });

  it('셋이 가고 있으면 넷째 자리는 시계만 쓰고, 자리가 없을 때 물은 것은 하나로 기억했다가 자리가 나면 보낸다', async () => {
    const d = desk();
    for (let n = 0; n < 5; n++) void d.again();
    await d.settle();
    expect(d.sent).toHaveLength(MOST_OPEN - 1);
    void d.again(true);
    await d.settle();
    // 기억해 둔 물음은 시계의 요청이 함께 맡는다.
    expect(d.sent).toHaveLength(MOST_OPEN);
    void d.again();
    void d.again(true);
    await d.settle();
    expect(d.sent).toHaveLength(MOST_OPEN);
    await d.answer(0, quiet);
    expect(d.sent).toHaveLength(MOST_OPEN + 1);
    await d.answer(1, quiet);
    expect(d.sent).toHaveLength(MOST_OPEN + 1);
  });

  it('자리가 없을 때 새로 읽은 조회는 기억해 둔 요청의 답을 받는다', async () => {
    const d = desk();
    await d.answer(0, quiet);
    for (let n = 0; n < 3; n++) void d.again();
    await d.settle();
    const seen = d.refetch();
    await d.settle();
    expect(d.sent).toHaveLength(4);
    await d.answer(3, quiet);
    expect(d.sent).toHaveLength(5);
    await d.answer(4, warned);
    expect((await seen).data).toEqual(warned);
  });

  it('나중 요청이 실패한 뒤 앞의 답이 오면 경고는 남기고 읽지 못했다는 말은 그대로 둔다', async () => {
    const d = desk();
    void d.again();
    await d.settle();
    await d.fail(1);
    expect(d.state().status).toBe('error');
    await d.answer(0, warned);
    expect(d.said()).toEqual([COPY]);
    expect(d.state().status).toBe('error');
    void d.again();
    await d.settle();
    await d.answer(2, quiet);
    expect(d.state().status).toBe('success');
    expect(d.said()).toEqual([]);
  });

  it('로그인이 끝나 조회가 지워진 뒤에 온 앞의 답은 다시 적지 않는다', async () => {
    const d = desk();
    void d.again();
    await d.settle();
    d.signOut();
    await d.answer(0, warned);
    expect(d.state()).toBeUndefined();
  });

  it('나중 답을 써서 거둔 요청은 화면에 오류로 남지 않는다', async () => {
    const d = desk();
    void d.again();
    void d.again();
    await d.settle();
    await d.answer(2, warned);
    expect(d.alive()).toEqual([2]);
    await d.fail(0);
    await d.fail(1);
    expect(d.state()).toMatchObject({ status: 'success', data: warned, error: null });
  });

  it('앞의 요청만 답하지 못하고 나중 요청이 가고 있어도 읽지 못했다고 말하고, 다음 답이 거둔다', async () => {
    const d = desk();
    await d.answer(0, quiet);
    void d.again();
    void d.again();
    await d.settle();
    await d.fail(1);
    expect(d.state()).toMatchObject({ status: 'error', data: quiet });
    await d.answer(2, warned);
    expect(d.state()).toMatchObject({ status: 'success', data: warned, error: null });
  });

  it('답이 없는 요청은 2분 뒤 읽지 못한 것으로 끝나 자리를 내주고, 늦게 온 답은 쓰지 않는다', async () => {
    vi.useFakeTimers();
    const d = desk();
    for (let n = 0; n < 4; n++) void d.again();
    await vi.advanceTimersByTimeAsync(STATUS_READ_LIMIT_MS - 1);
    expect(d.sent).toHaveLength(3);
    expect(d.state().status).toBe('pending');
    await vi.advanceTimersByTimeAsync(1);
    expect(d.sent).toHaveLength(4);
    expect(d.alive()).toEqual([3]);
    expect(d.state().status).toBe('error');
    d.sent[0]!.answer(warned);
    await vi.advanceTimersByTimeAsync(0);
    expect(d.said()).toEqual([]);
    d.sent[3]!.answer(quiet);
    await vi.advanceTimersByTimeAsync(0);
    expect(d.state()).toMatchObject({ status: 'success', data: quiet });
  });

  it.each([5_000, 61_000, 115_000])(
    '답이 모두 %i ms 걸려도 언제 생긴 경고든 30초와 답 한 번 안에 보이고 요청은 넷을 넘지 않는다',
    async (slow) => {
      for (const at of [1_000, 60_500, 137_000]) {
        vi.useFakeTimers();
        const start = performance.now();
        const now = () => performance.now() - start;
        let open = 0;
        let most = 0;
        let sent = 0;
        const api = withWithdrawals({
          operationsStatus: async () => {
            const answer = now() >= at ? warned : quiet;
            most = Math.max(most, ++open);
            sent++;
            await new Promise((done) => setTimeout(done, slow));
            open--;
            return answer;
          },
        } as unknown as Api);
        const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
        const leave = new QueryObserver(client, statusQuery(api, 'p')).subscribe(() => {});
        let shown = Infinity;
        const book = withdrawalBook(api);
        const unread = book.subscribe(() => {
          if (shown === Infinity && shownAt(book.snapshot(), 'p').sentences.length) shown = now();
        });
        const clock = setInterval(() => void readStatusNow(api, client, 'p', true), 30_000);
        await vi.advanceTimersByTimeAsync(300_000);
        clearInterval(clock);
        leave();
        unread();
        expect(shown - at).toBeGreaterThan(0);
        expect(shown - at).toBeLessThanOrEqual(30_000 + slow);
        expect(most).toBe(Math.floor(slow / 30_000) + 1);
        expect(most).toBeLessThanOrEqual(MOST_OPEN);
        expect(sent).toBe(11);
        vi.useRealTimers();
      }
    },
  );
});
