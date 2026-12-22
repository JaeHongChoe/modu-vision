import { expect, it } from 'vitest';
import { remainingReview } from './useDecisions';

it('C9 서버가 이미 반영한 확정을 응답이 늦었다는 이유로 한 번 더 빼지 않는다', () => {
  // 201장 중 1장을 확정했습니다. 저장 직후 받은 요약이 먼저 도착했습니다.
  const remaining = remainingReview({
    loaded: 99,
    hasMore: true,
    serverCount: 200,
  });
  expect(remaining).toBe(200);
});
