import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import { createFakeAcceleration } from '../../api/fake/acceleration';
import { acceleration as X } from '../../messages.acceleration';
import { AccelerationScreen } from './AccelerationScreen';

async function current(outsideRecent: boolean) {
  const acceleration = createFakeAcceleration({ scene: ['applied'], speedUp: 1 });
  const data = await acceleration.status('p', 'm');
  const client = new QueryClient();
  if (outsideRecent) data.checks = [];
  client.setQueryData(['acceleration', 'p', 'm'], data);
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

it('최근 이력에 적용 기록이 있으면 엄격해진 사진을 표시한다', async () => {
  expect(await current(false)).toContain(X.current.stricterList);
  expect(await current(true)).toContain(X.current.stricter(2));
});

it('D14 적용 기록이 최근 이력 밖이어도 해당 사진을 확인할 수 있다', async () => {
  expect(await current(true)).toContain(X.current.stricterList);
});
