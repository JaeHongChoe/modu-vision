import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { AdminSummary as Summary } from '../../api/setup';
import { summary as M } from '../../messages.adminSetup';
import { AdminSummary } from './AdminSummary';

let data: Summary;
vi.mock('../../api', () => ({ useGpus: () => ({ isError: false, data: undefined }) }));
vi.mock('../../api/setupHooks', () => ({
  setupKeys: {},
  SummaryListChanged: class extends Error {},
  useAdminSummary: () => ({ data, error: null, isError: false, isPending: false }),
}));

const GB = 1024 ** 3;
const storage = () => {
  const html = renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AdminSummary team={false} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return html.split('<li>').find((tile) => tile.includes('id="summary-storage"')) ?? '';
};

describe('관리 요약의 저장 공간', () => {
  it('확인을 기다리는 사본 정리와 쓰지 못한 사본이 있으면 정상으로 표시하지 않는다', () => {
    data = {
      storage: {
        totalBytes: 500 * GB,
        freeBytes: 300 * GB,
        minimumFreeBytes: 20 * GB,
        lowSpace: false,
      },
      backup: { teamInstall: false, schedule: 'unknown' },
      alerts: { projectsChecked: 1 },
      pretrained: { enabled: true, approved: 1, total: 1, states: {} },
    };
    expect(storage()).toContain('data-tone="ok"');
    data.storage.copyQuestions = [
      { name: '보관함', output: '/srv/out', count: 1_250, total: 1_260 },
    ];
    const asked = storage();
    expect(asked).toContain('data-tone="warn"');
    expect(asked).toContain(M.storage.question('보관함', 1_250, 1_260));
    expect(asked).toContain('href="/admin/storage#copy-reports-title"');
    data.storage.copyQuestions = [];
    data.alerts.copiesWaiting = [{ name: '보관함', output: '/srv/out', cause: 'full', count: 7 }];
    const full = storage();
    expect(full).toContain('data-tone="warn"');
    expect(full).toContain(M.storage.waiting('보관함', 'full', 7));
  });
});
