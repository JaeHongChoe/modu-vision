import { QueryClient, QueryClientProvider, type UseQueryResult } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { Api, ModelList, ModelListItem, Project } from '../../api';
import { ApiProvider } from '../../api/context';
import { keys } from '../../api/hooks';
import { friendlyMessage } from '../../api/errors';
import { result } from '../../messages';
import { Metrics, ModelsPanel } from './ModelsPanel';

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
  expect(html.split('품목 평가표')).toHaveLength(2);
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
  expect(html).toContain('자동 합격 보류');
  expect(html).toContain('#pass-evidence');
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
  const plain = (html: string) => html.replace(/<[^>]+>/g, '');
  const details = items.map((item) => plain(renderToStaticMarkup(<Metrics item={item} />)));
  expect(details.filter((row) => row.includes('재평가 ·'))).toHaveLength(1);
  // 펼치지 않은 줄에서 한 번 말하고, 펼친 칸에서 되풀이하지 않는다.
  for (const row of details) expect(row).not.toContain('시험 사진 사용');
  const html = renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={{ site: {} } as Api}>
        <MemoryRouter>
          <ModelsPanel
            project={{ id: 'p', task: 'goodbad' } as unknown as Project}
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
  const rows = html.split('<tbody>')[1]!.split('</tr>').slice(0, 2).map(plain);
  for (const row of rows) expect(row).toContain('시험 사진 사용 · 모델 비교');
  // 평가한 기록이 있으면 평가하지 않았다고 하지 않는다.
  expect(rows[0]).toContain('평가 기록 없음');
  expect(rows[1]).toContain('사용 판단 없음');
  expect(rows[1]).not.toContain('평가 기록 없음');
});

it('숫자 칸은 기록이 있는 것만 둔다: 종류 분류는 오분류, 과검출은 서버가 준 때', () => {
  const heads = (item: Partial<ModelListItem>) => {
    const html = renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <ApiProvider api={{ site: {} } as Api}>
          <MemoryRouter>
            <ModelsPanel
              project={{ id: 'p', task: 'classification' } as unknown as Project}
              models={
                {
                  data: {
                    items: [
                      {
                        id: 'job_a',
                        model: null,
                        createdAt: 1,
                        searchId: null,
                        name: '모델',
                        ...item,
                      },
                    ],
                    activeModelId: null,
                  },
                  isSuccess: true,
                } as unknown as UseQueryResult<ModelList>
              }
              catalogue={undefined}
            />
          </MemoryRouter>
        </ApiProvider>
      </QueryClientProvider>,
    );
    const plain = (part: string) => part.replace(/<[^>]*>/g, '').trim();
    return [/<th scope="col" class="num">(.*?)<\/th>/g, /<td class="num">(.*?)<\/td>/g].map(
      (cell) => [...html.matchAll(cell)].map((m) => plain(m[1]!)),
    );
  };
  expect(
    heads({
      recordedClassificationMode: 'sorting',
      metrics: { val: null, test: { total: 12, correct: 9 } },
    }),
  ).toEqual([['오분류'], ['3 / 12장']]);
  expect(
    heads({ metrics: { val: null, test: { total: 12, missed: 1, missedLocations: 2 } } }),
  ).toEqual([
    ['놓친 불량', '재검'],
    ['1장위치 못 찾음 2장', '미측정'],
  ]);
  expect(
    heads({ metrics: { val: null, test: { total: 12, missed: 0, falseRejects: 4 } } }),
  ).toEqual([
    ['놓친 불량', '과검출', '재검'],
    ['0장', '4장', '미측정'],
  ]);
  // 서버의 판단이 같은 평가를 말하면 과검출과 재검은 그 수다. 보류한 합격 후보는 재검에 넣지 않는다.
  const use = { missed: 0, good: 8, defects: 4, review: 2, cells: { goodRejected: 1 } };
  expect(
    heads({
      modelUse: use as unknown as ModelListItem['modelUse'],
      metrics: { val: null, test: { total: 12, missed: 0, review: 9 } },
    }),
  ).toEqual([
    ['놓친 불량', '과검출', '재검'],
    ['0 / 4장', '1 / 8장', '2 / 12장'],
  ]);
});
