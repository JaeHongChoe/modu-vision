import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ApiProvider, type Project } from '../../api';
import { createFakeApi } from '../../api/fake';
import type { OperationsStatus } from '../../api/generated';
import { UpgradeNotices } from './UpgradeNotices';

const show = (actions: string[], unreadNotices: OperationsStatus['unreadNotices']) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={createFakeApi()}>
        <UpgradeNotices
          project={{ id: 'p1', access: { actions } } as unknown as Project}
          status={{ unreadNotices } as OperationsStatus}
          onChanged={() => undefined}
        />
      </ApiProvider>
    </QueryClientProvider>,
  );
const at = '2026-12-01T05:10:00Z';

it('보내지 못한 통보를 전송 번호와 아는 내용으로 하나씩 말하고, 확인은 담당자가 기록한다', () => {
  const unread = {
    count: 5,
    items: [
      { deliveryId: 7, channel: 'webhook' as const, decisionId: 'run-1-3', foundAt: at },
      { deliveryId: 8, channel: 'mail' as const, type: 'backup_failed' as const, foundAt: at },
      { deliveryId: 9, channel: 'webhook' as const, foundAt: at },
    ],
  };
  const shown = show(['manage'], unread);
  expect(shown).toContain('읽을 수 없는 통보 5건');
  expect(shown).toContain('웹훅 #7 · 판정 번호 run-1-3');
  expect(shown).toContain('메일 #8 · 예약 백업 실패');
  expect(shown).toContain('웹훅 #9 · 종류 미확인');
  expect(shown).toContain('그 밖에 2건');
  expect(shown).toContain('위 알림을 확인했습니다');
  expect(show([], unread)).not.toContain('<button');
  expect(show(['manage'], null)).toBe('');
});
