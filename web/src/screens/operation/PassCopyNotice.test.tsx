import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import type { Project } from '../../api';
import type { PassCopyIssues } from '../../api/generated';
import { PassCopyNotice } from './PassCopyNotice';

vi.mock('../../api', async (original) => ({
  ...(await original<object>()),
  useApi: () => ({}),
  useInspectionFolders: () => ({ data: undefined }),
}));
vi.mock('../../api/operationDay', () => ({ useOperationDay: () => ({ data: undefined }) }));
vi.mock('../../components/Toast', () => ({ useToast: () => () => undefined }));

const show = (issues: Partial<PassCopyIssues>) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PassCopyNotice
          project={{ id: 'p1' } as Project}
          issues={{ missing: 0, waiting: 0, items: [], ...issues }}
          onChanged={() => undefined}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );

const UNREAD =
  '2026-12-01 05:10부터 프로젝트 설정을 읽을 수 없어 합격 폴더의 사본을 재검 폴더로 옮겼습니다.';

it('프로젝트 설정을 읽지 못하면 언제부터 합격 사본을 재검 폴더로 옮겼는지 알린다', () => {
  const shown = show({ settingsUnreadSince: '2026-12-01T05:10:00Z' });
  expect(shown).toContain('프로젝트 설정을 읽을 수 없어 합격 사본을 재검 폴더로 옮겼습니다');
  expect(shown).toContain(UNREAD);
  expect(shown).toContain('합격인 사진의 사본은 합격 폴더로 돌아갑니다.');
  expect(shown).not.toContain('옮기지 못');
});

it('찾지 못한 사본이 함께 있으면 그 제목을 두고 두 사실을 모두 말한다', () => {
  const item = { run: 'abcdef0123', photoId: 3, name: 'part.png', folder: 'out' };
  const shown = show({
    missing: 1,
    settingsUnreadSince: '2026-12-01T05:10:00Z',
    items: [{ ...item, state: 'missing', at: '2026-12-01T05:12:00Z' }],
  });
  expect(shown).toContain('합격을 거둔 사진의 사본을 확인하십시오');
  expect(shown).toContain(UNREAD);
  expect(show({ waiting: 1, items: [{ ...item, state: 'waiting', at: '' }] })).not.toContain(
    '프로젝트 설정을 읽을 수 없어',
  );
});
