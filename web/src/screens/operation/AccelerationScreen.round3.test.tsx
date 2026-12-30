import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import { createFakeAcceleration } from '../../api/fake/acceleration';
import { acceleration as X } from '../../messages.acceleration';
import { AccelerationScreen } from './AccelerationScreen';

async function screen(scene: string[]) {
  const acceleration = createFakeAcceleration({ scene, speedUp: 1 });
  const client = new QueryClient();
  client.setQueryData(['acceleration', 'p', 'm'], await acceleration.status('p', 'm'));
  const project = { id: 'p', activeModelId: 'm', task: 'goodbad' } as Project;
  return renderToStaticMarkup(
    <StaticRouter location="/p/p/operate">
      <ApiProvider api={{ acceleration } as Api}>
        <QueryClientProvider client={client}>
          <AccelerationScreen project={project} />
        </QueryClientProvider>
      </ApiProvider>
    </StaticRouter>,
  );
}

it('이전 버전에서 적용한 가속 실행은 쓰지 않는 이유와 함께 표시한다', async () => {
  const html = await screen(['earlier']);
  expect(html).toContain(X.current.earlierTitle);
  expect(html).toContain(X.current.referenceBody);
  expect(html).toContain(X.current.release);
  expect(await screen([])).not.toContain(X.current.earlierTitle);
});

it('기준을 충족한 결과에도 측정 기록이라고 적고 적용 단추를 두지 않는다', async () => {
  const html = await screen(['stale']);
  expect(html).toContain(X.measurement);
  expect(html).not.toMatch(/<button[^>]*>[^<]*적용/);
});
