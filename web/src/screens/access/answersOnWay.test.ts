import { expect, it } from 'vitest';
import { allAnswered, onWay, sendAnswer } from './answersOnWay';

it('서버가 답할 때까지 저장 중으로 두고, 거절된 답도 저장 중에서 뺀다', async () => {
  let store: (said: string) => void = () => {};
  let refuse: (why: Error) => void = () => {};
  const first = sendAnswer('a', new Promise<string>((resolve) => (store = resolve)));
  const second = sendAnswer('b', new Promise<string>((_, reject) => (refuse = reject)));
  expect(onWay()).toEqual(['a', 'b']);
  let waited = false;
  const all = allAnswered().then(() => (waited = true));
  store('ok');
  await expect(first).resolves.toBe('ok');
  expect(onWay()).toEqual(['b']);
  expect(waited).toBe(false);
  refuse(new Error('no'));
  await expect(second).rejects.toThrow('no');
  await all;
  expect(onWay()).toEqual([]);
});
