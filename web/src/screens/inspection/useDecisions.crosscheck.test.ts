import { expect, it } from 'vitest';
import { remainingReview } from './useDecisions';

// 201장 중 1장을 확정했습니다(보낸 시각 900). 저장 직후의 요약(200장)이 응답보다 먼저 도착했습니다(1000).
const base = { loaded: 99, hasMore: true, serverCount: 200, summaryAt: 1000 };

it('C9 서버가 이미 반영한 확정을 응답이 늦었다는 이유로 한 번 더 빼지 않는다', () => {
  expect(remainingReview({ ...base, sending: [900], events: [] })).toBe(200);
  // 응답이 온 뒤에도 같다. 보낸 시각은 그대로 요약보다 앞이다.
  expect(remainingReview({ ...base, sending: [], events: [{ at: 900, delta: -1 }] })).toBe(200);
});
