import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { inspectionStartError, keys, reevaluationError } from './hooks';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from './types';
import { REREAD_LIMIT_MS } from '../domain/within';
import { creationRequests } from './useOnePress';

afterEach(() => {
  vi.useRealTimers();
});

it('응답을 네 번 잃어도 다시 누를 때까지 같은 번호를 보관한다', async () => {
  vi.useFakeTimers();
  const send = creationRequests();
  const sent: string[] = [];
  const submit = async (key: string) => {
    sent.push(key);
    if (sent.length <= 4) throw new ApiError('http-503', '');
    return key;
  };
  const invoke = () => send('검사가', '/start', { name: '첫 검사' }, submit);
  const failure = expect(invoke()).rejects.toMatchObject({ code: 'outcome_unknown' });
  await vi.advanceTimersByTimeAsync(10000);
  await failure;
  expect(sent).toHaveLength(4);
  expect(await invoke()).toBe(sent[0]);
  expect(new Set(sent).size).toBe(1);
  expect(await invoke()).not.toBe(sent[0]);
});

it('다시 보낸 요청이 답 없이 붙잡히면 정한 시간 뒤에 답을 잃은 것으로 보고, 같은 번호로 다시 누를 수 있다', async () => {
  vi.useFakeTimers();
  const send = creationRequests();
  const sent: string[] = [];
  const submit = (key: string) => {
    sent.push(key);
    if (sent.length === 1) return Promise.reject(new ApiError('unreachable', ''));
    if (sent.length <= 4) return new Promise<string>(() => undefined);
    return Promise.resolve(key);
  };
  const invoke = () => send('검사가', '/start', { name: '붙잡힘' }, submit);
  let code = '';
  void invoke().catch((error: ApiError) => (code = error.code));
  // 화면이 스스로 다시 보낸 것이 붙잡히면 그 한도에서 끝낸다. 더 보내며 기다리게 하지 않는다.
  await vi.advanceTimersByTimeAsync(1000 + REREAD_LIMIT_MS - 1);
  expect([sent.length, code]).toEqual([2, '']);
  await vi.advanceTimersByTimeAsync(1);
  expect(code).toBe('outcome_unknown');
  // 사람이 다시 누른 것도 첫 요청이 아니다. 같은 한도에서 다시 확인하지 못했다고 말한다.
  for (const n of [3, 4]) {
    code = '';
    void invoke().catch((error: ApiError) => (code = error.code));
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
    expect([sent.length, code]).toEqual([n, '']);
    await vi.advanceTimersByTimeAsync(1);
    expect([sent.length, code]).toEqual([n, 'outcome_unknown']);
  }
  expect(await invoke()).toBe(sent[0]);
  expect(new Set(sent).size).toBe(1);
});

it('처음 보낸 요청은 오래 걸려도 끊지 않는다', async () => {
  vi.useFakeTimers();
  const submit = vi.fn(
    (key: string) => new Promise<string>((done) => setTimeout(() => done(key), 60_000)),
  );
  const answer = creationRequests()('검사가', '/start', {}, submit);
  await vi.advanceTimersByTimeAsync(60_000);
  expect(await answer).toBe(submit.mock.calls[0]![0]);
  expect(submit).toHaveBeenCalledTimes(1);
});

it('명시적인 거절은 반복하지 않고 다음 작업에는 새 번호를 쓴다', async () => {
  const send = creationRequests();
  const refused = vi.fn(async (key: string) => {
    throw new ApiError('invalid_request', key);
  });
  await expect(send('검사가', '/start', {}, refused)).rejects.toMatchObject({
    code: 'invalid_request',
  });
  expect(refused).toHaveBeenCalledTimes(1);
  expect(await send('검사가', '/start', {}, async (key) => key)).not.toBe(
    refused.mock.calls[0]?.[0],
  );
});

it('SV22 초안의 재전송만 거절되면 먼저 읽고 직접 다시 누를 때도 같은 번호를 보낸다', async () => {
  vi.useFakeTimers();
  const send = creationRequests();
  const keys: string[] = [];
  const read = vi.fn(async () => undefined);
  const create = () =>
    send(
      '초안 만들기가',
      '/label-drafts/similar',
      {},
      async (key) => {
        keys.push(key);
        if (keys.length === 1) throw new ApiError('unreachable', '');
        if (keys.length <= 3) throw new ApiError('disk_nearly_full', '공간 부족');
        return 'draft';
      },
      read,
    );
  const unknown = {
    code: 'outcome_unknown',
    message: expect.stringMatching(/공간 부족.*확인하지 못했습니다/),
  };
  const first = expect(create()).rejects.toMatchObject(unknown);
  await vi.advanceTimersByTimeAsync(1000);
  await first;
  await expect(create()).rejects.toMatchObject(unknown);
  expect(read.mock.calls).toEqual([[keys[0]], [keys[0]]]);
  expect(await create()).toBe('draft');
  expect(new Set(keys).size).toBe(1);
  await create();
  expect(keys[4]).not.toBe(keys[0]);
});

it('SV22 번호로 접수 내역을 읽으면 그 답으로 끝내고 다음 검사에 새 번호를 준다', async () => {
  vi.useFakeTimers();
  const send = creationRequests();
  const submit = vi.fn(async (key: string) => {
    throw new ApiError('refused', key);
  });
  submit.mockRejectedValueOnce(new ApiError('unreachable', ''));
  const read = vi.fn(async (key: string) => key);
  const first = send<string>('검사가', '/upload', {}, submit, read);
  await vi.advanceTimersByTimeAsync(1000);
  const stored = await first;
  expect(read.mock.calls).toEqual([[submit.mock.calls[0]![0]]]);
  expect(stored).toBe(submit.mock.calls[1]![0]);
  expect(await send('검사가', '/upload', {}, async (key) => key)).not.toBe(stored);
});

it.each(['inspection_policy_changed', 'model_not_designated', 'normal_label_changed'])(
  'SV28 첫 답을 잃고 %s로 거절되면 미확인으로 두고 표시 중인 기준을 다시 읽는다',
  async (code) => {
    vi.useFakeTimers();
    const qc = new QueryClient();
    const queryKey = keys.project('p');
    const read = vi.fn(async () => ({ revision: 2 }));
    const view = new QueryObserver(qc, {
      queryKey,
      initialData: { revision: 1 },
      staleTime: Infinity,
      queryFn: read,
    });
    const stop = view.subscribe(() => {});
    try {
      const press = creationRequests();
      const refusal = new ApiError(code, '기준 변경');
      const start = vi.fn(async () => {
        throw refusal;
      });
      start.mockRejectedValueOnce(new ApiError('unreachable', ''));
      const result = press('시작이', '/start', { revision: 1 }, start).catch(
        (error: unknown) => error,
      );
      await vi.advanceTimersByTimeAsync(1000);
      const error = await result;
      expect(error).toMatchObject({ code: 'outcome_unknown', cause: { code } });
      if (code === 'normal_label_changed') reevaluationError(qc, 'p', error);
      else await inspectionStartError(qc, 'p', error);
      await vi.advanceTimersByTimeAsync(0);
      expect(start).toHaveBeenCalledTimes(2);
      expect(read).toHaveBeenCalledTimes(1);
      expect(view.getCurrentResult().data).toEqual({ revision: 2 });
    } finally {
      stop();
      qc.clear();
    }
  },
);
