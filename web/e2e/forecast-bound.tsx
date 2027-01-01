import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ApiProvider, type Api } from '../src/api';
import { useReevaluations, useResults } from '../src/api/hooks';
import { queryDefaults } from '../src/api/queryDefaults';
import { trackReads } from '../src/api/readOrder';
import { useRoutingForecast } from '../src/api/routingForecast';

// 결과 화면이 예상량을 읽는 실제 길에 서버만 바꾸어 끼운다. 답은 물은 때의 상태를 담고 ANSWER_MS 뒤에 온다.
const ANSWER_MS = 500;
const remote = {
  settings: '1',
  evaluations: ['first'],
  sent: { forecast: 0, project: 0, list: 0, body: 0 },
  /** 다음 결과 본문이 걸리는 시간. 한 번 쓰고 되돌린다 */
  bodyMs: ANSWER_MS,
};

const later = <T,>(kind: keyof typeof remote.sent, value: T, after = ANSWER_MS) => {
  remote.sent[kind] += 1;
  return new Promise<T>((done) => setTimeout(() => done(value), after));
};
const api = {
  capabilities: {},
  getProject: () => later('project', { id: 'p', name: '검사', settingsRevision: remote.settings }),
  routingForecast: () =>
    later('forecast', {
      modelId: 'm',
      settingsRevision: remote.settings,
      evaluationId: remote.evaluations[0],
    }),
  // 저장한 설정과 평가를 본문도 담아 온다
  getResults: () => {
    const after = remote.bodyMs;
    remote.bodyMs = ANSWER_MS;
    const [id] = remote.evaluations;
    return later(
      'body',
      { selection: { modelId: 'm' }, currentEvaluation: { id }, settings: remote.settings },
      after,
    );
  },
  evaluations: {
    list: () =>
      later(
        'list',
        remote.evaluations.map((id) => ({ id })),
      ),
  },
} as unknown as Api;

const client = new QueryClient({ defaultOptions: queryDefaults });
trackReads(client.getQueryCache());
Object.assign(window, {
  remote,
  readBody: () => void client.refetchQueries({ queryKey: ['results', 'p'], exact: true }),
});

function Result() {
  const { data, isError } = useRoutingForecast('p', 'm');
  const first = useReevaluations('p', 'm').data?.[0]?.id;
  const body = useResults('p').data as unknown as
    { settings: string; currentEvaluation: { id: string } } | undefined;
  return (
    <>
      <p id="body">{body && `${body.settings} ${body.currentEvaluation.id}`}</p>
      <p id="forecast">
        {data ? `${data.settingsRevision} ${data.evaluationId}` : isError ? '읽지 못함' : '확인 중'}
      </p>
      <p id="history">{first}</p>
    </>
  );
}

createRoot(document.getElementById('root')!).render(
  <ApiProvider api={api}>
    <QueryClientProvider client={client}>
      <Result />
    </QueryClientProvider>
  </ApiProvider>,
);
