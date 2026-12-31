import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { ApiProvider, keys, type InspectionRun, type Project } from '../../api';
import { createFakeApi } from '../../api/fake';
import { LimitedRuns } from './ProjectRoute';

// 정적으로 그리면 조회가 끝난 때가 없다. 화면을 연 뒤에 목록을 받은 것으로 둔다.
vi.mock('@tanstack/react-query', async (original) => {
  const lib = await original<{ useQuery: (options: object) => object }>();
  return {
    ...lib,
    useQuery: (options: object) => ({ ...lib.useQuery(options), isFetchedAfterMount: true }),
  };
});

it('검사 목록의 이름과 번호는 ‘열기’와 같은 검사로 가는 링크다', () => {
  const qc = new QueryClient();
  qc.setQueryData([...keys.inspections('p1'), 'available', 'history'], {
    unreadable: ['abcdef000'],
    items: [
      {
        id: 'run-1',
        createdAt: '2026-12-24T01:00:00+00:00',
        state: 'completed',
        processed: 3,
        total: 3,
        reviewCount: 0,
        counts: {},
      } as unknown as InspectionRun,
    ],
  });
  const html = renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <ApiProvider api={createFakeApi()}>
        <MemoryRouter>
          <LimitedRuns project={{ id: 'p1', name: '예', access: null } as unknown as Project} />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  expect(html).toContain('지금 읽을 수 없는 검사 · 번호 abcdef');
  const links = [...html.matchAll(/<a [^>]*href="([^"]+)"[^>]*>(.*?)<\/a>/g)].filter((m) =>
    m[1]!.includes('/operate/inspect/'),
  );
  expect(links.map((m) => m[1])).toEqual(Array(2).fill('/p/p1/operate/inspect/run-1'));
  const name = links[0]![2]!.replace(/<[^>]+>/g, '');
  expect(name).toMatch(/ 검사 · 검사 번호 run-1$/);
  expect(html).toMatch(/<th scope="row"><a /);
  // 처리량은 상태 표시와 같은 왼쪽 끝에서 시작한다: 숫자 칸의 오른쪽 맞춤을 쓰지 않는다
  expect(html).toMatch(/<div class="small muted">[^<]*장/);
});
