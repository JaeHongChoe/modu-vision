import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import { keys } from '../../api/hooks';
import { ToastProvider } from '../../components/Toast';
import { OperationScreen } from './OperationScreen';

// 저장 장치 안내는 브라우저 구독이 있어야 그려진다. 이 시험의 대상이 아니다.
vi.mock('../StorageReadNotice', async (original) => ({
  ...(await original<object>()),
  useStorageReadNotice: () => null,
}));

/** 운영 → 모델을 보기만 하는 사람에게 그린 뒤 `그 밖의 작업` 칸과 화면의 나머지를 돌려준다 */
function view(actions: string[]) {
  const project = {
    id: 'p',
    name: '점검',
    task: 'goodbad',
    status: 'trained',
    latestModelId: 'm1',
    activeModelId: 'm1',
    reached: ['start', 'data', 'train', 'result'],
    access: { role: 'viewer', actions, canDesignate: false },
  } as unknown as Project;
  const client = new QueryClient();
  client.setQueryData(keys.project('p'), project);
  const html = renderToStaticMarkup(
    <MemoryRouter initialEntries={['/p/p/operate/model']}>
      <ApiProvider api={{ capabilities: {}, site: {}, evaluationSheets: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <ToastProvider>
            <Routes>
              <Route path="/p/:projectId/operate/*" element={<OperationScreen />} />
            </Routes>
          </ToastProvider>
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
  const group = /<section[^>]*aria-labelledby="op-model-others".*?<\/section>/s.exec(html)?.[0];
  return { group: group ?? '', rest: html.replace(group ?? '', '') };
}
const links = (html: string) =>
  [...html.matchAll(/<a class="([^"]*)" href="\/p\/p\/operate\/model\/[^"]*"[^>]*>([^<]*)</g)].map(
    ([, look, name]) => [name, look],
  );

it('보기만 하는 사람의 연결은 한 칸에 같은 모양으로 모으고 따로 두지 않는다', () => {
  const all = view(['read', 'export']);
  expect(links(all.group)).toEqual([
    ['첫날 기준 맞춤', 'btn'],
    ['품목 평가표', 'btn'],
    ['모델 패키지', 'btn'],
  ]);
  expect(links(all.rest)).toEqual([]);
  const read = view(['read']);
  expect(links(read.group).map(([name]) => name)).toEqual(['첫날 기준 맞춤', '품목 평가표']);
  expect(read.rest).not.toContain('/operate/model/calibration');
});
