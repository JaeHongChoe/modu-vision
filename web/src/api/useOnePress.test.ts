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
