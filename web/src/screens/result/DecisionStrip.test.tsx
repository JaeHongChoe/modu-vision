import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import type { ModelUse } from '../../api/generated';
import { routingForecastKey } from '../../api/routingForecast';
import { evalCharts } from '../../messages.evalcharts';
import { release } from '../../messages.release';
import { ApplyBar } from './ApplyBar';
import { DecisionStrip } from './DecisionStrip';

const use: ModelUse = {
  code: 'misses',
  name: '놓침 있음',
  sentence: '불량 9장 중 4장을 놓쳤습니다.',
  action: '놓친 불량과 비슷한 사진을 더해 다시 학습하십시오.',
  good: 42,
  goodPassed: 41,
  defects: 9,
  missed: 4,
  review: 3,
  noGoodPass: false,
  rangeOnly: false,
  bound: null,
  wrongClasses: [],
  noPassLine: false,
  cells: {
    defectPassed: 4,
    defectReview: 2,
    defectRejected: 3,
    goodPassed: 41,
    goodReview: 1,
    goodRejected: 0,
  },
  missUpper95: 74.9,
  missUnits: 9,
  split: 'test',
  total: 51,
  short: [],
  shortLabel: null,
  step: 'misses',
};

function show(
  change: Partial<ModelUse>,
  { actions = ['read', 'operate'], active = true, held = true, more = {}, answer = {} } = {},
) {
  const project = {
    id: 'p',
    task: 'goodbad',
    classificationMode: 'inspection',
    normalLabel: '양품',
    latestModelId: 'm',
    activeModelId: active ? 'm' : null,
    access: { role: 'manager', actions, canDesignate: false },
    passEvidence: { defects: 8, misses: 0, upper95: 0.313 },
    ...more,
  } as unknown as Project;
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(['project', 'p'], project);
  client.setQueryData(['models', 'p'], {
    items: [{ id: 'm', displayName: 'm', model: 'fast', createdAt: '2026-12-29', metrics: {} }],
    activeModelId: project.activeModelId,
  });
  client.setQueryData(routingForecastKey('p', 'm'), {
    modelId: 'm',
    held,
    modelUse: { ...use, ...change },
    ...answer,
  });
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider
        api={
          {
            capabilities: { inspection: true },
            evaluationSheets: {},
            evaluations: {},
          } as unknown as Api
        }
      >
        <QueryClientProvider client={client}>
          <DecisionStrip
            project={project}
            verdict="caution"
            missed={{ missed: 4, defects: 9 }}
            basis="시험 사진 51장"
            actions={actions.includes('operate') ? <ApplyBar projectId="p" missed={4} /> : null}
          />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}
const primaries = (html: string) =>
  [...html.matchAll(/class="[^"]*btn[^"]*primary[^"]*"[^>]*>([^<]*)/g)].map((m) => m[1]);
const row = (html: string, name: string) =>
  [
    ...html
      .split(`data-row="${name}"`)[1]!
      .split('</tr>')[0]!
      .matchAll(/<td class="num[^"]*"><span class="use-num">(\d+)/g),
  ].map((m) => Number(m[1]));

describe('결과 화면의 첫 카드', () => {
  it('놓친 불량은 한 수로만 말하고 표의 칸은 분모와 합이 맞는다', () => {
    const html = show({});
    expect(html.match(/불량 9장 중 4장을 놓쳤습니다/g)).toHaveLength(1);
    expect(row(html, 'defect')).toEqual([4, 2, 3]);
    expect(row(html, 'good')).toEqual([41, 1, 0]);
    expect(html).toContain('불량 9장');
    expect(html).toContain('양품 42장');
    expect(html).toContain('놓칠 수 있는 비율 최대 74.9%');
    // 현장 근거의 상한은 다른 수다. 같은 화면에 함께 두지 않는다.
    expect(html).not.toContain('31.3');
  });

  it('낱말이 붙은 칸과 붙지 않은 칸의 수가 같은 자리에 있다', () => {
    const cells = show({}).match(/<td class="num[^"]*">.*?<\/td>/gs)!;
    expect(cells).toHaveLength(6);
    // 수가 든 자리는 모든 칸에서 같고, 낱말은 그 안에서 수의 왼쪽에 놓인다 (result.css의 .use-num)
    for (const cell of cells) expect(cell).toMatch(/><span class="use-num">\d+/);
    const css = readFileSync(resolve(import.meta.dirname, '../../styles/result.css'), 'utf8');
    expect(css.match(/\.use-num \{[^}]*\}/)?.[0]).toContain('row-reverse');
  });

  it('칸을 다 알지 못하면 표를 만들지 않고, 이전 답의 문장은 그대로 쓴다', () => {
    const html = show({ cells: null, missUpper95: null, bound: '놓칠 수 있는 비율 74.9% 이하' });
    expect(html).not.toContain('<table');
    expect(html).toContain('놓칠 수 있는 비율 74.9% 이하');
  });

  it('표의 제목은 서버가 센 묶음과 장수를 따르고, 묶음을 모르면 다른 묶음의 이름을 붙이지 않는다', () => {
    const caption = (html: string) => html.match(/<caption.*?<\/caption>/s)![0];
    expect(caption(show({}))).toContain('시험 사진 51장');
    expect(caption(show({ split: 'val', total: 15 }))).toContain('검증 사진 15장');
    expect(caption(show({ split: 'val', total: 15 }))).not.toContain('51장');
    expect(caption(show({ split: undefined, total: undefined }))).not.toMatch(/(시험|검증) 사진/);
  });

  it('상한은 무엇으로 세었는지와 함께만 보인다', () => {
    expect(show({})).toContain('불량 9장 기준');
    expect(show({ missUnits: 5, missUpper95: 45.1 })).toContain('독립 불량 5건 기준');
    expect(show({ missUnits: null })).not.toContain('74.9%');
  });

  it('합격 기준이 없는 모델의 첫 칸은 합격 후보가 아니다', () => {
    const html = show({ noPassLine: true, sentence: '불량 9장 중 4장을 양품으로 보았습니다.' });
    expect(html).toContain('양품으로 봄 · 사람이 확인');
    expect(html.replaceAll(release.automaticPass, '')).not.toContain('합격 후보');
  });

  it.each([
    [{ code: 'usable', missed: 0, step: 'inspect' }, '폴더 검사 시작'],
    [{ step: 'misses' }, '사진 추가 후 다시 학습'],
    [{ code: 'too_few', step: 'photos', short: ['good'] }, '양품 사진 추가'],
    [{ code: 'too_few', step: 'photos', short: ['defect'] }, '불량 사진 추가'],
    [{ code: 'too_few', step: 'photos', short: ['good', 'defect'] }, '사진 추가'],
    [{ code: 'not_usable', step: 'photos', shortLabel: '긁힘' }, '‘긁힘’ 사진 추가'],
    [{ code: 'not_usable', step: 'settings' }, '학습 설정 열기'],
    [{ code: 'misses', step: 'settings' }, '학습 설정 열기'],
    [{ code: 'usable', missed: 0, step: 'photos', shortLabel: '긁힘' }, '‘긁힘’ 사진 추가'],
    [{ code: 'usable', missed: 0, step: 'advanced' }, '고급 학습으로 다시 학습'],
    [{ code: 'too_few', name: '평가 미측정', step: 'records' }, '평가 기록 확인'],
    [{ code: 'too_few', name: '평가 미측정', step: 'evaluate' }, '현재 기준으로 다시 평가'],
  ] as [Partial<ModelUse>, string][])(
    '채운 단추는 하나이고 모자란 것에 맞는다: %j',
    (change, label) => {
      expect(primaries(show(change))).toEqual([label]);
    },
  );

  it('화면이 모르는 걸음이나 판단에는 채운 단추가 없고 서버의 문장을 그대로 보인다', () => {
    const step = { step: 'later' } as unknown as Partial<ModelUse>;
    expect(primaries(show(step))).toEqual([]);
    const code = { code: 'later', step: null, sentence: '서버가 새로 정한 판단입니다.' };
    const html = show(code as unknown as Partial<ModelUse>);
    expect(primaries(html)).toEqual([]);
    expect(html).toContain('서버가 새로 정한 판단입니다.');
    expect(html).not.toContain('놓친 사진이 없습니다');
  });

  it('검사에 쓰지 말라는 모델에는 검사 단추가 없고, 학습할 수 없는 사람에게는 할 일을 시키지 않는다', () => {
    const change: Partial<ModelUse> = {
      code: 'not_usable',
      step: 'advanced',
      sentence: '이 모델로 검사하지 마십시오.',
      action: '고급 학습에서 다시 학습하십시오.',
    };
    expect(show(change)).not.toContain('폴더 검사 시작');
    const viewer = show(change, { actions: ['read'] });
    expect(viewer).toContain(
      '불합격 외의 사진은 모두 사람이 확인합니다. 담당자가 모델을 교체합니다.',
    );
    expect(viewer).not.toContain('다시 학습하십시오');
    expect(viewer).not.toContain('모든 사진을 사람이');
    // 자동 합격이 보류되지 않았으면 합격 후보를 모두 사람이 확인한다고 말하지 않는다
    expect(show(change, { actions: ['read'], held: false })).not.toContain('모두 사람이');
  });

  it('다시 평가해 놓친 불량으로 보류한 모델도 서버의 `검사하지 마십시오`를 감추지 않는다', () => {
    const change = {
      code: 'not_usable' as const,
      name: '검사 부적합',
      sentence: '이 모델로 검사하지 마십시오. 불량 20장 중 11장을 놓쳤습니다.',
      defects: 20,
      missed: 11,
      step: 'advanced' as const,
    };
    const again = { evaluationId: 'e', originalTotal: 33, evaluated: 33, defectPhotos: 20 };
    const hold = (missed: number) => ({
      answer: {
        regionHold: 'inspection_region_missed',
        regionEvaluation: { ...again, missed },
      },
    });
    const html = show(change, hold(11));
    expect(html).toContain('data-model-use="not_usable"');
    expect(html).toContain('이 모델로 검사하지 마십시오.');
    expect(html).toContain('불량 20장 중 11장을 놓쳤습니다.');
    expect(html).not.toContain('폴더 검사 시작');
    // 처음 평가의 수는 처음 평가의 이름으로만 남는다
    expect(html).toContain('학습 당시 이름표 · 불량 9장 중 4장을 놓쳤습니다.');
    // 판단이 다른 평가를 말하면 다시 평가한 수만 쓴다
    const other = show(change, hold(3));
    expect(other).not.toContain('data-model-use');
    expect(other).toContain('불량 20장 중 3장을 놓쳤습니다.');
  });

  it('사진이 적으면 좋은 색으로 보이지 않는다', () => {
    const html = show({
      code: 'too_few',
      name: '사진 부족',
      missed: 0,
      step: 'photos',
      short: ['good'],
    });
    expect(html).toContain('사진이 적어 판단할 수 없습니다');
    expect(html).toContain('use-card usebar is-warn');
  });
});

it('놓친 비율은 내려 쓰지 않는다', () => {
  expect(evalCharts.tileMissed(1, 7)).toBe('검증 불량 7장 중 14.3%');
  expect(evalCharts.missedCost(1, 7)).toContain('7장 중 1장(14.3%)');
});
