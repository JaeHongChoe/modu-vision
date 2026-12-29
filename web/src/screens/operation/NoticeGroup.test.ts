import { expect, it } from 'vitest';
import { readingOrder } from './NoticeGroup';

it('읽는 중에는 보던 순서를 지키고, 새 알림은 뒤에, 급한 알림만 맨 위에 둔다', () => {
  const seen = ['recount', 'files', 'pending'];
  const now = [
    { key: 'safety', urgent: true },
    { key: 'files', urgent: true },
    { key: 'unlinked', urgent: true },
    { key: 'pending' },
    { key: 'omitted' },
    { key: 'recount' },
  ];
  expect(readingOrder(now, seen).map((item) => item.key)).toEqual([
    'safety',
    'unlinked',
    'recount',
    'files',
    'pending',
    'omitted',
  ]);
});
