import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { Project } from '../../api';
import { NoInspectionModel } from './BeforeDesignation';

function notice(state: 'queued' | 'running' | 'stopping', operate = false) {
  const project: Project = {
    id: 'sample',
    name: '첫 학습',
    status: 'training',
    task: 'goodbad',
    normalLabel: '양품',
    reached: ['start', 'data', 'train'],
    access: operate
      ? { role: 'manager', actions: ['read', 'operate'] }
      : { role: 'inspector', actions: ['read', 'inspect'] },
    lastTraining: {
      id: 'first',
      kind: 'quick',
      state,
      createdAt: null,
      finishedAt: null,
      durationSeconds: null,
      createdBy: null,
    },
  };
  return renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <NoInspectionModel project={project} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
describe('첫 학습을 기다리는 동안의 운영 안내', () => {
  it.each([
    ['queued', '학습 대기 중입니다.'],
    ['running', '학습 중입니다.'],
    ['stopping', '학습을 중지하는 중입니다.'],
  ] as const)('%s 상태에서 담당자에게 다시 요청하지 않습니다', (state, message) => {
    const readOnly = notice(state);
    expect(readOnly).toContain(message);
    expect(readOnly).not.toMatch(/학습을 요청|학습 진행 확인|<button/);
    const manager = notice(state, true);
    expect(manager).toContain(message);
    expect(manager).toContain('학습 진행 확인');
  });
});
