import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { Route, Routes, StaticRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, type Api, type Project, type Reevaluation } from '../../api';
import { keys } from '../../api/hooks';
import { record as M } from '../../messages.record';
import { ProjectRoute } from './ProjectRoute';

const change = {
  modelId: 'm',
  running: false,
  active: true,
  added: 0,
  removed: 0,
  edited: 2,
  splitOnlyCount: 0,
  count: 2,
};
const again: Reevaluation = {
  id: 'r',
  modelId: 'm',
  evaluatedBy: 'lead',
  evaluatedAt: 1_766_500_000,
  originalTotal: 40,
  evaluated: 40,
  excluded: 0,
  exclusions: {},
  coverage: 1,
  partial: false,
  metrics: { total: 40, missed: 1, falseRejects: 2, review: 3 },
};

/** 역할이 있는 사람이 여는 결과 화면 전체를 저장된 응답으로 그린다. */
function page(
  role: 'inspector' | 'viewer' | 'labeller',
  { changes = [] as (typeof change)[], evaluations = [] as Reevaluation[], legacy = false } = {},
) {
  const actions = { inspector: ['read', 'inspect'], viewer: ['read'], labeller: ['read', 'label'] };
  const project = {
    id: 'p',
    name: '결과',
    task: 'goodbad',
    status: 'trained',
    activeModelId: 'm',
    latestModelId: 'm',
    reached: [],
    access: { role, actions: actions[role] },
  } as unknown as Project;
  const model = {
    id: 'm',
    displayName: '분류 경량형',
    validationOnly: false,
    manifestDigest: legacy ? null : 'saved',
    legacyModel: legacy,
    metrics: { test: { total: 40 } },
  };
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(keys.project('p'), project);
  client.setQueryData(keys.models('p'), { items: [model], activeModelId: 'm' });
  client.setQueryData(keys.results('p'), {
    headline: { before: '불량 20장 중 ', highlight: '0장', after: '을 놓쳤습니다.' },
    facts: [{ text: '과검출 1장', tone: 'muted' }],
  });
  client.setQueryData(['inputChanges', 'p'], changes);
  client.setQueryData(['reevaluations', 'p', 'm'], evaluations);
  const api = {
    capabilities: {},
    site: {},
    getInputChanges: async () => changes,
    evaluations: { list: async () => evaluations },
  } as unknown as Api;
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>
        <StaticRouter location="/p/p/result">
          <Routes>
            <Route path="/p/:projectId/*" element={<ProjectRoute>담당자 화면</ProjectRoute>} />
          </Routes>
        </StaticRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  client.clear();
  return html;
}

describe.each(['inspector', 'viewer', 'labeller'] as const)('%s의 결과 화면', (role) => {
  it('학습 뒤 이름표가 바뀌면 수치 바로 위에 학습 당시 이름표의 값이라고 적는다', () => {
    const html = page(role, { changes: [change] });
    expect(html).not.toContain('담당자 화면');
    expect(html).toContain('불량 20장 중 ');
    expect(html).toContain(`<b>${M.originalLabels}</b><span>${M.changedSince(change)}</span>`);
    expect(html.indexOf(M.originalLabels)).toBeLessThan(html.indexOf('불량 20장 중 '));
    expect(html).not.toContain(M.lastReview);
    expect(html).not.toContain('href="#model-evaluation-');
  });

  it('다시 평가한 결과가 있으면 담당자의 화면과 같은 문구로 함께 적는다', () => {
    const html = page(role, { changes: [change], evaluations: [again] });
    expect(html).toContain('학습 후 사진 2장의 이름표나 파일이 바뀌었습니다.');
    expect(html).toContain(M.testUse(40, 40));
    expect(html).toContain('놓친 불량 1장 · 과검출 2장 · 사람이 확인할 사진 3장');
  });

  it('바뀐 사진이 없거나 학습 자료 기록이 없는 이전 모델이면 아무것도 더하지 않는다', () => {
    expect(page(role)).not.toContain(M.originalLabels);
    expect(page(role, { changes: [change], legacy: true })).not.toContain(M.originalLabels);
  });
});

describe('보고서의 첫 장과 같은 변경 문장', () => {
  // backend/tests/test_papers_first_page_2026_12_24.py의 목록과 같다.
  it.each([
    [{ added: 3, removed: 0, edited: 0, splitOnlyCount: 0 }, '사진 3장이 추가되었습니다.'],
    [{ added: 0, removed: 3, edited: 0, splitOnlyCount: 0 }, '사진 3장이 삭제되었습니다.'],
    [
      { added: 0, removed: 0, edited: 3, splitOnlyCount: 3 },
      '사진 3장의 학습·평가 배정만 바뀌었습니다.',
    ],
    [
      { added: 0, removed: 0, edited: 3, splitOnlyCount: null },
      '사진 3장의 학습 자료가 바뀌었습니다.',
    ],
    [
      { added: 0, removed: 0, edited: 3, splitOnlyCount: 0 },
      '사진 3장의 이름표나 파일이 바뀌었습니다.',
    ],
    [
      { added: 1, removed: 1, edited: 3, splitOnlyCount: 1 },
      '사진 5장이 바뀌었습니다(추가 1장 · 삭제 1장 · 이름표나 파일 변경 2장 · 학습·평가 배정만 변경 1장).',
    ],
  ])('%j', (parts, words) => {
    const count = parts.added + parts.removed + parts.edited;
    expect(M.changedSince({ ...parts, count })).toBe(`학습 후 ${words}`);
  });
});
