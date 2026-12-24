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

it('옮기지 못한 까닭과, 다른 이름으로 옮긴 사본의 두 경로를 적는다', () => {
  const item = {
    run: 'abcdef0123',
    photoId: 3,
    name: 'part.png',
    folder: 'out',
    at: '2026-12-01T05:12:00Z',
  };
  const waiting = { ...item, state: 'waiting' as const, place: '재검', target: '합격' };
  const shown = show({
    waiting: 2,
    noted: 2,
    items: [
      { ...waiting, reason: 'copy_not_on_record' },
      { ...waiting, reason: 'SomethingElse' },
      {
        ...item,
        state: 'noted',
        reason: 'copy_name_taken',
        path: '불합격/part (보존 1).png',
        taken: '불합격/part.png',
      },
      { ...item, state: 'noted', reason: 'stage_left', path: '.0123' },
    ],
  });
  expect(shown).toContain('현재 판정의 폴더로 옮기지 못한 사본이 있습니다');
  expect(shown).toContain('서버가 만든 사본인지 확인하지 못해 옮기지 않음');
  expect(shown).not.toContain('SomethingElse');
  expect(shown).toContain('이름이 같은 다른 파일(불합격/part.png)이 있어');
  expect(shown).toContain('불합격/part (보존 1).png');
  expect(shown).toContain('준비 폴더(.0123)');
  // 옮기지 못한 사본은 기록할 수 없고, 확인할 파일은 기록해야 빠진다
  expect(shown.split('확인 내용 기록').length - 1).toBe(2);
  expect(show({ noted: 1, items: [] })).toContain('판정별 복사 폴더에서 확인할 파일이 있습니다');
});

it('합격 폴더의 파일이 사본과 다르면 옮길 곳을 적지 않고 그 사실을 적는다', () => {
  const item = {
    run: 'abcdef0123',
    photoId: 3,
    name: 'part.png',
    folder: 'out',
    at: '2026-12-01T05:12:00Z',
    state: 'waiting' as const,
    place: '합격',
  };
  const edited = { ...item, target: '합격', reason: 'folder_changed_name_taken' };
  const shown = show({ waiting: 1, items: [edited] });
  expect(shown).toContain('합격 폴더의 파일이 서버가 저장한 사본과 다릅니다');
  expect(shown).toContain('합격 폴더에 있는 같은 이름의 파일이 서버가 저장한 사본과 다름');
  expect(shown).not.toContain('옮길 곳');
  expect(shown).not.toContain('다른 폴더가 연결되어');
  const both = show({
    waiting: 2,
    items: [edited, { ...item, photoId: 4, target: '불합격', reason: 'copy_replaced' }],
  });
  expect(both).toContain('현재 판정의 폴더로 옮기지 못한 사본이 있습니다');
  expect(both).toContain('옮기는 동안 같은 이름으로 다른 파일이 저장되어');
  expect(both).toContain('옮길 곳 불합격 폴더');
});

it('사본을 만든 폴더가 연결되어 있지 않은 줄만 기록할 수 있고, 같은 폴더의 줄은 한꺼번에 기록한다', () => {
  const waiting = {
    run: 'abcdef0123',
    name: 'part.png',
    folder: 'out',
    at: '2026-12-01T05:12:00Z',
    state: 'waiting' as const,
    target: '불합격',
  };
  const lines = (...reasons: string[]) =>
    show({
      waiting: reasons.length,
      items: reasons.map((reason, index) => ({ ...waiting, photoId: index + 1, reason })),
    });
  const one = lines('folder_changed', 'folder_changed_name_taken', 'timeout');
  expect(one.split('확인 내용 기록').length - 1).toBe(1);
  expect(one).toContain('파일을 먼저 확인하십시오');
  expect(one).not.toContain('한꺼번에 기록');
  expect(lines('folder_changed', 'folder_changed')).toContain('사본 2장 한꺼번에 기록');
});
