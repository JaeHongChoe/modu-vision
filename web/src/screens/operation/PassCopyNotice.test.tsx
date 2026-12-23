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

const TITLE = {
  withdrawn: '합격을 거둔 사진의 사본을 확인하십시오',
  found: '합격 폴더에 합격 기록이 없는 사본이 있었습니다',
  unclear: '합격 사본이 만들어졌는지 확인하십시오',
  elsewhere: '합격 사진의 사본이 합격 폴더에 없습니다',
  waiting: '현재 판정의 폴더로 옮기지 못한 사본이 있습니다',
  unread: '프로젝트 설정을 읽을 수 없어 합격 사본을 재검 폴더로 옮겼습니다',
};
/** 사람이 먼저 처리해야 하는 순서 */
const FINDINGS = [
  ['missing', TITLE.withdrawn],
  ['released', TITLE.withdrawn],
  ['unconfirmed', TITLE.withdrawn],
  ['found', TITLE.found],
  ['unclear', TITLE.unclear],
  ['elsewhere', TITLE.elsewhere],
  ['waiting', TITLE.waiting],
  ['settingsUnreadSince', TITLE.unread],
] as const;

it('어떤 조합에서도 제목은 사람이 가장 먼저 처리할 일을 말한다', () => {
  for (let set = 1; set < 2 ** FINDINGS.length; set += 1) {
    const chosen = FINDINGS.filter((_, i) => set & (1 << i));
    const issues = Object.fromEntries(
      chosen.map(([key]) => [key, key === 'settingsUnreadSince' ? '2026-12-01T05:10:00Z' : 1]),
    ) as Partial<PassCopyIssues>;
    const name = chosen.map(([key]) => key).join(', ');
    expect(show(issues), name).toContain(`<b>${chosen[0]![1]}</b>`);
  }
});

it('폴더를 확인하다가 찾은 사본은 어디에서 어디로 옮겼는지 말하고, 아직 있으면 꺼냈다고 밝혀야 기록한다', () => {
  const item = { run: 'abcdef0123', photoId: 3, name: 'part.png', folder: 'out', at: '' };
  const shown = show({
    found: 3,
    elsewhere: 1,
    items: [
      {
        ...item,
        state: 'found',
        finding: 1,
        place: '재검',
        file: '재검/합격에서_옮김-part.png',
        other: 'part.png',
      },
      { ...item, state: 'found', finding: 2, place: '합격', file: '합격/part.png' },
      { ...item, state: 'found', finding: 3, place: null, file: 'part.png' },
      {
        ...item,
        state: 'elsewhere',
        finding: 4,
        place: '불합격',
        target: '합격',
        file: '불합격/part.png',
      },
    ],
  });
  const rows = shown.split('<li>').slice(1);
  expect(rows[0]).toContain('합격 폴더에서 재검 폴더로 옮김');
  expect(rows[0]).toContain('재검/합격에서_옮김-part.png');
  expect(rows[0]).toContain('이름이 같고 내용이 다른 파일이 있어 둘 다 남겼습니다: part.png');
  expect(rows[0]).toContain('확인 내용 기록');
  expect(rows[1]).toContain('아직 합격 폴더에 있음');
  expect(rows[1]).toContain('사본을 꺼냈음을 기록');
  expect(rows[2]).toContain('옮기기 전에 합격 폴더에서 없어짐');
  expect(rows[3]).toContain('지금 불합격 폴더, 기록에는 합격 폴더');
  expect(rows[3]).toContain('불합격/part.png');
});
