import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiError, ApiProvider, type Api } from '../../api';
import { keys } from '../../api/hooks';
import { setupKeys } from '../../api/setupHooks';
import { common } from '../../messages';
import { StoragePanel } from './StoragePanel';

const reads = {
  server: ['serverDisk'],
  retention: setupKeys.copies,
  reports: setupKeys.copyReports,
};

/** 고른 조회가 실패한 저장 공간 화면. 정적 렌더링은 요청을 보내지 않는다. */
function render(failed: (keyof typeof reads)[], error: ApiError) {
  const client = new QueryClient({ defaultOptions: { queries: { retryOnMount: false } } });
  client.setQueryData(keys.projects, []);
  for (const name of failed)
    client
      .getQueryCache()
      .build(client, { queryKey: [...reads[name]] })
      .setState({ status: 'error', error, fetchStatus: 'idle' });
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={['/admin/storage']}>
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <StoragePanel />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}
const boxes = (html: string) => html.match(/role="alert"/g)?.length ?? 0;
const retries = (html: string) => html.split(`>${common.retry}<`).length - 1;

describe('저장 공간을 읽지 못한 화면', () => {
  const error = new ApiError('http-500', common.serverFailed);
  it('함께 실패하면 실패 상자와 다시 시도는 하나이고, 구역마다 읽지 못한 것을 한 줄로 적는다', () => {
    const html = render(['server', 'retention', 'reports'], error);
    expect(boxes(html)).toBe(1);
    expect(retries(html)).toBe(1);
    expect(html).toContain('저장 공간을 읽지 못했습니다.');
    for (const line of [
      '서버 전체의 사용량을 읽지 못했습니다.',
      '보관 기한을 읽지 못했습니다.',
      '검사 사본 정리 결과를 읽지 못했습니다.',
    ])
      expect(html).toContain(line);
  });
  it.each(['server', 'retention', 'reports'] as const)(
    '%s 하나만 실패하면 그 자리에 같은 모양의 상자를 둔다',
    (name) => {
      const html = render([name], error);
      expect(boxes(html)).toBe(1);
      expect(html).toContain('class="err"');
      expect(retries(html)).toBe(1);
    },
  );
});

describe('프로젝트 하나의 저장 공간', () => {
  const folderMissing = '프로젝트 1개의 정보를 읽지 못해 파일 집계에서 제외했습니다.';
  function card(unavailableProjects?: number) {
    const client = new QueryClient({ defaultOptions: { queries: { retryOnMount: false } } });
    const project = { id: 'p', name: '검사', task: 'goodbad' };
    client.setQueryData(keys.projects, [project]);
    client.setQueryData(keys.project('p'), project);
    client.setQueryData(['disk', 'p'], {
      bytes: { photos: 2048, models: 0, runs: 0, caches: 0, linePhotos: 0 },
      totalBytes: 2 ** 40,
      freeBytes: 2 ** 39,
      minimumFreeBytes: 2 ** 30,
      ...(unavailableProjects === undefined ? {} : { unavailableProjects }),
    });
    return renderToStaticMarkup(
      <MemoryRouter initialEntries={['/admin/storage?project=p']}>
        <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
          <QueryClientProvider client={client}>
            <StoragePanel />
          </QueryClientProvider>
        </ApiProvider>
      </MemoryRouter>,
    );
  }
  it('읽지 못한 폴더가 있으면 합계가 전부가 아니라고 적는다', () => {
    const html = card(1);
    expect(html).toContain(folderMissing);
    expect(html).toContain('확인한 파일 합계');
  });
  it.each([0, undefined])('모두 읽었으면 적지 않는다 (%s)', (unavailable) => {
    const html = card(unavailable);
    expect(html).toContain('파일 합계');
    expect(html).not.toContain(folderMissing);
    expect(html).not.toContain('확인한 파일 합계');
  });
});
