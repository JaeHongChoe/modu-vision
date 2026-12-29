import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import type { Api } from '../../api';
import { opened } from '../../api/release.fixture';
import { ApiProvider } from '../../api/context';
import { keys } from '../../api/hooks';
import { line as L } from '../../messages.line';
import { lineExample } from '../../messages.sfAdmin';
import { ProjectLineKeys } from './LineKeysPanel';

// 저장 장치 안내는 브라우저 구독이 있어야 그려진다. 이 시험의 대상이 아니다.
vi.mock('../StorageReadNotice', () => ({
  useStorageReadNotice: () => null,
  ReadFailure: () => null,
}));

it('예제 프로그램은 접어 두고 모델이 없다는 안내는 접지 않습니다', () => {
  const cache = new QueryClient();
  cache.setQueryData(keys.models('p1'), { items: [], activeModelId: null });
  cache.setQueryData(
    ['inferenceKeys', 'p1'],
    [
      {
        id: 'k1',
        name: '검사 장비',
        createdBy: null,
        createdAt: null,
        scope: 'line_inference',
        lastUsedAt: null,
        useCount: 0,
        revoked: false,
        revision: 'r1',
      },
    ],
  );
  const html = renderToStaticMarkup(
    opened(
      <ApiProvider api={{ site: {}, capabilities: {} } as unknown as Api}>
        <QueryClientProvider client={cache}>
          <StaticRouter location="/admin/line-keys">
            <ProjectLineKeys projectId="p1" projectName="점검" />
          </StaticRouter>
        </QueryClientProvider>
      </ApiProvider>,
    ),
  );
  const fold = html.indexOf(`<summary>${lineExample.fold}</summary>`);
  expect(fold).toBeGreaterThan(-1);
  // 처음에는 닫혀 있다.
  expect(html.slice(html.lastIndexOf('<details', fold), fold)).not.toMatch(/ open(=|>)/);
  const end = html.indexOf('</details>', fold);
  const code = html.indexOf('Idempotency-Key');
  expect(code).toBeGreaterThan(fold);
  expect(code).toBeLessThan(end);
  expect(html.indexOf(L.keys.modelNone)).toBeGreaterThan(-1);
  expect(html.indexOf(L.keys.modelNone)).toBeLessThan(fold);
});
