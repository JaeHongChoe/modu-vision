import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ApiProvider, keys, type InspectionRow, type InspectionRun, type Project } from '../../api';
import { createFakeApi } from '../../api/fake';
import { release } from '../../messages.release';
import { RunStatus } from '../inspection/RunStatus';
import { RunView } from '../inspection/RunView';
import { InspectionDetail, LimitedRuns } from './ProjectRoute';

// 정적으로 그리면 조회가 끝난 때가 없다. 화면을 연 뒤에 목록을 받은 것으로 둔다.
vi.mock('@tanstack/react-query', async (original) => {
  const lib = await original<{ useQuery: (options: object) => object }>();
  return {
    ...lib,
    useQuery: (options: object) => ({ ...lib.useQuery(options), isFetchedAfterMount: true }),
  };
});

const project = {
  id: 'p1',
  name: '예',
  task: 'goodbad',
  classes: ['OK', 'NG'],
  normalLabel: 'OK',
  access: null,
} as unknown as Project;
const run = (over: Partial<InspectionRun>): InspectionRun => ({
  id: 'run-1',
  modelId: 'm',
  mode: 'inspection',
  classes: ['OK', 'NG'],
  state: 'running',
  total: 4,
  processed: 1,
  counts: { OK: 1 },
  reviewCount: 0,
  createdAt: '2026-12-26T01:00:00+00:00',
  folder: null,
  uploadedCount: 4,
  policyRevision: 'p'.repeat(64),
  policy: null,
  ...over,
});
const waitsForFile = {
  since: '2026-12-26T03:00:00Z',
  reason: 'full' as const,
  message: '관리자가 서버의 저장 공간을 확보해야 합니다.',
};
const watch = {
  folder: 'cam1',
  publication: 'settled',
  copyTo: null,
} as unknown as NonNullable<InspectionRun['watch']>;

// 가짜 서버에는 이 검사가 없으므로 내려받는 주소만 정해 둔다.
const api = Object.assign(createFakeApi(), { inspectionCsvUrl: () => '/results.csv' });

/** 담당자의 화면(RunView)과 검사자의 화면(InspectionDetail)을 같은 응답으로 그린다. */
function page(role: '담당자' | '검사자', data: InspectionRun, rows: InspectionRow[] = []) {
  const qc = new QueryClient();
  const actions = role === '담당자' ? ['inspect', 'operate', 'manage'] : ['inspect'];
  const p = {
    ...project,
    access: { role: role === '담당자' ? 'manager' : 'inspector', actions },
  } as unknown as Project;
  qc.setQueryData(keys.inspection('p1', 'run-1'), data);
  for (const word of ['REVIEW', 'NG', 'OK', 'all'])
    for (const order of ['id', 'defect'])
      qc.setQueryData([...keys.inspectionRows('p1', 'run-1', word), order, true], {
        pages: [
          {
            items: word === 'REVIEW' || word === 'all' ? rows : [],
            nextCursor: null,
            total: rows.length,
          },
        ],
        pageParams: [0],
      });
  const Page = role === '담당자' ? RunView : InspectionDetail;
  return renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <Page project={p} runId="run-1" />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
}

describe.each(['담당자', '검사자'] as const)('%s의 검사 화면', (role) => {
  it('결과를 저장하지 못해 기다리는 검사는 이유와 할 일을 말한다', () => {
    const html = page(role, run({ waitsForFile }));
    expect(html).toContain('서버 저장 공간 부족');
    expect(html).toContain('관리자가 서버의 저장 공간을 확보해야 합니다.');
    expect(page(role, run({}))).not.toContain('서버 저장 공간 부족');
  });

  it('실시간 검사가 기다리면 제목과 표지도 검사하는 중이라고 말하지 않는다', () => {
    const html = page(role, run({ watch, waitsForFile }));
    expect(html).toContain('저장 대기');
    for (const word of ['실시간으로 검사하는 중입니다', '받는 중', '>검사 중<'])
      expect(html).not.toContain(word);
  });

  it('번호가 바뀐 불합격 사진은 자른 목록이 아니라 전체 장수를 말한다', () => {
    const displacedRejects = Array.from({ length: 20 }, (_, at) => ({
      photoId: at + 1,
      name: `${at}.png`,
      at: '2026-12-26T03:00:00Z',
    }));
    const html = page(role, run({ displacedRejects, displacedRejectCount: 1000 }));
    expect(html).toContain('불합격으로 판정한 사진 1,000장');
    expect(html).toContain('그 밖에 980건이 더 있습니다.');
  });

  it('다른 사람의 불합격으로 보류한 합격은 누가 끝낼 수 있는지 역할로 말한다', () => {
    const held = { reviewCount: 1, counts: { REVIEW: 1 }, othersRejectCount: 1 };
    const html = page(role, run({ state: 'completed', processed: 4, ...held }));
    expect(html).toContain('같은 사진을 불합격으로 판정한 사람이 다시 합격으로 판정해야');
    expect(html).not.toContain('검사를 마쳤습니다');
    expect(html).not.toContain('재검으로 남은 사진이 없습니다');
  });

  it('다른 의견이나 확인할 수 없는 기록으로 보류한 합격만 남은 검사도 마쳤다고 하지 않는다', () => {
    const held = { reviewCount: 1, counts: { REVIEW: 1 }, unconfirmedPassCount: 1 };
    const data = run({ state: 'completed', processed: 4, ...held });
    const html = page(role, data);
    expect(html).toContain('재검 1장은 합격으로 판정했지만 두 번째 사람의 다른 의견이 남아 있거나');
    expect(html).not.toContain('검사를 마쳤습니다');
    expect(html).not.toContain('재검으로 남은 사진이 없습니다');
    expect(renderToStaticMarkup(<RunStatus run={data} />)).toContain('처리 완료 · 확인 대기');
    const others = page(role, { ...data, reviewCount: 2, othersRejectCount: 1 });
    expect(others).toContain('같은 사진을 불합격으로 판정한 사람이 다시 합격으로 판정해야');
    expect(others).toContain(
      '재검 1장은 합격으로 판정했지만 두 번째 사람의 다른 의견이 남아 있거나',
    );
  });
});

it.each(['담당자', '검사자'] as const)(
  '판정할 것이 남은 사진만 ‘확인’이고 나머지는 ‘보기’다: %s',
  (role) => {
    const photo = (id: number, over: Partial<InspectionRow>): InspectionRow => ({
      id,
      name: `${id}.png`,
      verdict: 'REVIEW',
      decision: null,
      reviewer: null,
      reviewedAt: null,
      decisionRevision: 0,
      ...over,
    });
    const html = page(role, run({ state: 'completed', processed: 4, reviewCount: 2 }), [
      photo(1, {}),
      photo(2, { decision: 'NG' }),
      photo(3, { decision: 'OK', needsReview: true, secondCheck: 'pending' }),
    ]);
    const action = (id: number) =>
      new RegExp(`data-inspection-row="${id}".*?<button[^>]*>([^<]*)</button></td></tr>`).exec(
        html,
      )?.[1];
    expect([1, 2, 3].map(action)).toEqual(['확인', '보기', '확인']);
  },
);

it.each([
  ['담당자', 1],
  ['담당자', 3],
  ['검사자', 1],
  ['검사자', 3],
] as const)(
  '자동 합격을 열지 않는다는 문장은 %s의 검사 화면에 한 번만 있다 (합격 후보 %i장)',
  (role, count) => {
    const rows = Array.from({ length: count }, (_, at) => ({
      id: at + 1,
      name: `${at + 1}.png`,
      verdict: 'REVIEW',
      reason: 'pass_candidate_held',
      decision: null,
      reviewer: null,
      reviewedAt: null,
      decisionRevision: 0,
    })) as InspectionRow[];
    const html = page(role, run({ state: 'completed', processed: 4, reviewCount: count }), rows);
    expect(html.split(release.automaticPass).length - 1).toBe(1);
  },
);

it('검사 목록은 기다리는 검사를 검사 중이라고 적지 않는다', () => {
  const list = (data: InspectionRun) => {
    const qc = new QueryClient();
    qc.setQueryData([...keys.inspections('p1'), 'available', 'history'], {
      items: [data],
      unreadable: [],
    });
    return renderToStaticMarkup(
      <QueryClientProvider client={qc}>
        <ApiProvider api={createFakeApi()}>
          <MemoryRouter>
            <LimitedRuns project={project} />
          </MemoryRouter>
        </ApiProvider>
      </QueryClientProvider>,
    );
  };
  expect(list(run({ waitsForFile }))).toContain('저장 대기');
  expect(list(run({ waitsForFile }))).not.toContain('검사 중<');
  expect(list(run({}))).toContain('검사 중<');
});
