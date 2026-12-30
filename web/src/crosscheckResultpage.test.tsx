import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, keys, type Api, type Project } from './api';
import { routingForecastKey, type RoutingForecast } from './api/routingForecast';
import { ProjectRoute } from './screens/access/ProjectRoute';
import { EvaluationFilesNotice } from './screens/result/EvaluationOrientationNotice';
import { evidenceSummary } from './screens/result/PassEvidence';
import { evidence } from './messages.evidence';
import { DecisionStrip } from './screens/result/DecisionStrip';
import { ForecastStatus, ForecastView, ReviewEstimate } from './screens/result/RoutingForecast';
import { ThresholdPreviewCard } from './screens/result/ThresholdPreview';

const project = {
  id: 'p',
  task: 'goodbad',
  activeModelId: 'm',
  normalLabel: 'good',
  classificationMode: 'inspection',
  access: { role: 'inspector', actions: ['read', 'inspect', 'review', 'export'] },
} as unknown as Project;

function render(body: React.ReactNode, forecast: object, preview?: object) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(keys.project('p'), project);
  client.setQueryData(keys.models('p'), { activeModelId: 'm', items: [] });
  client.setQueryData(routingForecastKey('p', 'm'), forecast);
  if (preview) client.setQueryData(['evaluationCharts', 'p', 'm'], { modelId: 'm', preview });
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>{body}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

// 합격선이 없으면 양품으로 본 불량은 확신도와 무관하게 센다.
const preview = {
  task: 'classification',
  split: 'val',
  stricter: 'higher',
  currentThreshold: 0.6,
  selectedThreshold: 1,
  currentDefectThreshold: 0.6,
  defectThreshold: 0.6,
  adjustable: false,
  fixedReason: 'training_cutoff',
  source: 'training',
  normalLabels: ['good'],
  automaticPassHeld: true,
  zeroMissThreshold: null,
  photos: [{ photoId: null, truth: 'bad', defective: true, predicted: 'good', score: 0.55 }],
  sweep: [
    {
      threshold: 0.6,
      opened: null,
      test: null,
      passCandidateDefects: 1,
      held: {
        total: 1,
        good: 0,
        defects: 1,
        missed: 0,
        rejected: 0,
        review: 1,
        reviewGood: 0,
        reviewDefect: 1,
      },
    },
  ],
};
const chart = render(
  <ThresholdPreviewCard project={project} decided={{ missed: 1 }} />,
  {},
  preview,
);

it('같은 미리 보기에서 실제 재검은 한 장이고 시험 기록은 미측정이다', () => {
  expect(chart).toContain('aria-label="재검 1장');
  expect(chart).toContain('따로 둔 시험 사진의 판정 기록이 없어 놓친 불량은 미측정');
});

it('P1 합격선이 없으면 서버가 센 검증 놓침 1장을 유지한다', () => {
  expect(chart).toContain('aria-label="놓친 불량 1장');
});

const retest = {
  modelId: 'm',
  held: true,
  auditPercent: 10,
  modelUse: { good: 5, defects: 5, code: 'usable' },
  evaluation: {
    split: 'test',
    photos: 10,
    good: 0,
    passed: 5,
    rejected: 5,
    review: 0,
    rejectSample: 0.5,
    personShare: 0.05,
  },
} as unknown as RoutingForecast;

const full = render(<ForecastView forecast={retest} variant="full" titleId="forecast" />, retest);
const estimated = render(<ReviewEstimate project={project} />, retest);
it('재평가 뒤에도 전체 내역과 예상량이 표시된다', () => {
  expect(full).toContain('불합격 5장');
  expect(estimated).toContain('사람이 얼마나 확인하는가');
});

it.fails('P3 자동 합격을 닫은 운영 예상에 재평가 합격 5장을 그대로 내지 않는다', () => {
  expect(full).not.toContain('자동 합격 5장');
});

it.fails('P4 양품 5장의 정답 정보가 행에 없다는 이유로 양품이 없다고 말하지 않는다', () => {
  expect(estimated).not.toContain('시험 사진에 양품이 없어');
});

const unfit = {
  modelId: 'm',
  held: true,
  auditPercent: 10,
  modelUse: {
    code: 'not_usable',
    name: '검사 부적합',
    defects: 5,
    missed: 3,
    good: 5,
    split: 'test',
    total: 10,
    sentence: '이 모델로 검사하지 마십시오. 불량 5장 중 3장을 놓쳤습니다.',
  },
  evaluation: {
    split: 'test',
    photos: 10,
    good: 5,
    passed: 0,
    rejected: 2,
    review: 8,
    rejectSample: 0,
    personShare: 0.8,
  },
};
const inspection = render(
  <>
    <DecisionStrip project={project} verdict="caution" missed={{ defects: 5, missed: 3 }} />
    <ReviewEstimate project={project} />
  </>,
  unfit,
);

it('검사자에게도 부적합 사유와 재검 예상량이 남는다', () => {
  expect(inspection).toContain('불량 5장 중 3장을 놓쳤습니다.');
  expect(inspection).toContain('이 모델로 검사하지 마십시오.');
  expect(inspection).toContain('약 800장');
});

it('P5 표본에 들지 않은 불합격이 둘이면 전수 확인이라고 말하지 않는다', () => {
  expect(inspection).not.toContain('모든 사진을 사람이 확인합니다.');
});

function reader(role: 'viewer' | 'inspector', change: string, reason: string) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const access = role === 'viewer' ? { role, actions: ['read'] } : project.access;
  const masked = change === 'region';
  const again = {
    status: 'inputs',
    change,
    photos: masked ? 0 : 1,
    unread: 0,
    canReevaluate: !masked,
  };
  client.setQueryData(keys.project('p'), { ...project, name: '평가', reached: ['result'], access });
  client.setQueryData(keys.models('p'), {
    activeModelId: 'm',
    items: [{ id: 'm', displayName: '평가 모델', metrics: {} }],
  });
  client.setQueryData(keys.results('p'), {
    selection: { modelId: 'm', trial: false },
    evaluationRequired: again,
    evaluationOrientation: again,
    headline: { before: '', highlight: '지난 수치', after: '' },
    passEvidence: { modelId: 'm', reason },
  });
  client.setQueryData(routingForecastKey('p', 'm'), {
    modelId: 'm',
    held: true,
    evaluationOrientation: again,
    ...(masked
      ? { regionHold: 'inspection_region_hidden', regionMismatch: 'held' }
      : { holdReason: reason }),
  });
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={['/p/p/result']}>
      <ApiProvider api={{ site: {}, capabilities: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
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
}

for (const role of ['inspector', 'viewer'] as const) {
  const masked = reader(role, 'region', 'inspection_region_hidden');
  const stopped = reader(role, 'photos', 'confirmed_pass_miss');
  it(`${role} 재평가 전에는 옛 수치를 빼고 합격 후보 확인을 한 번 알린다`, () => {
    for (const page of [masked, stopped]) {
      expect(page).toContain('이전 평가 수치는 현재 검사 성능을 나타내지 않습니다.');
      expect(page).not.toContain('지난 수치');
      expect(page.split('합격 후보는 사람이 확인합니다.')).toHaveLength(2);
    }
    expect(masked).toContain('이전 검사 영역');
  });
  it(`P6 ${role} 영역을 바꾸며 가린 곳이 생기면 모델이 볼 수 없다고 알린다`, () => {
    expect(masked).toContain('가린 곳의 불량은 모델이 볼 수 없습니다.');
  });
  it(`P7 ${role} 평가가 오래되어도 현장에서 확인된 놓침을 알린다`, () => {
    expect(stopped).toContain('합격 후보에서 불량을 확인했습니다.');
  });
  it(`P8 ${role} 시험 사진이 없어 다시 평가할 수 없으면 다음 조치를 말한다`, () => {
    expect(masked).toMatch(/다시 평가할 시험 사진이 없|다시 학습하십시오/);
  });
}

it('기록 정리 중인 예상량에는 재시도가 있고 다른 파일로 평가한 결과에는 시험 사진 없음을 알린다', () => {
  const status = render(
    <>
      <ForecastStatus
        query={
          { isFetching: false, isError: true, preparing: true } as Parameters<
            typeof ForecastStatus
          >[0]['query']
        }
      />
      <EvaluationFilesNotice
        projectId="p"
        modelId="m"
        facts={{ status: 'other', canReevaluate: false }}
        reevaluate
      />
    </>,
    {},
  );
  expect(status).toContain('이전 결정 기록을 정리하는 중입니다.');
  expect(status).toContain('다시 시도');
  expect(status).toContain('지금의 모델 파일로 한 것이 아닙니다.');
  expect(status).toContain('다시 평가할 시험 사진이 없습니다.');
});

it('현장 놓침의 근거와 첫 알림을 남기고 자동 합격을 닫았다고 쓰지 않는다', () => {
  const summary = evidenceSummary(
    { reason: 'confirmed_pass_miss' } as Parameters<typeof evidenceSummary>[0],
    (name) => name,
  );
  expect(summary).toContain('합격 후보에서 불량을 확인했습니다.');
  for (const notice of [evidence.notice.goodOnlyFirstMiss, evidence.notice.closedByMiss]) {
    const message = notice('평가', undefined, false);
    expect(message).toContain('놓친 불량이 확인되었습니다.');
    expect(message).not.toContain('닫았습니다');
  }
});
