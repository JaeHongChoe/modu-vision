import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { shownAt } from '../domain/withdrawal';
import {
  leaveStatus,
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
    api,
    client,
    again: () => readStatusNow(api, client, 'p'),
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

  it('요청은 둘까지 열고, 자리가 없을 때 물은 것은 하나로 기억했다가 자리가 나면 보내며, 온 답은 모두 쓴다', async () => {
    const d = desk();
    for (let n = 0; n < 5; n++) void d.again();
    await d.settle();
    expect(d.sent).toHaveLength(MOST_OPEN);
    expect(MOST_OPEN).toBe(2);
    await d.answer(0, quiet);
    expect(d.sent).toHaveLength(3);
    await d.answer(1, warned);
    expect(d.said()).toEqual([COPY]);
    expect(d.state().data).toEqual(warned);
    expect(d.sent).toHaveLength(3);
    expect(d.alive()).toEqual([0, 1, 2]);
  });

  it('자리가 없을 때 새로 읽은 조회는 기억해 둔 요청의 답을 받는다', async () => {
    const d = desk();
    await d.answer(0, quiet);
    void d.again();
    void d.again();
    await d.settle();
    const seen = d.refetch();
    await d.settle();
    expect(d.sent).toHaveLength(3);
    await d.answer(2, quiet);
    expect(d.sent).toHaveLength(4);
    await d.answer(3, warned);
    expect((await seen).data).toEqual(warned);
  });

  it('두 자리는 모든 프로젝트가 함께 쓰고, 먼저 물은 프로젝트부터 보낸다', async () => {
    const d = desk();
    void d.again();
    await d.settle();
    const other = new QueryObserver(d.client, statusQuery(d.api, 'q'));
    const leave = other.subscribe(() => {});
    void d.again();
    await d.settle();
    expect(d.sent).toHaveLength(2);
    await d.answer(0, quiet);
    expect(d.sent).toHaveLength(3);
    expect([statusReads(d.api, 'p').open.length, statusReads(d.api, 'q').open.length]).toEqual([
      1, 1,
    ]);
    await d.answer(2, warned);
    expect(other.getCurrentResult().data).toEqual(warned);
    expect(statusReads(d.api, 'p').open).toHaveLength(2);
    leave();
  });

  it('떠난 프로젝트의 요청과 기억해 둔 물음은 끝나고, 새로 연 프로젝트가 바로 묻는다', async () => {
    const d = desk();
    void d.again();
    void d.again();
    await d.settle();
    // 아직 보고 있으면 끝내지 않는다.
    leaveStatus(d.api, d.client, 'p');
    expect(d.alive()).toEqual([0, 1]);
    const other = new QueryObserver(d.client, statusQuery(d.api, 'q'));
    const leave = other.subscribe(() => {});
    stop();
    leaveStatus(d.api, d.client, 'p');
    await d.settle();
    expect(d.alive()).toEqual([2]);
    expect(statusReads(d.api, 'q').open).toHaveLength(1);
    expect(d.state().status).toBe('pending');
    expect(d.state().fetchStatus).toBe('idle');
    // 다시 열면 새로 묻는다.
    stop = new QueryObserver(d.client, statusQuery(d.api, 'p')).subscribe(() => {});
    await d.settle();
    expect(d.sent).toHaveLength(4);
    await d.answer(3, warned);
    expect(d.state()).toMatchObject({ status: 'success', data: warned });
    leave();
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
    await d.settle();
    await d.answer(1, warned);
    expect(d.alive()).toEqual([1]);
    await d.fail(0);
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
    void d.again();
    void d.again();
    await vi.advanceTimersByTimeAsync(STATUS_READ_LIMIT_MS - 1);
    expect(d.sent).toHaveLength(2);
    expect(d.state().status).toBe('pending');
    await vi.advanceTimersByTimeAsync(1);
    expect(d.sent).toHaveLength(3);
    expect(d.alive()).toEqual([2]);
    expect(d.state().status).toBe('error');
    d.sent[0]!.answer(warned);
    await vi.advanceTimersByTimeAsync(0);
    expect(d.said()).toEqual([]);
    d.sent[2]!.answer(quiet);
    await vi.advanceTimersByTimeAsync(0);
    expect(d.state()).toMatchObject({ status: 'success', data: quiet });
  });

  /** 화면의 시계와 같은 규칙으로 5분 동안 묻는다. `pages`는 화면이 따로 묻는 때이다. */
  async function minutes(slow: number, at: number, pages: number[] = []) {
    vi.useFakeTimers();
    const start = performance.now();
    const now = () => performance.now() - start;
    let [open, most] = [0, 0];
    const sent: number[] = [];
    const api = withWithdrawals({
      operationsStatus: async () => {
        const answer = now() >= at ? warned : quiet;
        most = Math.max(most, ++open);
        sent.push(now());
        await new Promise((done) => setTimeout(done, slow));
        open--;
        return answer;
      },
    } as unknown as Api);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const leave = new QueryObserver(client, statusQuery(api, 'p')).subscribe(() => {});
    const book = withdrawalBook(api);
    let shown = Infinity;
    const unread = book.subscribe(() => {
      if (shown === Infinity && shownAt(book.snapshot(), 'p').sentences.length) shown = now();
    });
    const again = () => void readStatusNow(api, client, 'p');
    let clock: ReturnType<typeof setTimeout>;
    const tick = () => {
      const left = statusReads(api, 'p').sentAt + 30_000 - performance.now();
      if (left <= 0) again();
      clock = setTimeout(tick, left > 0 ? left : 30_000);
    };
    clock = setTimeout(tick, 30_000);
    for (const when of pages) setTimeout(again, when);
    await vi.advanceTimersByTimeAsync(at + 300_000);
    clearTimeout(clock);
    leave();
    unread();
    vi.useRealTimers();
    return { late: shown - at, most, sent };
  }
  const bound = (slow: number) => Math.max(30_000, slow) + slow;

  it.each([5_000, 61_000, 115_000])(
    '답이 모두 %i ms 걸려도 언제 생긴 경고든 정한 시간 안에 보이고 요청은 둘을 넘지 않는다',
    async (slow) => {
      for (const at of [1_000, 60_500, 137_000]) {
        const { late, most } = await minutes(slow, at);
        expect(late).toBeGreaterThan(0);
        expect(late).toBeLessThanOrEqual(bound(slow));
        expect(most).toBe(slow > 30_000 ? 2 : 1);
      }
    },
  );

  it('화면이 아무 때나 겹쳐 물어도 시계와 화면이 서로를 끝없이 기다리지 않는다', async () => {
    // 되풀이할 수 있는 차례 60가지. 화면은 5분 동안 스무 번까지 몰아서 묻는다.
    let seed = 20261231;
    const dice = (most: number) => {
      seed = (seed * 1103515245 + 12345) % 2 ** 31;
      return seed % most;
    };
    for (let n = 0; n < 60; n++) {
      const slow = 1_000 + dice(118_000);
      const at = 1 + dice(200_000);
      const from = dice(200_000);
      const pages = Array.from({ length: dice(21) }, () => from + dice(1 + dice(100_000)));
      const { late, most, sent } = await minutes(slow, at, pages);
      const what = JSON.stringify({ slow, at, pages });
      expect(late, what).toBeLessThanOrEqual(bound(slow));
      expect(most, what).toBeLessThanOrEqual(MOST_OPEN);
      const gaps = sent.slice(1).map((one, i) => one - sent[i]!);
      expect(Math.max(...gaps), what).toBeLessThanOrEqual(Math.max(30_000, slow));
    }
  });
});
