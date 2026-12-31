import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, describe, expect, it } from 'vitest';
import { shownAt } from '../domain/withdrawal';
import { readStatusNow, statusKey, statusQuery, statusReads } from './statusReads';
import type { OperationsStatus } from './generated';
import { ApiError, type Api } from './types';
import { withdrawalBook, withWithdrawals } from './withdrawalWarnings';

const COPY = '사본이 남았습니다.';
const warned = { passCopyWarning: COPY } as unknown as OperationsStatus;
const quiet = {} as OperationsStatus;

let stop = () => {};
afterEach(() => stop());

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
    again: () => readStatusNow(client, 'p'),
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

  it('요청은 둘까지 열고, 셋째는 먼저 보낸 것을 남기고 나중 것을 대신한다', async () => {
    const d = desk();
    for (let n = 0; n < 4; n++) {
      void d.again();
      await d.settle();
    }
    expect(d.last()).toBe(5);
    expect(d.alive()).toEqual([0, 4]);
    // 느린 서버에서 계속 새로 물어도 먼저 보낸 요청의 답이 온다.
    await d.answer(0, warned);
    expect(d.said()).toEqual([COPY]);
    expect(d.state().data).toEqual(warned);
    await d.answer(4, quiet);
    expect(d.state().data).toEqual(quiet);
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

  it('거둔 요청은 화면에 오류로 남지 않는다', async () => {
    const d = desk();
    await d.answer(0, quiet);
    void d.again();
    await d.settle();
    void d.again();
    await d.settle();
    void d.again();
    await d.settle();
    d.sent[2]!.fail();
    await d.settle();
    expect(d.state().error).toBeNull();
    await d.answer(3, warned);
    expect(d.state()).toMatchObject({ status: 'success', data: warned });
    expect(d.state().error).not.toBeInstanceOf(ApiError);
  });
});
