import { expect, it } from 'vitest';
import { reviewFlow } from '../../messages.review';

it('다른 사람이 확정한 판정을 보고 있는 사람에게 되돌리기를 지시하지 않는다', () => {
  expect(reviewFlow.savedNote).toContain('확정한 사람이나 관리자만');
  expect(reviewFlow.savedNote).not.toContain('되돌리십시오');
});
