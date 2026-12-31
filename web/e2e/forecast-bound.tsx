import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ApiProvider, type Api } from '../src/api';
import { useReevaluations } from '../src/api/hooks';
import { queryDefaults } from '../src/api/queryDefaults';
import { trackReads } from '../src/api/readOrder';
import { useRoutingForecast } from '../src/api/routingForecast';

// 결과 화면이 예상량을 읽는 실제 길에 서버만 바꾸어 끼운다. 답은 물은 때의 상태를 담고 ANSWER_MS 뒤에 온다.
const ANSWER_MS = 500;
const remote = {
  settings: '1',
  evaluations: ['first'],
  sent: { forecast: 0, project: 0, list: 0 },
};
Object.assign(window, { remote });

const later = <T,>(kind: keyof typeof remote.sent, value: T) => {
  remote.sent[kind] += 1;
  return new Promise<T>((done) => setTimeout(() => done(value), ANSWER_MS));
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

function Result() {
  const { data, isError } = useRoutingForecast('p', 'm');
  const first = useReevaluations('p', 'm').data?.[0]?.id;
  return (
    <>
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
