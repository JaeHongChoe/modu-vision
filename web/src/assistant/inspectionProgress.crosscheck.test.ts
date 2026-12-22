import { expect, it } from 'vitest';
import { inspectionSnapshot } from './inspectionProgress';

it('C1 두 사람 확인이 남은 검사에 확인 대기가 없다고 안내하지 않는다', () => {
  const snapshot = inspectionSnapshot({
    state: 'completed',
    mode: 'inspection',
    total: 1,
    processed: 1,
    counts: { OK: 1 },
    reviewCount: 0,
    needsReviewCount: 0,
    secondChecks: { pending: 1, agreed: 0, disagreed: 0, unmatched: 0 },
  });
  expect(snapshot.closed).toBe(false);
});
