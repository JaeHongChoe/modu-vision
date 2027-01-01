import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { ApiProvider, keys, type Api, type Project } from './api';
import { createFakeApi } from './api/fake';
import { withWithdrawals } from './api/withdrawalWarnings';
import { App } from './App';
import { AssistantProvider } from './assistant/context';
import { withdrawal as M } from './messages';
import { DecisionsPanel } from './screens/admin/DecisionsPanel';
import { ThemeProvider } from './theme';

// 서버에서 그리는 시험에는 화면 밖의 저장소를 읽는 두 번째 함수가 필요하다. 브라우저에서는 쓰이지 않는다.
vi.mock('react', async (original) => {
  const react = await original<typeof React>();
  return {
    ...react,
    useSyncExternalStore: <T,>(
      listen: (go: () => void) => () => void,
      read: () => T,
      server = read,
    ) => react.useSyncExternalStore(listen, read, server),
  };
});

// 도움말 단추는 그릴 때 브라우저의 문서를 읽는다.
vi.mock('./screens/help/HelpButton', () => ({ HelpButton: () => null }));

const COPY = '사본이 합격 폴더에 남아 있습니다.';
const answer = {
  activeModelId: 'm',
  watches: [],
  lineKeys: [],
  failedAlerts: [],
  passCopyWarning: COPY,
  passCopyIssues: {
    missing: 0,
    waiting: 2,
    inPassFolder: 2,
    warnsPhoto: 2,
    total: 2,
    items: [],
    next: 2,
  },
};
const project = {
  id: 'p',
  name: '검사',
  task: 'goodbad',
  classes: ['OK', 'NG'],
  normalLabel: 'OK',
  activeModelId: 'm',
  latestModelId: 'm',
  access: { role: 'manager', actions: ['read', 'label', 'train', 'inspect', 'operate', 'manage'] },
} as unknown as Project;

async function page(path: string, node = <App />) {
  const api = withWithdrawals({
    ...createFakeApi(),
    operationsStatus: async () => answer,
  } as unknown as Api);
  await api.operationsStatus('p');
  const qc = new QueryClient();
  qc.setQueryData(keys.project('p'), project);
  qc.setQueryData(keys.projects, [project]);
  qc.setQueryData(['operations-status', 'p'], answer);
  return renderToStaticMarkup(
    <ApiProvider api={api}>
      <QueryClientProvider client={qc}>
        <ThemeProvider>
          <AssistantProvider api={null}>
            <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>
          </AssistantProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </ApiProvider>,
  );
}

const said = (markup: string) => [
  markup.split(COPY).length - 1,
  markup.split(M.project(2)).length - 1,
];

it.each([
  '',
  '/settings',
  '/settings/region',
  '/label-quality',
  '/data',
  '/train',
  '/train/advanced',
  '/train/enhancement',
  '/result',
  '/operate',
  '/operate/inspect',
  '/operate/inspect/r',
  '/operate/inspect/line/d',
  '/operate/records',
  '/operate/trends',
  '/operate/drift',
  '/operate/model',
  '/operate/model/field',
  '/operate/model/calibration',
  '/later',
])('프로젝트의 주소 %s에 프로젝트의 경고가 한 번 있다', async (path) => {
  const markup = await page('/p/p' + path);
  expect(said(markup)).toEqual([1, 1]);
  const link = new RegExp(`href="/p/p/operate"[^>]*>${M.toStatus}</a>`);
  expect(link.test(markup)).toBe(path !== '/operate');
});

it('프로젝트 밖의 화면에는 프로젝트의 경고가 없다', async () => {
  for (const path of ['/later', '/admin', '/account/password'])
    expect(said(await page(path))).toEqual([0, 0]);
});

it('관리자의 판정 기록은 고른 프로젝트의 경고를 보이고, 고르지 않았으면 보이지 않는다', async () => {
  const chosen = await page('/admin/decisions?project=p', <DecisionsPanel />);
  expect(said(chosen)).toEqual([1, 1]);
  expect(said(await page('/admin/decisions?project=none', <DecisionsPanel />))).toEqual([0, 0]);
});
