import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import type { ReactNode } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ApiProvider, type Api } from '../../api';
import type { LabelRequestView } from '../../api/labelRequests';
import { status as S } from '../../messages.labelRequests';
import { ExpertFlag } from './ExpertFlag';
import { WithdrawRequest } from './LabelRequest';

// 서버가 저장했다는 답은 목록을 다시 읽기 전에 알린다. 목록의 답이 끝내 오지 않는 것으로 본다.
type Told = (...args: unknown[]) => unknown;
const told = vi.hoisted(() => [] as Told[]);
const toast = vi.hoisted(() => vi.fn());
vi.mock('../../components/Toast', async (original) => ({
  ...(await original<object>()),
  useToast: () => toast,
}));
vi.mock('@tanstack/react-query', async (original) => ({
  ...(await original<object>()),
  useMutation: ({ onSuccess }: { onSuccess?: Told }) => {
    if (onSuccess) told.push(onSuccess);
    return { error: null };
  },
}));

vi.mock('./OpenRequest', () => ({ OpenRequest: () => null }));
vi.mock('./PhotoQuestions', () => ({ PhotoQuestions: () => null }));

const api = { capabilities: {}, projectAccess: {}, labelRequests: {} } as unknown as Api;

function mounted(node: ReactNode) {
  const cache = new QueryClient();
  const read = vi.spyOn(cache, 'invalidateQueries').mockReturnValue(new Promise(() => undefined));
  renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <ApiProvider api={api}>{node}</ApiProvider>
    </QueryClientProvider>,
  );
  return read;
}
beforeEach(() => {
  told.length = 0;
  toast.mockClear();
});

it('질문을 보냈으면 확인 목록을 기다리지 않고 끝난다', () => {
  const read = mounted(<ExpertFlag projectId="p" photoId="1" />);
  expect(told).toHaveLength(1);
  expect(told[0]!()).toBeUndefined();
  expect(read).toHaveBeenCalledTimes(2);
});

it('요청을 취소했으면 목록보다 먼저 알린다', () => {
  mounted(
    <WithdrawRequest
      projectId="p"
      request={{ id: 'r', canWithdraw: true } as unknown as LabelRequestView}
    />,
  );
  expect(told).toHaveLength(1);
  void told[0]!();
  expect(toast).toHaveBeenCalledWith(S.withdrawn);
});
