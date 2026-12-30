import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, keys, type Api, type ModelListItem, type Project } from './api';
import type { ModelUse } from './api/generated';
import { ComparisonView } from './screens/train/ComparisonView';
import { ModelsPanel } from './screens/train/ModelsPanel';

function cache() {
  return new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retryOnMount: false, retry: false } },
  });
}

function render(client: QueryClient, api: Api, body: ReactNode) {
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api}>
        <QueryClientProvider client={client}>{body}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}
const unknownUse: ModelUse = {
  code: 'too_few',
  name: '평가 미측정',
  sentence: '저장된 평가는 현재 모델과 다른 파일로 진행했습니다.',
  action: '다시 평가하십시오.',
  step: 'evaluate',
  good: null,
  goodPassed: null,
  defects: null,
  missed: null,
  review: null,
  noGoodPass: false,
  rangeOnly: true,
  bound: null,
  wrongClasses: [],
  noPassLine: false,
  cells: null,
  missUpper95: null,
  short: [],
  shortLabel: null,
};

describe('모델 목록과 비교 (R653, R656)', () => {
  const cmpHtml = render(
    cache(),
    { site: {} } as Api,
    <ComparisonView
      project={
        {
          id: 'p',
          task: 'goodbad',
          classificationMode: 'inspection',
          normalLabel: '양품',
        } as Project
      }
      comparison={{
        models: [
          {
            modelId: 'a',
            missed: null,
            wrong: 0,
            falseRejects: 1,
            review: 2,
            msPerPhoto: null,
            sizeBytes: 1,
          },
          {
            modelId: 'b',
            missed: null,
            wrong: 2,
            falseRejects: 1,
            review: 2,
            msPerPhoto: null,
            sizeBytes: 1,
          },
        ],
        photoIdsHash: 'same',
        total: 15,
        split: 'test',
        splitDigest: 'same',
        usedForSelection: false,
        usedForPassPolicy: false,
      }}
      activeModelId={null}
      items={[]}
      catalogue={undefined}
      onDesignate={() => {}}
      onReady={() => {}}
      onClose={() => {}}
    />,
  );
  expect(cmpHtml).toContain('compare-conclusion');

  it('R653: 양불 검사 모델의 놓친 불량이 모두 미측정이면 오분류 0장으로 가장 적다고 추천하지 않는다', () => {
    expect(cmpHtml).not.toContain('0장으로 가장 적습니다');
    expect(cmpHtml).toContain('어느 모델이 나은지 판단할 수 없습니다');
  });

  const valMissItem = {
    id: 'm1',
    name: '모델',
    model: 'fast',
    createdAt: 1000,
    searchId: null,
    splitDigest: 'same',
    metrics: {
      val: null,
      test: { total: 24, missed: 0 },
    },
    modelUse: {
      ...unknownUse,
      code: 'misses',
      name: '불량 놓침',
      sentence: '검증 사진에서 확인한 결과입니다. 불량 1장을 놓쳤습니다.',
      action: '놓친 불량 사진을 확인하십시오.',
      step: 'misses',
      split: 'val',
      total: 15,
      defects: 10,
      good: 5,
      missed: 1,
      review: 0,
      goodPassed: 5,
      rangeOnly: false,
    },
  } as unknown as ModelListItem;
  const listClient = cache();
  listClient.setQueryData(keys.designations('p'), { items: [], activeModelId: null });
  const listHtml = render(
    listClient,
    { site: {} } as Api,
    <ModelsPanel
      project={{ id: 'p', task: 'anomaly', activeModelId: null } as unknown as Project}
      models={{ data: { items: [valMissItem], activeModelId: null }, isSuccess: true } as never}
      catalogue={undefined}
    />,
  );
  const rowHtml = listHtml.split('<tbody>')[1]?.split('</tr>')[0] ?? '';
  expect(rowHtml).toContain('불량 놓침');

  it('R656: 모델 목록 한 행이 상태 불량 놓침 옆에 놓친 불량 0장을 함께 적지 않는다', () => {
    expect(rowHtml).not.toContain('<b>0장</b>');
    expect(rowHtml).toContain('검증 사진 15장');
  });
});
