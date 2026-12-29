import { expect, it } from 'vitest';
import { passNotice } from './messages.seen';

it.each([1, 2, 3])('사유 %i개를 한 안내에서 한 번만 묻는다', (n) => {
  const reasons = (['cover', 'original', 'judgement'] as const).slice(0, n);
  const notice = passNotice(
    reasons,
    'loading',
    n === 3 ? '모델 판단과 다릅니다. 한 번 더 누르십시오.' : null,
    { label: '합격으로 확정' },
  );
  expect(notice).toContain('색 표시를 껐습니다');
  expect(notice.includes('원본을 받는 중입니다')).toBe(n >= 2);
  expect(notice.includes('모델 판단')).toBe(n === 3);
  expect(notice.match(/한 번 더/g)).toHaveLength(1);
});
