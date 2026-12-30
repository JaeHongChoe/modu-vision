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

it('두 번째 사람을 기다리는 합격을 확인 대기와 두 사람 확인에 두 번 적지 않는다', () => {
  const run = {
    state: 'completed',
    mode: 'inspection',
    total: 5,
    processed: 5,
    counts: { NG: 2, REVIEW: 3 },
    reviewCount: 3,
    needsReviewCount: 0,
    unconfirmedPassCount: 2,
  };
  const checks = { agreed: 0, disagreed: 0, unmatched: 0 };
  const passes = inspectionSnapshot({ ...run, secondChecks: { ...checks, pending: 2 } });
  expect([passes.pending, passes.second, passes.closed]).toEqual([3, 0, false]);
  // 불합격의 두 번째 확인은 확인 대기에 없으므로 따로 적는다.
  const reject = inspectionSnapshot({ ...run, secondChecks: { ...checks, pending: 3 } });
  expect([reject.pending, reject.second, reject.closed]).toEqual([3, 1, false]);
  // 확인 대기보다 많은 합격은 읽을 수 없는 응답이다. 끝났다고 하지 않는다.
  const wrong = inspectionSnapshot({
    ...run,
    unconfirmedPassCount: 4,
    secondChecks: { ...checks, pending: 4 },
  });
  expect([wrong.inconsistent, wrong.closed]).toEqual([true, false]);
});
