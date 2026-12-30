import type * as ReactModule from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import {
  ApiProvider,
  keys,
  type Api,
  type DesignationPreview,
  type Project,
  type Results,
} from './api';
import type { ModelUse } from './api/generated';
import { routingForecastKey } from './api/routingForecast';
import type * as ButtonModule from './components/Button';
import { ProjectRoute } from './screens/access/ProjectRoute';
import { DesignateDialog } from './screens/operation/DesignateDialog';
import { ApplyBar } from './screens/result/ApplyBar';
import { EvaluationFilesNotice } from './screens/result/EvaluationOrientationNotice';
import { ReviewView } from './screens/result/ReviewView';

const pressed = vi.hoisted(() => ({
  capturing: false,
  buttons: [] as { text: string; disabled: boolean; click: () => void }[],
}));

vi.mock('react', async (load) => {
  const react = await load<typeof ReactModule>();
  return {
    ...react,
    useSyncExternalStore: <T,>(
      _subscribe: (onStoreChange: () => void) => () => void,
      getSnapshot: () => T,
      getServerSnapshot?: () => T,
    ) => (getServerSnapshot ? getServerSnapshot() : getSnapshot()),
  };
});

vi.mock('./components/Button', async (load) => {
  const react = await vi.importActual<typeof ReactModule>('react');
  const actual = await load<typeof ButtonModule>();
  const textOf = (node: ReactModule.ReactNode): string => {
    if (typeof node === 'string' || typeof node === 'number') return String(node);
    if (Array.isArray(node)) return node.map(textOf).join('');
    if (react.isValidElement<{ children?: ReactModule.ReactNode }>(node)) {
      return textOf(node.props.children);
    }
    return '';
  };
  const Button = react.forwardRef<
    HTMLButtonElement,
    ReactModule.ComponentProps<typeof actual.Button>
  >(function MockButton(props, ref) {
    if (pressed.capturing) {
      pressed.buttons.push({
        text: textOf(props.children),
        disabled: Boolean(props.disabled),
        click: () => props.onClick?.({} as ReactModule.MouseEvent<HTMLButtonElement>),
      });
    }
    return react.createElement(actual.Button, { ...props, ref });
  });
  return { ...actual, Button };
});

vi.mock('@radix-ui/react-alert-dialog', async () => {
  const react = await vi.importActual<typeof ReactModule>('react');
  const pass = ({ children }: { children?: ReactModule.ReactNode }) =>
    react.createElement(react.Fragment, null, children);
  return {
    Root: ({ open, children }: { open?: boolean; children?: ReactModule.ReactNode }) =>
      open ? react.createElement(react.Fragment, null, children) : null,
    Portal: pass,
    Overlay: () => null,
    Content: ({ children, className }: { children?: ReactModule.ReactNode; className?: string }) =>
      react.createElement('div', { className }, children),
    Title: pass,
    Description: pass,
    Cancel: pass,
    Action: pass,
  };
});

function cache() {
  return new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retryOnMount: false, retry: false } },
  });
}

function render(client: QueryClient, api: Api, body: React.ReactNode, path = '/') {
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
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

describe('지정 창과 결과 화면의 교차 점검', () => {
  const preview: DesignationPreview = {
    modelId: 'm2',
    modelDisplayName: '후보',
    currentModelId: 'm1',
    currentModelDisplayName: '운영',
    alreadyDesignated: false,
    rollback: false,
    reasonRequired: true,
    warning: 'missed_defects',
    candidate: {
      split: 'test',
      total: 20,
      defects: 9,
      missed: 0,
      misclassifiedDefects: 3,
      overcalls: 0,
    },
    candidateTest: {
      split: 'test',
      total: 20,
      defects: 9,
      missed: 0,
      misclassifiedDefects: 3,
      overcalls: 0,
    },
    current: {
      split: 'test',
      total: 20,
      defects: 9,
      missed: 0,
      misclassifiedDefects: 0,
      overcalls: 0,
    },
    currentTest: {
      split: 'test',
      total: 20,
      defects: 9,
      missed: 0,
      misclassifiedDefects: 0,
      overcalls: 0,
    },
    candidateMisses: { missed: 0, misclassifiedDefects: 3 },
    candidatePhotos: [{ split: 'test', defects: 9, good: 11, total: 20, missed: 0 }],
    currentPhotos: [{ split: 'test', defects: 9, good: 11, total: 20, missed: 0 }],
    normalRevision: 1,
    regionRevision: 1,
  } as unknown as DesignationPreview;
  const dlgClient = cache();
  dlgClient.setQueryData(keys.project('p'), { id: 'p', task: 'goodbad', activeModelId: 'm1' });
  dlgClient.setQueryData(keys.models('p'), {
    items: [
      { id: 'm1', createdAt: 100, splitDigest: 'same', metrics: {} },
      { id: 'm2', createdAt: 200, splitDigest: 'same', metrics: {} },
    ],
    activeModelId: 'm1',
  });
  dlgClient.setQueryData(keys.designationPreview('p', 'm2'), preview);
  dlgClient.setQueryData(routingForecastKey('p', 'm1'), { modelId: 'm1', held: true });
  dlgClient.setQueryData(routingForecastKey('p', 'm2'), { modelId: 'm2', held: true });
  const dlgApi = {
    getDesignationPreview: async () => preview,
    site: {},
    capabilities: {},
  } as unknown as Api;
  const dlgHtml = render(
    dlgClient,
    dlgApi,
    <DesignateDialog projectId="p" modelId="m2" onClose={() => {}} />,
  );
  expect(dlgHtml).toContain('불량을 양품으로 오분류한 모델입니다');
  const dlgTable = dlgHtml.match(/<table class="data-table dd-table">[\s\S]*?<\/table>/)?.[0] ?? '';
  expect(dlgTable).toContain('시험');

  it('R657: 불량을 양품으로 오분류해 경고한 지정 창 비교표가 두 모델의 오분류 차이를 지우지 않는다', () => {
    expect(dlgTable).toContain('오분류');
  });
});

describe('C. 누름: 재평가 중 다시 그림으로 첫 누름의 잠금과 요청 키가 끊김', () => {
  it('R652: 평가 재실행 중 예상 응답이 도착해 단추가 바뀌면 새 단추도 꺼져 있고 두 번째 요청은 나가지 않는다', async () => {
    const keysSent: string[] = [];
    const pressApi = {
      capabilities: { inspection: true },
      evaluations: {
        run: (
          _projectId: string,
          _modelId: string,
          _onStage: unknown,
          _region: unknown,
          idempotencyKey?: string,
        ) => {
          keysSent.push(idempotencyKey ?? 'missing');
          return new Promise(() => {});
        },
      },
    } as unknown as Api;
    const project = {
      id: 'p',
      task: 'goodbad',
      classificationMode: 'inspection',
      normalLabel: '양품',
      latestModelId: 'm',
      activeModelId: 'm',
      access: { role: 'manager', actions: ['read', 'operate'], canDesignate: false },
    } as unknown as Project;
    const qc = cache();
    qc.setQueryData(keys.project('p'), project);
    qc.setQueryData(keys.models('p'), {
      items: [{ id: 'm', displayName: 'm', model: 'fast', createdAt: '2026-12-29', metrics: {} }],
      activeModelId: 'm',
    });
    const pair = (
      <>
        <EvaluationFilesNotice
          projectId="p"
          modelId="m"
          facts={{ status: 'other', canReevaluate: true }}
          reevaluate
        />
        <ApplyBar projectId="p" />
      </>
    );

    pressed.capturing = true;
    pressed.buttons.length = 0;
    try {
      render(qc, pressApi, pair);
      const first = pressed.buttons.find((b) => b.text === '현재 기준으로 다시 평가');
      expect(first).toBeDefined();
      first!.click();
      await vi.waitFor(() => expect(keysSent).toHaveLength(1));

      qc.setQueryData(routingForecastKey('p', 'm'), {
        modelId: 'm',
        held: true,
        modelUse: unknownUse,
      });
      pressed.buttons.length = 0;
      render(qc, pressApi, pair);
      const second = pressed.buttons.find((b) => /다시 평가/.test(b.text));
      expect(second).toBeDefined();
      // 새로 나온 단추도 진행 중인 평가를 알고 꺼져 있다
      expect(second!.disabled).toBe(true);
      second!.click();
      await new Promise((done) => setTimeout(done, 20));
    } finally {
      pressed.capturing = false;
    }

    expect(keysSent).toHaveLength(1);
  });
});

describe('D. 보는 사람: 검사자와 조회자의 결과 화면', () => {
  const inspectorProject = {
    id: 'p',
    name: '점검',
    task: 'goodbad',
    classificationMode: 'inspection',
    normalLabel: '양품',
    latestModelId: 'm',
    activeModelId: 'm',
    reached: ['result'],
    access: {
      role: 'inspector',
      actions: ['read', 'inspect', 'review', 'export'],
      canDesignate: false,
    },
  } as unknown as Project;
  const resultsData = {
    selection: { modelId: 'm', trial: false },
    headline: { before: '', highlight: '요약', after: '' },
    facts: [{ text: '과거 수치', tone: 'ok' }],
    advice: '',
    wrong: [],
    metrics: [],
    score: null,
    tally: { total: 10, ok: 10, ng: 0, review: 0 },
    evaluationFacts: { split: 'test', total: 10, defects: 0, missed: 0 },
  } as unknown as Results;
  const qc = cache();
  qc.setQueryData(keys.project('p'), inspectorProject);
  qc.setQueryData(keys.models('p'), {
    items: [{ id: 'm', displayName: 'm', model: 'fast', createdAt: '2026-12-29', metrics: {} }],
    activeModelId: 'm',
  });
  qc.setQueryData(keys.results('p'), resultsData);
  qc.setQueryData(routingForecastKey('p', 'm'), { modelId: 'm', held: true });

  const viewApi = { site: {}, capabilities: { inspection: true } } as unknown as Api;
  const managerHtml = render(
    qc,
    viewApi,
    <ReviewView project={inspectorProject} results={resultsData} />,
  );
  const inspectorHtml = renderToStaticMarkup(
    <MemoryRouter initialEntries={['/p/p/result']}>
      <ApiProvider api={viewApi}>
        <QueryClientProvider client={qc}>
          <Routes>
            <Route
              path="/p/:projectId/*"
              element={
                <ProjectRoute>
                  <div />
                </ProjectRoute>
              }
            />
          </Routes>
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
  expect(managerHtml).toContain('평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.');

  it('R659: 불량 사진이 0장인 평가를 검사자 결과 화면이 합격 후보 확인으로만 말하지 않는다', () => {
    expect(inspectorHtml).toContain('평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.');
    // 쓸 수 있다고 하지 않은 모델의 옛 수치는 합격 색이 아니다
    expect(inspectorHtml).toContain('과거 수치');
    expect(inspectorHtml).not.toMatch(/<li class="ok">/);
  });
});
