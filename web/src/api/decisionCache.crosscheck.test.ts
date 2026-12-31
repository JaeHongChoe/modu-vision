import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { settleDecision } from './hooks';

it('C3 합격을 되돌리면 운영 추이에서도 철회한 합격을 빼고 다시 읽는다', async () => {
  vi.useFakeTimers();
  const qc = new QueryClient();
  const queryKey = ['decisions', 'p', 'trends', 14];
  qc.setQueryData(queryKey, { passed: 1, pending: 0 });
  const observer = new QueryObserver(qc, {
    queryKey,
    queryFn: async () => ({ passed: 0, pending: 1 }),
    refetchInterval: 30_000,
    refetchOnMount: false,
  });
  const unsubscribe = observer.subscribe(() => undefined);
  try {
    settleDecision(qc, 'p', 'run', {
      id: 1,
      name: 'a.png',
      verdict: 'REVIEW',
      decision: null,
      reviewer: null,
      reviewedAt: null,
      decisionRevision: 2,
    });
    await vi.advanceTimersByTimeAsync(1600);
    expect(observer.getCurrentResult().data).toEqual({ passed: 0, pending: 1 });
  } finally {
    unsubscribe();
    qc.clear();
    vi.useRealTimers();
  }
});
