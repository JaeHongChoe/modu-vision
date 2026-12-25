import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { keys, settleDecision } from './hooks';

it('검사를 읽지 못하는 동안 확정에 실패해도 프로젝트를 다시 읽지 않고, 읽은 뒤 한 번 읽는다', async () => {
  vi.useFakeTimers();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  let down = false;
  const read = (value: object) =>
    vi.fn(async () => {
      if (down) throw new Error('끊김');
      return value;
    });
  const run = read({ id: 'r' });
  const project = read({ id: 'p' });
  const stop = [
    new QueryObserver(qc, { queryKey: keys.inspection('p', 'r'), queryFn: run }),
    new QueryObserver(qc, { queryKey: keys.project('p'), queryFn: project }),
  ].map((observer) => observer.subscribe(() => undefined));
  try {
    await vi.advanceTimersByTimeAsync(0);
    expect(project).toHaveBeenCalledTimes(1);
    down = true;
    settleDecision(qc, 'p', 'r', undefined);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(qc.getQueryState(keys.inspection('p', 'r'))?.status).toBe('error');
    expect(project).toHaveBeenCalledTimes(1);
    expect(qc.getQueryState(keys.project('p'))?.status).toBe('success');
    down = false;
    await qc.refetchQueries({ queryKey: keys.inspection('p', 'r') });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(project).toHaveBeenCalledTimes(2);
  } finally {
    stop.forEach((end) => end());
    qc.clear();
    vi.useRealTimers();
  }
});
