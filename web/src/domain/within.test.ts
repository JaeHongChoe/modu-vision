import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { whileHeard, within } from './within';

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

const after = <T>(ms: number, answer: () => T) =>
  new Promise<T>((resolve, reject) => {
    setTimeout(() => {
      try {
        resolve(answer());
      } catch (e) {
        reject(e as Error);
      }
    }, ms);
  });

it('시간 안에 온 답은 그대로 돌려주고 시계를 남기지 않는다', async () => {
  const asked = within(1000, () => after(999, () => 'ok'));
  await vi.advanceTimersByTimeAsync(999);
  expect(await asked).toBe('ok');
  expect(vi.getTimerCount()).toBe(0);
});

it('시간 안에 거절된 답은 던진다', async () => {
  const asked = within(1000, () => Promise.reject(new Error('no')));
  await expect(asked).rejects.toThrow('no');
  expect(vi.getTimerCount()).toBe(0);
});

it('시간이 지나면 undefined이고, 늦은 답은 자신이 늦었음을 안다', async () => {
  const seen: boolean[] = [];
  const asked = within(1000, async (late) => {
    seen.push(late());
    await after(5000, () => null);
    seen.push(late());
    return 'late';
  });
  await vi.advanceTimersByTimeAsync(1000);
  expect(await asked).toBeUndefined();
  await vi.advanceTimersByTimeAsync(4000);
  expect(seen).toEqual([false, true]);
});

it('늦게 거절된 답은 처리되지 않은 오류를 남기지 않는다', async () => {
  const asked = within(1000, () =>
    after(5000, () => {
      throw new Error('late');
    }),
  );
  await vi.advanceTimersByTimeAsync(1000);
  expect(await asked).toBeUndefined();
  await vi.advanceTimersByTimeAsync(4000);
});

it('소식이 있을 때마다 처음부터 다시 세고, 조용한 시간이 한도에 이르면 끝낸다', async () => {
  let heard!: () => void;
  let late!: () => boolean;
  let ended = false;
  void whileHeard(1000, (tell, over) => {
    [heard, late] = [tell, over];
    return new Promise<never>(() => undefined);
  }).then(() => (ended = true));
  for (let i = 0; i < 5; i++) {
    await vi.advanceTimersByTimeAsync(999);
    heard();
  }
  await vi.advanceTimersByTimeAsync(999);
  expect([ended, late()]).toEqual([false, false]);
  await vi.advanceTimersByTimeAsync(1);
  expect([ended, late()]).toEqual([true, true]);
  heard();
  expect(vi.getTimerCount()).toBe(0);
});
