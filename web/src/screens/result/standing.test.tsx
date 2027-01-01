import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { QueryClient, QueryClientProvider, type UseQueryResult } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type ModelList, type ModelListItem, type Project } from '../../api';
import { routingForecastKey } from '../../api/routingForecast';
import { ModelStanding } from '../../components/ModelStanding';
import { denseReading, type DenseReading } from '../../domain/denseReading';
import { decisionLimits, inspectionBlock, pretrainedForbids } from '../../domain/nextStep';
import { decisionVerdict } from '../../domain/resultDecision';
import { STANDINGS, type Standing } from '../../domain/standing';
import { ComparisonView } from '../train/ComparisonView';
import { ModelsPanel } from '../train/ModelsPanel';
import { ApplyBar } from './ApplyBar';
import { DecisionStrip } from './DecisionStrip';
import { DenseReadingView } from './DenseReading';
import { ModelNote } from './ModelNote';
import { OperatingState } from './OperatingState';

// 조건을 둘씩 겹쳐 실제 화면을 그린다. 순서는 금지, 보류, 사용 범위의 제한, 주의다 (V1, V16).
const rank = (standing: Standing) => STANDINGS.indexOf(standing as (typeof STANDINGS)[number]);
const pairs = <T,>(all: T[]) => all.flatMap((a, i) => all.slice(i).map((b) => [a, b] as const));
/** 합격의 초록: 표시나 카드의 색, 또는 합격의 말 */
const passes = (html: string) =>
  /class="[^"]*(?:\bis-ok\b|\bpill ok\b)/.test(html) || plain(html).includes('평가 통과');
const plain = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

function draw(client: QueryClient, page: JSX.Element, more: object = {}) {
  const api = {
    capabilities: { inspection: true },
    evaluations: {},
    site: {},
    ...more,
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
      // 걸리는 것이 있으면 합격의 말과 색은 카드 어디에도 없다 (V30).
      !passes(html) || '걸리는 것 옆의 합격',
    ].filter((p) => p !== true);
    if (problems.length) wrong.push(`${one.name} + ${two.name}: ${problems.join(', ')} | ${text}`);
  }
  expect(wrong).toEqual([]);
  expect(drawn).toBeGreaterThan(50);
});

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
it('모델 목록의 상태도 같은 순서로 하나를 고른다', () => {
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
    // 지금의 상태를 묻지 않는 줄은 저장한 평가의 판단이라고 적는다 (V46)
    const told = pills[0]?.replace(/^저장한 평가 · /, '');
    expect(said, `${one.says} + ${two.says}: ${pills.join()}`).toContain(told);
    expect(pills).toHaveLength(1);
    expect(passes(html), `${one.says} + ${two.says}`).toBe(false);
  }
});

const pill = (html: string) => html.match(/<span class="pill[^>]*>.*?<\/span>/)?.[0] ?? '';
const listedItem = (...facts: object[]) =>
  Object.assign(
    {
      id: 'm',
      name: '모델',
      model: null,
      createdAt: 1,
      searchId: null,
      metrics: { val: null, test: null },
      splitDigest: 'one',
    },
    ...facts,
  ) as ModelListItem;

it('운영 모델의 표시는 목록과 비교표와 결과 제목에서 같고, 금지·보류·제한 옆에서 초록이 아니다 (V28)', () => {
  const project = { id: 'p', task: 'detection', activeModelId: 'm' } as unknown as Project;
  for (const [one, two] of pairs([{ standing: 'clear' as const, says: '', item: {} }, ...listed])) {
    if (one !== two && 'modelUse' in one.item && 'modelUse' in two.item) continue;
    const item = listedItem(two.item, one.item);
    const models = {
      data: { items: [item], activeModelId: 'm' },
      isSuccess: true,
    } as unknown as UseQueryResult<ModelList>;
    const client = () => {
      const c = cache();
      c.setQueryData(['designations', 'p'], { items: [], activeModelId: 'm' });
      return c;
    };
    const count = { missed: 0, falseRejects: 0, review: 0, wrong: null, total: 8 };
    const row = { ...count, msPerPhoto: null, sizeBytes: 1 };
    const drawn = [
      draw(client(), <ModelsPanel project={project} models={models} catalogue={undefined} />).split(
        '<tbody>',
      )[1]!,
      draw(
        client(),
        <ComparisonView
          project={project}
          comparison={{
            split: 'test',
            splitDigest: 'd',
            usedForSelection: false,
            usedForPassPolicy: false,
            total: 8,
            photoIdsHash: 'same',
            rankingAllowed: false,
            models: [
              { modelId: 'm', ...row },
              { modelId: 'n', ...row },
            ],
          }}
          items={[item]}
          catalogue={undefined}
          activeModelId="m"
          onDesignate={() => {}}
          onReady={() => {}}
          onClose={() => {}}
        />,
      ).split('<tbody>')[1]!,
      draw(client(), <OperatingState project={project} modelId="m" item={item} />),
    ].map(pill);
    const name = `${one.says} + ${two.says}`;
    expect(new Set(drawn).size, `${name}: ${drawn.join(' | ')}`).toBe(1);
    expect(drawn[0], name).toContain('운영 중');
    const heaviest = [one.standing, two.standing]
      .filter((s) => s !== 'clear')
      .sort((a, b) => rank(a) - rank(b))[0];
    const heavy = heaviest !== undefined && heaviest !== 'warned';
    expect(drawn[0]!.includes('pill ok'), name).toBe(!heavy);
  }
});

it.each([
  ['가린 영역', { regionHold: 'inspection_region_hidden' }],
  ['바뀐 영역', { regionMismatch: 'held' }],
  ['바뀐 양품 이름표', { holdReason: 'normal_label_changed' }],
  ['정하지 않은 양품 이름표', { holdReason: 'normal_label_required' }],
  ['다시 평가', { evaluationOrientation: { status: 'inputs', canReevaluate: true } }],
])('결과 제목의 운영 모델 표시는 첫 카드의 보류와 함께 초록을 거둔다: %s', (_, answer) => {
  const client = cache();
  client.setQueryData(routingForecastKey('p', 'm'), { modelId: 'm', held: true, ...answer });
  const project = { id: 'p', task: 'detection', activeModelId: 'm' } as unknown as Project;
  const html = draw(
    client,
    <OperatingState project={project} modelId="m" item={listedItem({ modelUse: judged })} />,
  );
  expect(html).toContain('운영 중 · ');
  expect(passes(html)).toBe(false);
});

/**
 * 상태의 표 (V44). 한 줄이 한 상태이고, 낱말과 색은 여기에 글자로 적는다: 자리들이 서로 같은지가 아니라 이 표와 같은지를
 * 본다. 운영 모델로 보이는 자리는 '운영 중'과 할 일을, 모델을 말하는 자리(첫 카드, 운영 중이 아닌 목록의 줄)는 그 상태를
 * 말한다. never의 말은 어느 자리에도 없어야 한다.
 */
type Shown = readonly [word: string, tone: 'ok' | 'warn' | 'bad' | 'none'];
interface State {
  name: string;
  operating: Shown;
  model: Shown;
  never: string[];
  item?: object;
  project?: object;
  /** 예상량의 답. 'failed'와 'loading'은 읽지 못했거나 읽는 중 */
  holds?: object | 'failed' | 'loading';
}
const GREEN = '평가 통과';
const states: State[] = [
  {
    name: '걸리는 것 없음',
    operating: ['운영 중', 'ok'],
    model: [GREEN, 'ok'],
    never: ['확인 필요', '교체 필요', '부적합'],
  },
  {
    name: '서버의 금지',
    item: { modelUse: { ...judged, code: 'not_usable', name: '검사 부적합', sentence: BAN } },
    operating: ['운영 중 · 교체 필요', 'bad'],
    model: ['검사 부적합', 'bad'],
    never: [GREEN],
  },
  {
    name: '검사 거절',
    item: { modelUse: null, inspectionRefusal: { reason: 'few_located', message: BAN } },
    operating: ['운영 중 · 교체 필요', 'bad'],
    model: ['검사 부적합', 'bad'],
    never: [GREEN],
  },
  {
    name: '정하지 않은 양품 이름표를 프로젝트만 안다',
    project: { normalLabelRequired: true },
    operating: ['운영 중 · 확인 필요', 'warn'],
    model: ['확인 필요', 'warn'],
    never: [GREEN],
  },
  {
    name: '바뀐 양품 이름표를 예상량만 안다',
    holds: { holdReason: 'normal_label_changed' },
    operating: ['운영 중 · 확인 필요', 'warn'],
    model: ['확인 필요', 'warn'],
    never: [GREEN],
  },
  {
    name: '가린 영역',
    holds: { regionHold: 'inspection_region_hidden' },
    operating: ['운영 중 · 확인 필요', 'warn'],
    model: ['확인 필요', 'warn'],
    never: [GREEN],
  },
  {
    name: '다시 평가를 예상량만 안다',
    holds: { evaluationOrientation: { status: 'inputs', canReevaluate: true } },
    operating: ['운영 중 · 다시 평가 필요', 'warn'],
    model: ['다시 평가 필요', 'warn'],
    never: [GREEN],
  },
  {
    name: '사전 학습 없는 모델',
    item: { pretrainedWeights: { used: false, reason: 'disabled' } },
    operating: ['운영 중 · 교체 필요', 'warn'],
    model: ['운영 모델 지정 불가', 'warn'],
    never: [GREEN],
  },
  {
    name: '예상량이 새로 안 놓친 불량',
    holds: { modelUse: { ...judged, code: 'misses', name: '놓침 있음', missed: 4 } },
    operating: ['운영 중', 'ok'],
    model: ['놓침 있음', 'warn'],
    never: [GREEN, '교체 필요'],
  },
  {
    name: '확인하지 못한 학습',
    item: { learningCheckFailed: true },
    operating: ['운영 중', 'ok'],
    model: ['학습 확인 필요', 'warn'],
    never: [GREEN],
  },
  {
    name: '예상량을 읽지 못함',
    holds: 'failed',
    operating: ['운영 중', 'none'],
    model: ['확인 중', 'warn'],
    never: [GREEN],
  },
  {
    name: '예상량을 읽는 중',
    holds: 'loading',
    operating: ['운영 중', 'none'],
    model: ['확인 중', 'warn'],
    never: [GREEN],
  },
  {
    name: '읽지 못한 보류 옆의 이미 아는 금지',
    holds: 'failed',
    item: { modelUse: { ...judged, code: 'not_usable', name: '검사 부적합', sentence: BAN } },
    operating: ['운영 중 · 교체 필요', 'bad'],
    model: ['검사 부적합', 'bad'],
    never: [GREEN],
  },
  {
    name: '보류가 겹친 금지',
    project: { normalLabelRequired: true },
    item: { modelUse: { ...judged, code: 'not_usable', name: '검사 부적합', sentence: BAN } },
    operating: ['운영 중 · 교체 필요', 'bad'],
    model: ['검사 부적합', 'bad'],
    never: [GREEN],
  },
  {
    name: '파일이 바뀌어 멈춘 운영 모델',
    project: { modelFilesChangedAt: 1 },
    operating: ['자동 판정 중지', 'bad'],
    // 멈춘 운영 모델의 카드는 표시 없이 까닭을 말한다
    model: ['', 'bad'],
    never: [GREEN, '운영 중'],
  },
];

const shownPill = (html: string): Shown => {
  const found = /<span class="pill([^"]*)"[^>]*>(.*?)<\/span>/.exec(html);
  if (!found) return ['', 'none'];
  const tone = found[1]!.trim();
  return [plain(found[2]!).trim(), (tone || 'none') as Shown[1]];
};

/** 한 상태를 상태가 나오는 모든 자리에 그린다 */
function places(state: State) {
  const item = listedItem({ modelUse: judged }, state.item ?? {});
  const page = (activeModelId: string | null) => {
    const project = {
      id: 'p',
      task: 'detection',
      classificationMode: 'inspection',
      latestModelId: 'm',
      activeModelId,
      access: { role: 'manager', actions: ['read', 'operate'], canDesignate: true },
      ...state.project,
    } as unknown as Project;
    const client = cache();
    client.setQueryData(['project', 'p'], project);
    client.setQueryData(['models', 'p'], { items: [item], activeModelId });
    client.setQueryData(['designations', 'p'], { items: [], activeModelId });
    const key = routingForecastKey('p', 'm');
    if (state.holds === 'failed')
      client
        .getQueryCache()
        .build(client, { queryKey: key })
        .setState({ status: 'error', error: new Error('읽지 못함'), fetchStatus: 'idle' });
    else if (state.holds !== 'loading') {
      // 서버는 저장한 목록의 판단과 같은 판단을 보낸다. 보류하면 판단을 보내지 않는다.
      const held = !!state.holds && !('modelUse' in state.holds);
      const use = (item as { modelUse?: object | null }).modelUse ?? null;
      const answer = { modelId: 'm', held: true, modelUse: held ? null : use, ...state.holds };
      client.setQueryData(key, answer);
    }
    const models = {
      data: { items: [item], activeModelId },
      isSuccess: true,
    } as unknown as UseQueryResult<ModelList>;
    return { project, client, models };
  };
  const api = { routingForecast: () => new Promise(() => {}) };
  const { project, client, models } = page('m');
  const count = { missed: 0, falseRejects: 0, review: 0, wrong: null, total: 8 };
  const row = { ...count, msPerPhoto: null, sizeBytes: 1 };
  const list = (at: ReturnType<typeof page>) =>
    draw(
      at.client,
      <ModelsPanel project={at.project} models={at.models} catalogue={undefined} />,
      api,
    );
  const card = (at: ReturnType<typeof page>) =>
    draw(
      at.client,
      <DecisionStrip project={at.project} verdict="ready" missed={{ missed: 0, defects: 20 }} />,
      api,
    );
  const table = (html: string) => html.split('<tbody>')[1]!;
  const operating = {
    제목: draw(client, <OperatingState project={project} modelId="m" item={item} />, api),
    '모델 안내': draw(client, <ModelNote project={project} part="name" />, api)
      .split('role="status"')
      .at(-1)!,
    '목록의 줄': table(list({ project, client, models })),
    비교표: table(
      draw(
        client,
        <ComparisonView
          project={project}
          comparison={{
            split: 'test',
            splitDigest: 'd',
            usedForSelection: false,
            usedForPassPolicy: false,
            total: 8,
            photoIdsHash: 'same',
            rankingAllowed: false,
            models: [
              { modelId: 'm', ...row },
              { modelId: 'n', ...row },
            ],
          }}
          items={[item]}
          catalogue={undefined}
          activeModelId="m"
          onDesignate={() => {}}
          onReady={() => {}}
          onClose={() => {}}
        />,
        api,
      ),
    ),
  };
  // 멈춤은 지정한 모델에만 있다
  const stopped = !!state.project && 'modelFilesChangedAt' in state.project;
  const model = {
    카드: card(page('m')),
    ...(!stopped && {
      '지정 전의 카드': card(page(null)),
      '지정 전 목록의 줄': table(list(page(null))),
    }),
  };
  return { operating, model };
}

describe('한 상태는 모든 자리에서 같은 말과 같은 색이다 (V44)', () => {
  it.each(states)('$name', (state) => {
    const { operating, model } = places(state);
    const seen: Record<string, Shown> = {};
    const wanted: Record<string, Shown> = {};
    for (const [place, html] of Object.entries(operating)) {
      seen[place] = shownPill(html);
      wanted[place] = state.operating;
    }
    for (const [place, html] of Object.entries(model)) {
      const [word, tone] = shownPill(html);
      const box = /class="use-card usebar is-(\w+)"/.exec(html)?.[1] as Shown[1] | undefined;
      seen[place] = [word, box ?? tone];
      wanted[place] = state.model;
      // 카드의 표시와 카드의 색은 같은 색이다
      if (box && word) expect(tone, place).toBe(box);
    }
    expect(seen).toEqual(wanted);
    for (const [place, html] of Object.entries({ ...operating, ...model }))
      for (const word of state.never) expect(plain(html), `${place}: ${word}`).not.toContain(word);
  });
});

it.each([
  ['아무도 묻지 않은 후보', undefined, ['저장한 평가 · 평가 통과', 'none']],
  [
    '결과 화면이 가림 보류를 읽은 후보',
    { regionHold: 'inspection_region_hidden' },
    ['확인 필요', 'warn'],
  ],
  [
    '결과 화면이 걸리는 것 없음을 읽은 후보',
    { modelUse: judged },
    ['저장한 평가 · 평가 통과', 'none'],
  ],
])('다른 모델이 운영 중인 프로젝트의 후보 줄은 초록이 아니다 (V46): %s', (_, answer, wanted) => {
  const asked = vi.fn(() => new Promise(() => {}));
  const client = cache();
  if (answer)
    client.setQueryData(routingForecastKey('p', 'm'), { modelId: 'm', held: true, ...answer });
  const project = {
    id: 'p',
    task: 'detection',
    activeModelId: 'other',
    latestModelId: 'm',
  } as unknown as Project;
  const html = draw(
    client,
    <ModelStanding
      project={project}
      modelId="m"
      item={listedItem({ modelUse: judged }) as never}
      operating={false}
    />,
    { routingForecast: asked },
  );
  expect(shownPill(html)).toEqual(wanted);
  // 후보마다 서버에 묻지 않는다
  expect(asked).not.toHaveBeenCalled();
});

/** 상태의 낱말과 합격의 초록은 domain/modelStanding에서만 나온다. */
it('상태의 낱말이나 합격의 초록을 스스로 고르는 화면이 없다', () => {
  const root = resolve(import.meta.dirname, '../..');
  const files = (dir: string): string[] =>
    readdirSync(join(root, dir), { withFileTypes: true }).flatMap((entry) => {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) return files(path);
      return /\.tsx?$/.test(path) && !/\.test\.tsx?$/.test(path) ? [path] : [];
    });
  const words =
    /currentReplace|badge\.improve|\bstate\.(?:refused|unreadable|unchecked|unjudged)\b|filesChanged\.pill|\bF\.pill\b/g;
  const green = /<Pill tone="ok"/g;
  // 모델의 상태가 아닌 초록: 고른 후보와 권장 설정. 지정된 모델의 학습 확인은 이름 옆에 사실로 둔다.
  const listedPlaces: Record<string, number> = {
    'screens/train/SearchPanel.tsx': 1,
    'screens/train/SettingsView.tsx': 2,
    'screens/train/ModelsPanel.tsx': 1,
  };
  const found: Record<string, number> = {};
  for (const path of ['screens/result', 'screens/train', 'screens/operation'].flatMap(files)) {
    const text = readFileSync(join(root, path), 'utf8');
    const n = [...text.matchAll(words), ...text.matchAll(green)].length;
    if (n) found[path] = n;
  }
  expect(found).toEqual(listedPlaces);
});

it('박스 한도를 넘고 불량을 놓친 모델도 서버에서 사전 학습이 꺼져 있으면 첫 카드와 다음 할 일이 그것을 말한다 (R792)', () => {
  const dense = denseReading({
    incomplete: true,
    pretrainedWeights: { used: false, reason: 'server_disabled' },
    inspectionRefusal: { reason: 'box_limit' },
  })!;
  const judgement = {
    code: 'not_usable',
    name: '운영 검사 불가',
    sentence: '승인된 사전 학습 파일을 확인할 수 없습니다.',
    action: '승인된 사전 학습 파일로 다시 학습하십시오.',
    step: 'advanced',
    missed: 6,
    defects: 8,
  };
  const none = { name: '', standing: 'forbidden', says: '' } as const;
  // 서버의 판단이 있을 때와 다시 평가할 때(판단 없음) 모두
  for (const other of [none, cases.find((one) => one.name === '다시 평가')!]) {
    const card = strip({ ...none, dense, use: other === none ? judgement : {} }, other);
    expect(card).toContain(BAN);
    expect(card).toContain('서버에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습합니다.');
    expect(card).not.toContain('박스 수가 한도를 넘은');
  }
  const advice = draw(cache(), <DenseReadingView reading={dense} unit="곳" />);
  expect(advice).toMatch(/다음 할 일<\/strong> [^<]*서버 실행 설정에서 사전 학습을 켠 뒤/);
  expect(advice).not.toContain('불량 박스가 겹치거나 빠진 곳');
});
