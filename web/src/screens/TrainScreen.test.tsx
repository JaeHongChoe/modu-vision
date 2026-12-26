// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { ApiProvider } from '../api';
import { createFakeApi } from '../api/fake';
import { trainingState } from '../messages.trainingState';
import { TrainScreen } from './TrainScreen';

const last = {
  id: 'earlier',
  kind: 'advanced',
  state: 'failed',
  failure: { code: 'unknown', detail: null },
};
let status: string | undefined;
vi.mock('../api', async (original) => ({
  ...(await original<object>()),
  useProject: () => ({
    data: { id: 'p', task: 'goodbad', reached: ['train'], lastTraining: last },
  }),
  useTrainingHistory: () => ({ data: [last], page: 1 }),
  useTrainingPlan: () => ({}),
  useDataset: () => ({}),
  useTrainingJob: () => ({
    error: status === 'notice' ? new Error('진행 상태 확인 필요') : null,
    data: status && {
      id: 'next',
      status: status === 'notice' ? 'running' : status,
      stage: 1,
      stageFraction: 0.5,
      timeLeft: null,
      elapsedSeconds: 3,
    },
  }),
}));
vi.mock('./train/TrainingCurves', () => ({
  TrainingCurvesSection: () => null,
  TrainingCurvesView: () => null,
}));

it('학습 상태가 바뀌어도 열어 둔 기록의 단추와 안내가 그대로 남는다', () => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  vi.stubGlobal('scrollTo', vi.fn());
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const api = createFakeApi();
  function render(next?: string) {
    status = next;
    act(() =>
      root.render(
        <MemoryRouter>
          <ApiProvider api={api}>
            <QueryClientProvider client={client}>
              <TrainScreen />
            </QueryClientProvider>
          </ApiProvider>
        </MemoryRouter>,
      ),
    );
  }
  try {
    render();
    const button = () => container.querySelector<HTMLButtonElement>('.history-result button')!;
    const opened = button();
    expect(opened.textContent).toBe(trainingState.history.showNext);
    act(() => opened.click());
    const panel = container.querySelector('.history-candidates [role="region"]');
    expect(panel).not.toBeNull();
    for (const next of [
      'failed',
      'running',
      'notice',
      'stopping',
      'cancelled',
      'running',
      'done',
      'failed',
    ]) {
      render(next);
      if (next === 'notice') expect(container.textContent).toContain('진행 상태 확인 필요');
      expect(button() === opened, next).toBe(true);
      expect(getComputedStyle(opened.closest('.training-history')!).display === 'none').toBe(
        !['failed', 'cancelled'].includes(next),
      );
      expect(opened.textContent).toBe(trainingState.history.hideNext);
      expect(container.querySelector('.history-candidates [role="region"]') === panel).toBe(true);
    }
    act(() => opened.click());
    expect(container.contains(panel)).toBe(false);
  } finally {
    act(() => root.unmount());
    container.remove();
    client.clear();
    vi.unstubAllGlobals();
  }
});
