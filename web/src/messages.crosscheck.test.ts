import { expect, it } from 'vitest';
import { inspection } from './messages';
import { assistantLocal } from './messages.assistantLocal';
import { reviewFlow } from './messages.review';

it('C13 검사 기록과 한 장씩 확인과 도우미가 같은 수를 확인 대기라고 부른다', () => {
  expect([
    inspection.needsAttention(1),
    inspection.unconfirmedReviews(1),
    reviewFlow.remaining(1),
    assistantLocal.inspectionStatus.pending,
  ]).toEqual(Array(4).fill(expect.stringContaining('확인 대기')));
});
