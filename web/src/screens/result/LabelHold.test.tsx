import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type EvaluationOrientation, type Project } from '../../api';
import { routingForecastKey } from '../../api/routingForecast';
import { fieldLimit, standingHolds } from '../../messages.evidence';
import { ApplyBar } from './ApplyBar';
import { DecisionStrip } from './DecisionStrip';
import { EvaluationOrientationNotice } from './EvaluationOrientationNotice';
import { ThresholdPreviewCard } from './ThresholdPreview';

function result(reason: string, label?: string, access?: Project['access']) {
  const project = {
    id: 'p',
    task: 'goodbad',
    classificationMode: 'inspection',
    normalLabel: label,
    latestModelId: 'm',
    ...(access ? { access } : {}),
  } as Project;
  const client = new QueryClient();
  client.setQueryData(['project', 'p'], project);
  client.setQueryData(['models', 'p'], { items: [], activeModelId: null });
  client.setQueryData(['evaluationCharts', 'p', 'm'], { previewUnavailable: reason });
  client.setQueryData(routingForecastKey('p', 'm'), { held: true, holdReason: reason });
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <DecisionStrip
            project={project}
            verdict="held"
            missed={null}
            actions={<ApplyBar projectId="p" missed={0} />}
          />
          <ThresholdPreviewCard project={project} decided={{}} />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

it('양품 이름표가 없는 프로젝트에는 지정할 곳을 알린다', () => {
  expect(result('no_normal_label')).toContain('사진과 이름표에서 양품 이름표를 먼저 지정하십시오');
});

it('모델에 현재 양품 이름표가 없으면 첫 카드와 점수 분포 모두 다시 학습하도록 안내한다', () => {
  const html = result('normal_label_changed', '새 양품');
  expect(html.split('판정 기준과 점수 분포')[0]).toContain('다시 학습하십시오');
  expect(html.split('판정 기준과 점수 분포')[1]).toContain('다시 학습하십시오');
  expect(html).not.toContain('근거가 아직 모자랍니다');
});

it('읽기만 하는 사람에게는 이름표를 정하거나 학습하라고 시키지 않고 담당자가 할 일을 말한다 (V7)', () => {
  const access = { actions: ['read'], canDesignate: false } as unknown as Project['access'];
  for (const [reason, who] of [
    ['normal_label_changed', '담당자가 현재 양품 이름표로 다시 학습해야 합니다.'],
    ['normal_label_required', '담당자가 사진과 이름표에서 양품 이름표를 먼저 지정해야 합니다.'],
  ] as const) {
    const card = result(reason, '새 양품', access).split('판정 기준과 점수 분포')[0]!;
    expect(card).toContain(who);
    expect(card).not.toMatch(/(학습|지정)하십시오/);
    expect(standingHolds([reason]).join()).toContain('담당자가');
    expect(standingHolds([reason]).join()).not.toMatch(/(학습|지정)하십시오/);
    expect(fieldLimit(reason, false, undefined, false)).not.toMatch(/(학습|지정)하십시오/);
  }
});

it('첫 카드에서 지정할 수 있어도 모든 사진을 사람이 확인하는 까닭을 알린다', () => {
  const readiness = result('normal_label_changed', '새 양품').split(
    'id="operating-preparation"',
  )[1];
  expect(readiness).toContain('운영 모델로 지정…');
  expect(readiness).toContain('현재 양품 이름표가 없어 모든 사진을 사람이 확인합니다');
});

it('재검량을 예측할 수 없는 프로젝트에는 양품 이름표 지정을 안내한다', () => {
  const html = result('normal_label_required');
  expect(html.split('판정 기준과 점수 분포')[0]).toContain(
    '사진과 이름표에서 양품 이름표를 먼저 지정하십시오',
  );
  expect(html).not.toContain('양품 이름표가 바뀌어');
  expect(html).not.toContain('다시 학습하십시오');
});

it.each([
  [
    '다시 평가할 수 있으면 안내의 다시 평가',
    {},
    ['현재 기준으로 다시 평가'],
    '다시 평가 필요.',
    '다시 평가하십시오',
    '담당자가 다시 평가해야 합니다.',
  ],
  [
    '시험 사진이 없어 다시 평가할 수 없으면 다시 학습',
    { canReevaluate: false },
    ['고급 학습으로 다시 학습'],
    '다시 학습 필요.',
    '다시 평가할 시험 사진이 없으므로 다시 학습하십시오.',
    '다시 평가할 시험 사진이 없어 담당자가 다시 학습해야 합니다.',
  ],
  [
    '서버가 확인하는 동안에는 없음',
    { status: 'unknown', change: null, canReevaluate: false, checking: true },
    [],
    '방향 확인 중.',
    '확인은 자동으로 진행되며',
    '확인은 자동으로 진행되며',
  ],
  [
    '다시 평가한 기록이 있으면 그 기록',
    { reevaluatedAt: '2026-12-23T00:00:00+00:00' },
    ['평가 기록 확인'],
    '다시 평가 필요.',
    '평가 기록에 있습니다',
    '평가 기록에 있습니다',
  ],
])('카드의 채운 단추는 카드가 권한 일이다: %s', (_, over, filled, headline, said, told) => {
  const facts = {
    status: 'inputs',
    change: 'good',
    photos: 0,
    unread: 0,
    canReevaluate: true,
    ...over,
  } as EvaluationOrientation & { reevaluatedAt?: string };
  const project = {
    id: 'p',
    task: 'goodbad',
    classificationMode: 'inspection',
    normalLabel: '새 양품',
    latestModelId: 'm',
  } as Project;
  const viewer = {
    ...project,
    access: { actions: ['view'], canDesignate: false },
  } as unknown as Project;
  const client = new QueryClient();
  client.setQueryData(['project', 'p'], project);
  client.setQueryData(['models', 'p'], {
    items: [{ id: 'm', createdAt: '2026-12-22T00:00:00Z', metrics: {} }],
    activeModelId: null,
  });
  client.setQueryData(routingForecastKey('p', 'm'), { held: true, evaluationOrientation: facts });
  const api = { capabilities: { inspection: true }, site: {}, evaluations: () => undefined };
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api as unknown as Api}>
        <QueryClientProvider client={client}>
          <EvaluationOrientationNotice projectId="p" modelId="m" facts={facts} />
          <DecisionStrip
            project={project}
            verdict="held"
            missed={{ missed: 3, defects: 9 }}
            actions={<ApplyBar projectId="p" missed={3} />}
          />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
  const primary = [...html.matchAll(/<button[^>]*class="[^"]*primary[^"]*"[^>]*>([^<]*)</g)];
  expect(primary.map((m) => m[1])).toEqual(filled);
  const card = html.split('data-testid="decision-strip"')[1]!;
  expect(card).toContain(`>${headline}</strong>`);
  expect(card).toContain(said);
  expect(html).toContain('폴더 검사 시작');

  // 학습할 수 없는 사람에게는 같은 제목을 보이되 시키지 않고 누가 하는지 말한다 (R745)
  const read = renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api as unknown as Api}>
        <QueryClientProvider client={client}>
          <EvaluationOrientationNotice projectId="p" modelId="m" facts={facts} readOnly />
          <DecisionStrip project={viewer} verdict="held" missed={{ missed: 3, defects: 9 }} />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
  const readCard = read.split('data-testid="decision-strip"')[1]!;
  expect(readCard).toContain(`>${headline}</strong>`);
  expect(readCard).toContain(told);
  expect(read).not.toMatch(/다시 (학습|평가)하십시오/);
});
