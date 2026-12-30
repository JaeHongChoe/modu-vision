import { QueryClient, QueryClientProvider, type UseQueryResult } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type ModelList, type Project } from '../../api';
import { routingForecastKey } from '../../api/routingForecast';
import type { DenseReading } from '../../domain/denseReading';
import { decisionLimits, inspectionBlock, pretrainedForbids } from '../../domain/nextStep';
import { decisionVerdict } from '../../domain/resultDecision';
import { STANDINGS, type Standing } from '../../domain/standing';
import { ModelsPanel } from '../train/ModelsPanel';
import { ApplyBar } from './ApplyBar';
import { DecisionStrip } from './DecisionStrip';

// 조건을 둘씩 겹쳐 실제 화면을 그린다. 순서는 금지, 보류, 사용 범위의 제한, 주의다 (V1, V16).
const rank = (standing: Standing) => STANDINGS.indexOf(standing as (typeof STANDINGS)[number]);
const pairs = <T,>(all: T[]) => all.flatMap((a, i) => all.slice(i).map((b) => [a, b] as const));
const plain = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

function draw(client: QueryClient, page: JSX.Element) {
  const api = {
    capabilities: { inspection: true },
    evaluations: {},
    site: {},
  } as unknown as Api;
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api}>
        <QueryClientProvider client={client}>{page}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}
const cache = () => new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });

const judged = {
  code: 'usable',
  name: '평가 통과',
  sentence: '현재 기준으로 평가에서 놓친 불량이 없습니다.',
  action: '',
  defects: 20,
  good: 13,
  missed: 0,
  wrongClasses: [],
  short: [],
  step: 'inspect',
};
const reading = {
  pretrained: 'used',
  recall: null,
  photoWeak: false,
  next: null,
} as unknown as DenseReading;

interface Case {
  name: string;
  standing: Standing;
  /** 이 조건이 가장 무거울 때 카드에 있어야 하는 말 */
  says: string;
  use?: object;
  answer?: object;
  dense?: object;
}
const BAN = '이 모델로 검사하지 마십시오.';
const again = {
  regionMismatch: 'evaluated',
  regionEvaluation: {
    evaluationId: 'e',
    originalTotal: 33,
    evaluated: 33,
    defectPhotos: 20,
    missed: 11,
  },
};
const cases: Case[] = [
  {
    name: '서버의 금지',
    standing: 'forbidden',
    says: BAN,
    use: {
      code: 'not_usable',
      name: '검사 부적합',
      sentence: `${BAN} 불량 20장 중 11장을 놓쳤습니다.`,
      action: '고급 학습에서 다시 학습하십시오.',
      missed: 11,
      step: 'advanced',
    },
  },
  { name: '위치를 찾는 비율', standing: 'forbidden', says: BAN, dense: { recall: 'low' } },
  {
    name: '사전 학습 파일 없음',
    standing: 'forbidden',
    says: BAN,
    dense: { pretrained: 'file_missing', next: 'pretrainedFile' },
  },
  { name: '박스 한도', standing: 'forbidden', says: BAN, dense: { next: 'boxLimit' } },
  {
    name: '가린 영역',
    standing: 'held',
    says: '가린 곳의 불량은 모델이 볼 수 없습니다.',
    answer: { regionHold: 'inspection_region_hidden', ...again },
  },
  {
    name: '바뀐 영역',
    standing: 'held',
    says: '학습할 때와 검사 영역이 다릅니다.',
    answer: { regionHold: 'inspection_region_changed', ...again },
  },
  {
    name: '학습 뒤 더한 이름표',
    standing: 'held',
    says: '이름표',
    answer: { holdReason: 'label_added_after_training' },
  },
  {
    name: '바뀐 양품 이름표',
    standing: 'held',
    says: '양품 이름표',
    answer: { holdReason: 'normal_label_changed' },
  },
  {
    name: '다시 평가',
    standing: 'held',
    says: '다시 평가 필요.',
    answer: {
      evaluationOrientation: { status: 'inputs', photos: 0, unread: 0, canReevaluate: true },
    },
  },
  {
    name: '사전 학습 꺼짐',
    standing: 'limited',
    says: '비운영 검사만 가능합니다.',
    dense: { pretrained: 'disabled' },
  },
  {
    name: '서버에서 사전 학습 꺼짐',
    standing: 'limited',
    says: '비운영 검사만 가능합니다.',
    dense: { pretrained: 'server_disabled' },
  },
  {
    name: '놓친 불량',
    standing: 'warned',
    says: '불량 20장 중 4장을 놓쳤습니다.',
    use: {
      code: 'misses',
      name: '놓침 있음',
      sentence: '불량 20장 중 4장을 놓쳤습니다.',
      missed: 4,
      step: 'misses',
    },
  },
  {
    name: '적은 사진',
    standing: 'warned',
    says: '사진이 적어 판단할 수 없습니다.',
    use: { code: 'too_few', name: '사진 부족', sentence: '판단할 수 없습니다.', step: 'photos' },
  },
];

function strip(one: Case, two: Case) {
  const dense = { ...reading, ...one.dense, ...two.dense } as DenseReading;
  // 서버는 지금의 평가를 판단하지 못할 때 판단을 보내지 않는다. 놓친 불량이 있다는 판단만 다시 평가와 함께 온다.
  const use = { ...judged, ...two.use, ...one.use };
  const client = cache();
  const project = {
    id: 'p',
    task: 'detection',
    classificationMode: 'inspection',
    latestModelId: 'm',
    activeModelId: null,
    access: { role: 'manager', actions: ['read', 'operate'], canDesignate: true },
  } as unknown as Project;
  client.setQueryData(['project', 'p'], project);
  client.setQueryData(['models', 'p'], {
    activeModelId: null,
    items: [{ id: 'm', displayName: 'm', model: 'fast', createdAt: 1, metrics: {} }],
  });
  client.setQueryData(routingForecastKey('p', 'm'), {
    modelId: 'm',
    held: true,
    ...two.answer,
    ...one.answer,
    modelUse:
      one.name === '다시 평가' || two.name === '다시 평가'
        ? use.code === 'not_usable'
          ? use
          : null
        : use,
  });
  // 부르는 화면(ReviewView, SegmentationReview, ProjectRoute)과 같은 함수로 조건을 만든다
  return draw(
    client,
    <DecisionStrip
      project={project}
      verdict={decisionVerdict({
        forbidden: inspectionBlock(dense) !== null || pretrainedForbids(dense),
        missed: use.missed,
        held: true,
      })}
      missed={{ missed: use.missed, defects: use.defects }}
      {...decisionLimits(dense)}
      actions={<ApplyBar projectId="p" missed={use.missed} reading={dense} />}
    />,
  );
}

it('두 조건이 겹치면 첫 카드는 언제나 더 무거운 것을 말한다', () => {
  const wrong: string[] = [];
  let drawn = 0;
  for (const [one, two] of pairs(cases)) {
    // 한 답에 서버의 판단은 하나다. 같은 칸을 서로 다르게 채우는 두 보류나 두 판단은 겹칠 수 없다.
    if (one !== two && ((one.use && two.use) || (one.answer && two.answer))) continue;
    if (one !== two && one.dense && two.dense && one.standing !== two.standing) {
      // 위치 부족과 꺼진 사전 학습은 실제로 겹친다. 파일 없음과 꺼짐은 한 값이라 겹치지 않는다.
      if (one.name === '사전 학습 파일 없음') continue;
    }
    drawn += 1;
    const top = rank(one.standing) <= rank(two.standing) ? one : two;
    const html = strip(one, two);
    const text = plain(html);
    const big = plain(html.split('class="decision-verdict"')[1]!.split('</strong>')[0]!);
    const problems = [
      text.includes(top.says) || '무거운 말이 없음',
      (top.standing === 'limited') === big.includes('비운영 검사만') || '큰 글자의 제한',
      top.standing === 'limited' || !text.includes('시험할 수 있습니다') || '시험 안내',
      top.standing !== 'forbidden' || !text.includes('비운영 검사만') || '금지 옆의 제한',
      top.standing !== 'forbidden' || html.includes('is-bad') || '금지의 색',
      top.standing !== 'forbidden' || !text.includes('폴더 검사 시작') || '금지 옆의 검사 단추',
      top.standing === 'forbidden' || !text.includes(BAN) || '금지가 아닌 금지',
    ].filter((p) => p !== true);
    if (problems.length) wrong.push(`${one.name} + ${two.name}: ${problems.join(', ')} | ${text}`);
  }
  expect(wrong).toEqual([]);
  expect(drawn).toBeGreaterThan(50);
});

it('모델 목록의 상태도 같은 순서로 하나를 고른다', () => {
  const listed: { standing: Standing; says: string; item: object }[] = [
    {
      standing: 'forbidden',
      says: '검사 부적합',
      item: { modelUse: { ...judged, code: 'not_usable', name: '검사 부적합', sentence: BAN } },
    },
    {
      standing: 'forbidden',
      says: '검사 부적합',
      item: { inspectionRefusal: { reason: 'few_located', message: BAN } },
    },
    {
      standing: 'held',
      says: '다시 평가 필요',
      item: { evaluationRequired: { status: 'inputs', photos: 0, unread: 0, canReevaluate: true } },
    },
    {
      standing: 'limited',
      says: '운영 모델 지정 불가',
      item: { pretrainedWeights: { used: false, reason: 'disabled' } },
    },
    {
      standing: 'warned',
      says: '놓침 있음',
      item: { modelUse: { ...judged, code: 'misses', name: '놓침 있음' } },
    },
    { standing: 'warned', says: '학습 확인 필요', item: { learningCheckFailed: true } },
  ];
  for (const [one, two] of pairs(listed)) {
    if (one !== two && 'modelUse' in one.item && 'modelUse' in two.item) continue;
    const top = rank(one.standing) <= rank(two.standing) ? one : two;
    const html = draw(
      cache(),
      <ModelsPanel
        project={{ id: 'p', task: 'detection' } as unknown as Project}
        models={
          {
            data: {
              activeModelId: null,
              items: [
                {
                  id: 'job_test_1',
                  name: '모델',
                  model: null,
                  createdAt: 1,
                  searchId: null,
                  metrics: { val: null, test: null },
                  splitDigest: 'one',
                  ...one.item,
                  ...two.item,
                },
              ],
            },
            isSuccess: true,
          } as unknown as UseQueryResult<ModelList>
        }
        catalogue={undefined}
      />,
    );
    const pills = html
      .split('<tbody>')[1]!
      .split('class="pill')
      .slice(1)
      .map((part) => plain('<i ' + part.split('</span>')[0]!).trim());
    const said = one.standing === two.standing ? [one.says, two.says] : [top.says];
    expect(said, `${one.says} + ${two.says}: ${pills.join()}`).toContain(pills[0]);
    expect(pills).toHaveLength(1);
  }
});
