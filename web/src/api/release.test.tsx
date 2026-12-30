import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { release } from '../messages.release';
import { EVIDENCE_ANCHOR, PassEvidencePanel } from '../screens/result/PassEvidence';
import { PassProgressDetails, PassProgressLine } from '../screens/result/PassProgress';
import { ForecastView } from '../screens/result/RoutingForecast';
import type { Api, Project, SampleInfo } from './index';
import { ApiProvider } from './context';
import { fakeEvidence, HELD_GATE } from './fake/evidence';
import { fakeRoutingForecast } from './fake/routingForecast';
import { keys } from './hooks';
import { passEvidenceFromOperating } from './passEvidence';
import { routingForecastKey } from './routingForecast';
import { ReleaseProvider, releaseOf, useRelease } from './release';

const Probe = () => <i>{JSON.stringify(useRelease())}</i>;
const closed = '{"line":false,"automaticPass":false}';

/** 조건, 남은 수, 여는 데 걸리는 시간을 모두 담은 자료. 잠긴 화면은 서버가 이것을 보내더라도 말하지 않는다. */
const evidence = passEvidenceFromOperating({
  modelId: 'm',
  status: 'held',
  reason: 'redesignation_confirmation_required',
  missRateTarget: 0.05,
  fieldEvidence: { caught: 1, missed: 0 },
  reentryEvidence: {
    since: 100,
    confirmedGood: 0,
    caught: 1,
    missed: 0,
    missRateUpper95: 0.4,
    additionalZeroMissDefectsNeeded: 96,
  },
})!;
const forecast = {
  ...fakeRoutingForecast('m', fakeEvidence(HELD_GATE, 0.05), 5),
  held: true,
  progress: {
    conditions: [],
    target: 0.05,
    fieldBase: 97,
    fieldMissed: 0,
    pace: { status: 'not_enough' as const, parts: 0, windowDays: 0, remaining: 97 },
  },
};
const project = {
  id: 'p',
  name: '점검',
  task: 'goodbad',
  classificationMode: 'inspection',
  activeModelId: 'm',
  latestModelId: 'm',
} as Project;
/** 결과 확인의 자동 합격 카드를 펼친 모습. 다시 지정한 뒤의 새 부품과 예상량은 이 카드 안에서만 보인다. */
const card = <PassEvidencePanel project={project} evidence={evidence} />;
const pages = (
  <>
    {card}
    <PassProgressLine forecast={forecast} />
    <PassProgressDetails forecast={forecast} />
    <ForecastView forecast={forecast} variant="full" titleId="t" />
  </>
);

function draw(state: 'reading' | 'failed' | { release?: unknown }, node: ReactNode) {
  const cache = new QueryClient();
  cache.setQueryData(routingForecastKey('p', 'm'), forecast);
  if (typeof state === 'object') cache.setQueryData(keys.sample, state as unknown as SampleInfo);
  if (state === 'failed')
    cache
      .getQueryCache()
      .build(cache, { queryKey: keys.sample })
      .setState({ status: 'error', error: new Error('읽지 못함'), data: undefined });
  return renderToStaticMarkup(
    <ApiProvider api={{ capabilities: {} } as unknown as Api}>
      <QueryClientProvider client={cache}>
        <MemoryRouter initialEntries={[`/p/p/result#${EVIDENCE_ANCHOR}`]}>
          <ReleaseProvider>{node}</ReleaseProvider>
        </MemoryRouter>
      </QueryClientProvider>
    </ApiProvider>,
  );
}

describe('이번 버전이 제공하는 것을 묻는 한 곳', () => {
  it('정확히 true일 때만 제공하는 것으로 읽는다', () => {
    const answers = [undefined, null, {}, { offered: false }, { offered: 'true' }, { offered: 1 }];
    for (const line of answers)
      for (const automaticPass of answers)
        expect(releaseOf({ line, automaticPass } as never)).toEqual(JSON.parse(closed));
    expect(releaseOf({ line: { offered: true } })).toEqual({ line: true, automaticPass: false });
  });

  it.each([
    ['잠겨 있음', { release: { line: false, automaticPass: false } }],
    ['답에 두 칸이 없음', {}],
    ['아직 답을 받지 못함', 'reading'],
    ['답을 읽지 못함', 'failed'],
  ] as const)('T12: %s — 여는 조건도 남은 수도 시점도 말하지 않는다', (_, state) => {
    expect(draw(state, <Probe />)).toBe(`<i>${closed.replaceAll('"', '&quot;')}</i>`);
    const html = draw(state, pages);
    expect(html).toContain(release.automaticPass);
    // 카드는 새 부품의 수를 보이면서 이번 버전의 문장을 꼭 한 번 말한다 (R683, R685, R686).
    const shown = draw(state, card);
    expect(shown).toContain('다시 지정한 뒤의 새 부품');
    expect(shown.split(release.automaticPass)).toHaveLength(2);
    expect(html).not.toMatch(
      /더 확인하고|남은 조건|예상 시점|허용 후|이후 버전|열립니다|96개|97개/,
    );
  });

  it('두 값이 열린 서버에서는 같은 자료로 남은 수를 말한다', () => {
    const html = draw({ release: { line: true, automaticPass: true } }, pages);
    expect(html).toContain('불량 96개가 더 필요합니다');
    expect(html).not.toContain(release.automaticPass);
  });
});
