import {
  QueryClient,
  QueryClientProvider,
  QueryObserver,
  type QueryObserverOptions,
} from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ApiProvider, type Api } from '../api';
import { useExplanation } from './HeatmapOverlay';

const url = '/api/v2/projects/a/inspections/r/photos/1/explanation';

it('확정이나 되돌리기로 판정 상태가 바뀌면 먼저 받은 지도를 보이지 않는다', async () => {
  const client = new QueryClient();
  const api = {
    explanation: () =>
      Promise.resolve({ available: true, target: '흠집', mapUrl: 'data:image/png;base64,AQ==' }),
  } as unknown as Api;
  function Photo({ revision }: { revision: number }) {
    const state = useExplanation(url, true, revision);
    return <>{state.data?.mapUrl ?? 'none'}</>;
  }
  const show = (revision: number) =>
    renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>
          <Photo revision={revision} />
        </ApiProvider>
      </QueryClientProvider>,
    );
  show(0);
  const query = client.getQueryCache().find({ queryKey: ['explanation', url, 0] })!;
  const observer = new QueryObserver(client, query.options as QueryObserverOptions);
  const leave = observer.subscribe(() => {});
  await new Promise((done) => setTimeout(done, 5));
  expect(show(0)).toContain('data:image/png');
  expect(show(1)).toBe('none');
  leave();
});
