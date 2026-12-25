import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { CopyFolderHold } from './CopyFolderHold';

const now = vi.hoisted(() => ({ admin: false, folders: undefined as unknown }));
vi.mock('../../api', async (original) => ({
  ...(await original<object>()),
  useCanAdminister: () => now.admin,
  useInspectionFolders: () => ({ data: now.folders }),
}));

const show = (folder: string) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <CopyFolderHold projectId="p1" folder={folder} />
    </MemoryRouter>,
  );

it('고른 복사 폴더에 사본을 넣지 않는 동안에만 까닭과 풀 수 있는 사람을 말한다', () => {
  now.folders = { input: [], output: ['out', 'ok'], outputHolds: { out: 'unconfirmed' } };
  expect(show('out')).toContain('사본을 넣지 않고 미뤄 둡니다. 서버 관리자가');
  expect(show('out')).not.toContain('href');
  expect(show('ok')).toBe('');
  expect(show('constructor')).toBe('');
  now.admin = true;
  expect(show('out')).toContain('href="/admin/folders"');
  // 서버가 모두 확인했으면 까닭을 보내지 않는다. 아직 읽지 못했을 때도 말하지 않는다.
  now.folders = { input: [], output: ['out'] };
  expect(show('out')).toBe('');
  now.folders = undefined;
  expect(show('out')).toBe('');
});

it.each(['no_answer', 'unconfirmed', 'missing', 'other'])(
  '까닭 %s에도 할 사람이 있다',
  (reason) => {
    now.folders = { input: [], output: ['out'], outputHolds: { out: reason } };
    expect(show('out')).toContain('서버 관리자');
  },
);
