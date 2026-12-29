import { QueryClient, QueryClientProvider, type UseQueryResult } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { Api, ModelList, ModelListItem, Project } from '../../api';
import { ApiProvider } from '../../api/context';
import { keys } from '../../api/hooks';
import { friendlyMessage } from '../../api/errors';
import { result } from '../../messages';
import { ModelsPanel } from './ModelsPanel';

it('파일을 읽을 수 없는 모델에만 결과 화면과 같은 안내를 표시하고 지정과 비교를 막습니다', () => {
  const items = ['이전 모델', '새 모델'].map((name, i) => ({
    id: 'job_test_' + i,
    name,
    filesUnreadable: i === 0,
    model: null,
    createdAt: 1000 + i,
    searchId: null,
    metrics: { val: null, test: null },
    splitDigest: 'one',
  })) as ModelListItem[];
  const client = new QueryClient();
  client.setQueryData(keys.designations('sample'), { items: [], activeModelId: items[0]!.id });
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={{ site: {} } as Api}>
        <MemoryRouter>
          <ModelsPanel
            sheet={<a>품목 평가표</a>}
            project={{ id: 'sample' } as Project}
            models={
              {
                data: { items, activeModelId: items[0]!.id },
                isSuccess: true,
              } as UseQueryResult<ModelList>
            }
            catalogue={undefined}
          />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  expect(friendlyMessage('model_not_ready', '', { filesUnreadable: true })).toEqual(
    result.filesUnreadable,
  );
  expect(friendlyMessage('model_not_ready', '')).not.toEqual(result.filesUnreadable);
  const [first, second] = html.split('<tbody>')[1]!.split('</tr>');
  expect(first).toContain(result.filesUnreadable);
  expect(first).not.toContain('운영 모델로 지정…');
  expect(first).toContain('자동 판정 중지');
  expect(first).toContain('품목 평가표');
  expect(second).not.toContain('품목 평가표');
  expect(first).toContain('disabled=""');
  expect(second).not.toContain(result.filesUnreadable);
  expect(second).toContain('운영 모델로 지정…');
});

it('운영 모델이 합격 기준을 정하지 못했으면 모델 목록에도 사유를 알린다', () => {
  const project = {
    id: 'p',
    task: 'goodbad',
    activeModelId: 'm',
    passEvidence: { modelId: 'm', reason: 'more_than_two_labels' },
  } as Project;
  const html = renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={{ site: {} } as Api}>
        <MemoryRouter>
          <ModelsPanel
            project={project}
            models={
              {
                data: { items: [], activeModelId: 'm' },
                isSuccess: true,
              } as unknown as UseQueryResult<ModelList>
            }
            catalogue={undefined}
          />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  expect(html).toContain('자동 합격을 사용하려면 ‘빠른 분류’로 다시 학습하십시오');
});

it('다시 평가한 모델에도 시험 사진을 모델 비교에 썼다고 알린다', () => {
  const items = [false, true].map((again, i) => ({
    id: 'job_test_' + i,
    name: '모델 ' + i,
    model: null,
    createdAt: 1000 + i,
    searchId: null,
    metrics: { val: null, test: null },
    splitDigest: 'one',
    testPhotoUses: ['comparison'],
    currentEvaluation: again
      ? {
          id: 'e',
          evaluatedAt: '2026-12-29T00:00:00Z',
          evaluated: 20,
          originalTotal: 20,
          metrics: { total: 20, wrong: 1, goods: 12, defects: 8, missed: 1, review: 2 },
        }
      : null,
  })) as unknown as ModelListItem[];
  const html = renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={{ site: {} } as Api}>
        <MemoryRouter>
          <ModelsPanel
            project={{ id: 'sample' } as Project}
            models={
              {
                data: { items, activeModelId: null },
                isSuccess: true,
              } as unknown as UseQueryResult<ModelList>
            }
            catalogue={undefined}
          />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  const rows = html
    .split('<tbody>')[1]!
    .split('</tr>')
    .slice(0, 2)
    .map((row) => row.replace(/<[^>]+>/g, ''));
  expect(rows.filter((row) => row.includes('재평가 ·'))).toHaveLength(1);
  for (const row of rows) expect(row).toContain('시험 사진 사용 · 모델 비교');
});
