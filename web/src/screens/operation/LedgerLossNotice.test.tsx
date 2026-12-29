import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Project } from '../../api';
import { createFakeApi } from '../../api/fake';
import { LedgerLossNotice } from './LedgerLossNotice';

const show = (actions: string[], hadAddress = true) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <ApiProvider api={createFakeApi()}>
          <LedgerLossNotice
            project={{ id: 'p1', access: { actions } } as unknown as Project}
            loss={{ hadAddress, foundAt: '2026-12-27T01:12:00Z' }}
            compact={false}
            onChanged={() => undefined}
          />
        </ApiProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );

it('담당자와 관리자가 각자 통보 주소를 설정할 수 있는 화면을 연다', () => {
  expect(show(['manage'])).toContain('/p/p1/settings#webhook-title');
  expect(show(['manage', 'admin'])).toContain('/admin/line-keys?project=p1#webhook-title');
  expect(show(['manage'], false)).not.toContain('통보 주소');
});

it('검사자는 유실과 통보 중단 안내를 읽고 담당자에게 알린다', () => {
  const html = show(['inspect']);
  expect(html).toContain('통보를 보내지 못했다고');
  expect(html).not.toContain('<button');
  expect(html).not.toContain('href=');
});
