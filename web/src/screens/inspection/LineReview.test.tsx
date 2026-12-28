import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import { inspection } from '../../messages';
import { lineReview } from '../../messages.review';
import { LineReview } from './LineReview';

const current = vi.hoisted(() => ({
  id: 'line/part',
  revision: 0,
  photoAvailable: false,
  reason: '',
  reasonText: '저장한 기록의 일부를 읽을 수 없습니다.',
}));
vi.mock('./useLineQueue', () => ({
  useLineQueue: () => ({
    query: { isFetchedAfterMount: true },
    enabled: true,
    current,
    open: {},
    total: 1,
  }),
}));
vi.mock('../../api/photoAsk', async (original) => ({
  ...(await original<object>()),
  usePhotoAsk: () => 0,
}));
vi.mock('../../api/operationDay', () => ({ useOperationDay: () => ({}) }));

function page(reason: string) {
  current.reason = reason;
  const api = { projectAccess: { linePhotoUrl: () => '/image' } } as unknown as Api;
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <LineReview project={{ id: 'p', name: '검사' } as Project} decisionId="part" />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
}

it.each([true, false])('읽지 못한 판정은 불합격만 받습니다 (사진 %s)', (available) => {
  current.photoAvailable = available;
  const damaged = page('stored_unreadable');
  expect(damaged).toContain(current.reasonText);
  expect(damaged).toContain(`aria-label="${inspection.decideNg}"`);
  expect(damaged).not.toContain(`aria-label="${inspection.decideOk}"`);
  expect(damaged).not.toContain(lineReview.noPhoto.checked);
  const sound = page('legacy_history');
  expect(sound).toContain(`aria-label="${inspection.decideOk}"`);
  expect(sound).toContain(`aria-label="${inspection.decideNg}"`);
});
