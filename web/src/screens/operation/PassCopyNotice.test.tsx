import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import type { Api, Project } from '../../api';
import type { PassCopyIssues } from '../../api/generated';
import { withdrawalBook, withWithdrawals } from '../../api/withdrawalWarnings';
import { withdrawal } from '../../messages';
import { overview } from '../../messages.operation';
import { servedCopies } from '../../testCopies';
import { acknowledgeText, PassCopyNotice } from './PassCopyNotice';

const now = vi.hoisted(() => ({ api: {} as object }));
vi.mock('../../api', async (original) => ({
  ...(await original<object>()),
  useApi: () => now.api,
  useInspectionFolders: () => ({ data: undefined }),
}));
vi.mock('../../api/operationDay', () => ({ useOperationDay: () => ({ data: undefined }) }));
vi.mock('../../components/Toast', () => ({ useToast: () => () => undefined }));

beforeEach(() => {
  now.api = {};
});

const warnings = (issues: Partial<PassCopyIssues>) => servedCopies(issues).warnsPhoto!;

const show = (issues: Partial<PassCopyIssues>) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PassCopyNotice
          project={{ id: 'p1' } as Project}
          issues={{
            missing: 0,
            waiting: 0,
            warnsPhoto: warnings(issues),
            items: [],
            next: null,
            ...issues,
          }}
          onChanged={() => undefined}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );

/** 운영 현황을 그 답으로 읽은 창에서 알림을 그린다. */
async function told(...answers: Partial<PassCopyIssues>[]) {
  let answer: object = {};
  const api = withWithdrawals({ operationsStatus: async () => answer } as unknown as Api);
  for (const issues of answers) {
    answer = {
      passCopyWarning: issues.inPassFolder ? '사본을 확인하십시오.' : null,
      passCopyIssues: {
        missing: 0,
        waiting: 0,
        warnsPhoto: warnings(issues),
        items: [],
        next: null,
        ...issues,
      },
    };
    await api.operationsStatus('p1');
  }
  now.api = api;
  return show(answers.at(-1) ?? {});
}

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
    items: [{ ...item, warnsPhoto: true, state: 'missing', at: '2026-12-01T05:12:00Z' }],
  });
  expect(shown).toContain(overview.passCopy.titleMissingUnknown);
  expect(shown).toContain(UNREAD);
  expect(
    show({ waiting: 1, items: [{ ...item, warnsPhoto: false, state: 'waiting', at: '' }] }),
  ).not.toContain('프로젝트 설정을 읽을 수 없어');
});

const TITLE = {
  withdrawn: '합격을 거둔 사진의 사본을 확인하십시오',
  found: '합격 폴더에 합격 기록이 없는 사본이 있었습니다',
  replaced: '합격 폴더에 판정한 사진과 내용이 다른 파일이 있었습니다',
  unlisted: '합격 폴더에 기록과 맞지 않는 파일이 있습니다',
  unclear: '합격 사본이 만들어졌는지 확인하십시오',
  elsewhere: '합격 사진의 사본이 합격 폴더에 없습니다',
  waiting: '현재 판정의 폴더로 옮기지 못한 사본이 있습니다',
  unread: '프로젝트 설정을 읽을 수 없어 합격 사본을 재검 폴더로 옮겼습니다',
  notCompared: '판정별 복사 폴더의 사본을 아직 확인하지 못했습니다',
};
/** 사람이 먼저 처리해야 하는 순서 */
const FINDINGS = [
  ['missing', overview.passCopy.titleMissingUnknown],
  ['released', TITLE.withdrawn],
  ['unconfirmed', TITLE.withdrawn],
  ['found', TITLE.found],
  ['replaced', TITLE.replaced],
  ['unlisted', TITLE.unlisted],
  ['foreign', TITLE.unlisted],
  ['unclear', TITLE.unclear],
  ['elsewhere', TITLE.elsewhere],
  ['waiting', TITLE.waiting],
  ['settingsUnreadSince', TITLE.unread],
  ['notCompared', TITLE.notCompared],
] as const;

const VALUE: Partial<PassCopyIssues> = {
  settingsUnreadSince: '2026-12-01T05:10:00Z',
  notCompared: { since: '2026-12-01T05:10:00Z', folders: [], inspections: 1 },
};

it('어떤 조합에서도 제목은 사람이 가장 먼저 처리할 일을 말한다', () => {
  for (let set = 1; set < 2 ** FINDINGS.length; set += 1) {
    const chosen = FINDINGS.filter((_, i) => set & (1 << i));
    const issues = Object.fromEntries(
      chosen.map(([key]) => [key, VALUE[key] ?? 1]),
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
        warnsPhoto: false,
        finding: 1,
        place: '재검',
        file: '재검/합격에서_옮김-part.png',
        other: 'part.png',
      },
      {
        ...item,
        warnsPhoto: true,
        inPassFolder: true,
        state: 'found',
        finding: 2,
        place: '합격',
        file: '합격/part.png',
      },
      { ...item, warnsPhoto: false, state: 'found', finding: 3, place: null, file: 'part.png' },
      {
        ...item,
        state: 'elsewhere',
        warnsPhoto: false,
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

it('사본의 이름으로 있던 다른 파일은 옮긴 자리와 합격 폴더에서 쓰던 이름을 말하고, 담당자가 기록할 수 있다', () => {
  const shown = show({
    replaced: 1,
    items: [
      {
        run: 'abcdef0123',
        photoId: 3,
        name: 'part.png',
        folder: 'out',
        at: '',
        state: 'replaced',
        warnsPhoto: false,
        finding: 1,
        place: '불합격',
        file: '불합격/합격에서_옮김-part.png',
        other: 'part.png',
      },
    ],
  });
  expect(shown).toContain('합격 폴더에 있던 파일 1개는 내용이 판정한 사진과 다릅니다.');
  const row = shown.split('<li>')[1];
  expect(row).toContain('판정한 사진과 내용이 다른 파일');
  expect(row).toContain('합격 폴더에서 불합격 폴더로 옮김');
  expect(row).toContain('불합격/합격에서_옮김-part.png');
  expect(row).toContain('합격 폴더에서의 이름: part.png');
  expect(row).not.toContain('둘 다 남겼습니다');
  expect(row).toContain('확인 내용 기록');
});

it('비교하지 못한 폴더와 검사는 언제부터인지와 까닭, 할 일을 말한다', () => {
  const shown = show({
    notCompared: {
      since: '2026-12-01T05:10:00Z',
      folders: [
        { folder: '가', reason: 'no_answer' },
        { folder: '나', reason: 'unconfirmed' },
        { folder: '다', reason: 'missing' },
        { folder: '라', reason: 'other' },
      ],
      inspections: 2,
    },
  });
  expect(shown).toContain('2026-12-01 05:10부터 아래 내용을 확인하지 못해');
  expect(shown).toContain('합격이 아닌 사진의 사본이 합격 폴더에 남아 있을 수 있습니다.');
  const rows = shown.split('<li>').slice(1);
  expect(rows).toHaveLength(5);
  expect(rows[0]).toContain('폴더가 응답하지 않습니다.');
  expect(rows[1]).toContain('복사 폴더 확인을 누르기 전에는 사본을 새로 넣지 않습니다.');
  expect(rows[2]).toContain('서버가 넣은 확인 파일이 없습니다.');
  expect(rows[3]).toContain('등록한 폴더가 아닌 다른 폴더가 연결되어 있습니다.');
  expect(rows[4]).toContain('검사 2건: 사본의 기록을 읽지 못했습니다.');
});

it('기록에 없는 사본은 검사 링크 없이 위치를 말하고, 옮기지 못한 사본은 까닭을 말한다', () => {
  const shown = show({
    unlisted: 1,
    foreign: 1,
    waiting: 1,
    items: [
      {
        run: '',
        photoId: 0,
        name: null,
        folder: 'out',
        at: '',
        state: 'unlisted',
        warnsPhoto: false,
        finding: 1,
        place: '합격',
        file: '외관_복사 2026-12-01_051000/합격',
      },
      {
        run: 'abcdef0123',
        photoId: 3,
        name: 'part.png',
        folder: 'out',
        at: '',
        state: 'foreign',
        warnsPhoto: false,
        finding: 2,
        place: '합격',
        file: '합격/part.png',
      },
      {
        run: 'abcdef0123',
        photoId: 4,
        name: 'next.png',
        folder: 'out',
        at: '',
        state: 'waiting',
        warnsPhoto: false,
        place: '불합격',
        target: '합격',
        file: 'next.png',
        cause: 'other_file',
      },
    ],
  });
  const rows = shown.split('<li>').slice(1);
  expect(rows[0]).toContain('기록에 없는 합격 사본');
  expect(rows[0]).toContain('외관_복사 2026-12-01_051000/합격');
  expect(rows[0]).toContain('확인 내용 기록');
  expect(rows[0]).not.toContain('<a ');
  expect(rows[1]).toContain('사진과 내용이 다른 파일');
  expect(rows[1]).toContain('<a ');
  expect(rows[2]).toContain('파일의 내용이 판정한 사진과 다름');
  expect(rows[2]).not.toContain('확인 내용 기록');
});

const MAY = '남아 있을 수 있습니다';
const inFolder = (n: string) =>
  `합격이 아니게 된 사진의 사본 ${n}개는 옮긴 것이 확인되지 않아 합격 폴더에 ${MAY}.`;
const bare = { run: 'abcdef0123', name: 'part.png', folder: 'out', at: '', place: '합격' };
const copy = (photoId: number, rest: object = {}) =>
  ({
    ...bare,
    photoId,
    state: 'waiting',
    target: '재검',
    warnsPhoto: true,
    inPassFolder: true,
    ...rest,
  }) as PassCopyIssues['items'][number];
const missing = copy(90, { state: 'missing', place: null, target: null, inPassFolder: false });

it('틀의 제목이 수를 적지 않는 때에만 합격 폴더에 남아 있을 수 있는 수를 가장 먼저 한 줄로 말한다', async () => {
  const many = { waiting: 1300, inPassFolder: 1204, items: [copy(3)], next: 20 };
  expect(await told(many)).not.toContain(MAY);
  expect(withdrawalBook(now.api as Api).copies('p1')).toBe(1204);
  const shown = await told({ ...many, missing: 1, items: [missing, copy(3)] });
  expect(withdrawalBook(now.api as Api).copies('p1')).toBe(0);
  expect(shown).toContain(inFolder('1,204'));
  // 쓰지 말라는 말은 화면 위의 경고가 서버의 문장으로 한 번만 한다 (WithdrawalWarnings)
  expect(shown).not.toContain('쓰지 마십시오');
  expect(shown.indexOf(MAY)).toBeLessThan(shown.indexOf('폴더가 연결되지 않았다면'));
  // 옮기지 못한 사본이 모두 합격 폴더를 떠났으면 말하지 않는다
  for (const none of [{ inPassFolder: 0 }, {}])
    expect(
      await told({ waiting: 1300, missing: 1, items: [missing], next: 20, ...none }),
    ).not.toContain('합격이 아니게 된 사진의 사본');
});

it('답의 수와 목록이 맞지 않으면 틀의 제목이 말하고 알림은 그 수를 말하지 않는다', async () => {
  const wrong = { waiting: 2, inPassFolder: 1, items: [copy(1), copy(2)] };
  const shown = await told(wrong);
  expect(withdrawalBook(now.api as Api).copies('p1')).toBeNull();
  expect(shown).not.toContain(withdrawal.counting);
  expect(shown).not.toContain(MAY);
  expect(shown).toContain('사본 2개를 현재 판정의 폴더로 아직 옮기지 못했습니다.');
});

it('틀에 경고가 없거나 알림이 든 답과 창이 적어 둔 수가 달라도 그 줄은 말없이 빠지지 않는다', async () => {
  const two = { waiting: 2, inPassFolder: 2, items: [copy(1), copy(2)], next: null };
  // 창에 이 프로젝트를 센 답이 없다.
  expect(await told()).not.toContain(inFolder('2'));
  expect(show(two)).toContain(withdrawal.counting);
  // 적어 둔 답이 더 새것이다. 화면이 새 답을 그리기 전까지 앞의 수를 지금의 수로 말하지 않는다.
  await told(two, {});
  expect(show(two)).toContain(withdrawal.counting);
  expect(show(two)).not.toContain(inFolder('2'));
  // 다른 프로젝트의 답은 이 프로젝트의 수를 바꾸지 않는다.
  await told({ ...two, missing: 1, items: [missing, ...two.items] });
  withdrawalBook(now.api as Api).read(1000, [['p2', {}]]);
  expect(show(two)).toContain(inFolder('2'));
  // 수는 있는데 경고의 문장이 없으면 틀에 제목이 없다. 알림이 그 수를 말한다.
  const api = withWithdrawals({
    operationsStatus: async () => ({ passCopyIssues: servedCopies({ missing: 0, ...two }) }),
  } as unknown as Api);
  await api.operationsStatus('p1');
  now.api = api;
  expect(show(two)).toContain(inFolder('2'));
});

it('합격 폴더에 남아 있을 수 있다고 센 행은 다른 폴더를 말하지 않고, 자리를 모르면 모른다고 한다 (WP5)', () => {
  const at = (rest: object) =>
    show({ waiting: 1, items: [copy(1, rest)] })
      .split('<li>')[1]!
      .split('</li>')[0]!;
  const unknown = '지금 있는 자리를 알 수 없음. 합격 폴더에 남아 있을 수 있음';
  for (const lies of [null, undefined, '재검', '불합격']) {
    const said = at({ place: lies });
    expect(said).toContain(`${unknown} · 옮길 곳 재검 폴더`);
    expect(said).not.toContain('지금 재검');
    expect(said).not.toContain('지금 불합격');
  }
  expect(at({ place: '합격' })).toContain('지금 합격 폴더, 옮길 곳 재검 폴더');
  expect(at({ place: '재검', target: '불합격', inPassFolder: false })).toContain(
    '지금 재검 폴더, 옮길 곳 불합격 폴더',
  );
  expect(at({ state: 'released', place: null, target: null })).toContain(unknown);
  expect(at({ state: 'found', finding: 1, place: null, target: null })).toContain(unknown);
  expect(at({ state: 'missing', place: null, target: null, inPassFolder: false })).not.toContain(
    '알 수 없음',
  );
});

it('창이 새 첫 목록을 적은 뒤 알림이 앞의 답을 그리는 동안 지난 남은 수와 단추를 말하지 않는다', async () => {
  const many = { waiting: 30, inPassFolder: 30, items: [copy(1)], next: 1 };
  const [button, rest] = [overview.passCopy.next, overview.passCopy.more(29)];
  expect(await told(many)).toContain(rest);
  await told(many, { ...many, waiting: 19, inPassFolder: 19 });
  const old = show(many);
  expect(old).not.toContain(rest);
  expect(old).not.toContain(button);
});

it('폴더가 바뀐 사본이 합격 폴더의 수에도 들면 두 문장이 서로 맞고, 거기에 있다고 하지 않는다 (WP9)', async () => {
  const shown = await told({
    waiting: 1,
    inPassFolder: 1,
    folderChanged: 1,
    missing: 1,
    items: [copy(1, { folderChanged: true, place: null }), missing],
  });
  expect(shown.split(inFolder('1'))).toHaveLength(2);
  expect(shown).toContain('연결되어 있어 사본이 있는지 확인하지 못했습니다.');
  expect(shown).not.toContain('합격 폴더에 있습니다');
  expect(shown).not.toContain('다른 폴더에 있습니다');
});

it('확인 양식은 사본이 아닌 행을 사본이라고 하지 않고 행에 보이는 파일을 말한다 (WP15)', () => {
  const at = (state: string, rest: object = {}) =>
    copy(7, { state, file: `재검/${state}.png`, finding: 1, ...rest });
  const single = '에 대해 확인한 내용을 기록합니다.';
  for (const state of ['missing', 'released', 'unconfirmed', 'unclear', 'found', 'elsewhere']) {
    expect(acknowledgeText([at(state)])).toBe('part.png의 사본' + single);
    expect(acknowledgeText([at(state), at(state)])).toBe('part.png, part.png의 사본 2개' + single);
  }
  const files: [object, string][] = [
    [at('foreign'), '파일 ‘재검/foreign.png’'],
    [at('replaced'), '파일 ‘재검/replaced.png’'],
    [at('foreign', { file: null }), '파일 ‘part.png’'],
    [
      at('unlisted', { run: '', name: null, file: '외관_복사/합격' }),
      '‘외관_복사/합격’에 있는 기록에 없는 파일',
    ],
    [at('noted', { reason: 'stage_left', file: '.a21b' }), '준비 폴더 ‘.a21b’에 있는 파일'],
    [
      at('noted', { reason: 'copy_name_taken', other: '재검/b.png' }),
      '이름이 같았던 두 파일 ‘재검/noted.png’, ‘재검/b.png’',
    ],
  ];
  for (const [item, words] of files) {
    const row = item as PassCopyIssues['items'][number];
    expect(acknowledgeText([row])).toBe(words + single);
    expect(acknowledgeText([row, row])).toBe(`${words}, ${words} 항목 2건${single}`);
    expect(acknowledgeText([row, row])).not.toContain('사본');
  }
  expect(overview.passCopy.noteHint).not.toContain('사본');
});

it('사본의 수를 적는 문장은 모두 서버가 세는 단위로 말한다 (WP6)', () => {
  const M = overview.passCopy;
  const copies = [
    M.inPassFolder(2),
    M.missing(2),
    M.waiting(2),
    M.folderChanged(2),
    M.released(2),
    M.unconfirmed(2),
    M.unclear(2),
    M.found(2),
    M.elsewhere(2),
    M.moved(2),
    M.acknowledgeShown(2),
    M.target(['a', 'b'], 2),
  ];
  for (const text of copies) {
    expect(text).toMatch(/사본 2개|사본 가운데 2개/);
    expect(text).not.toMatch(/\d장/);
  }
  // 폴더, 파일과 항목을 세는 수
  expect(M.unlisted(2)).toContain('2곳');
  expect([M.foreign(2), M.replaced(2)].every((text) => /파일(이)? 2개/.test(text))).toBe(true);
  for (const text of [M.noted(2), M.acknowledged(2), M.more(2), M.notComparedRuns(2)])
    expect(text).toContain('2건');
});

it('서버가 지우지 않은 준비 폴더와 이름이 겹친 두 파일은 확인 번호별로 표시한다', () => {
  const photo = {
    state: 'noted' as const,
    warnsPhoto: false,
    run: 'first',
    photoId: 3,
    folder: '검사 결과',
    name: '부품.png',
    at: '2026-12-01T05:10:00Z',
    publication: 'first',
  };
  const shown = show({
    noted: 2,
    items: [
      { ...photo, finding: 1, reason: 'stage_left', file: '.kept' },
      {
        ...photo,
        finding: 2,
        reason: 'copy_name_taken',
        file: '불합격/부품 (보존 1234).png',
        other: '불합격/부품.png',
        place: '불합격',
      },
    ],
  });
  expect(shown).toContain('직접 확인할 항목이 2건');
  expect(shown).toContain('준비 폴더(.kept)');
  expect(shown).toContain('불합격/부품 (보존 1234).png');
  expect(shown).toContain('불합격/부품.png');
  expect(shown.match(/파일 확인 필요/g)).toHaveLength(2);
});

it('WP18 쓰기 뒤 더 이른 조회의 합계와 나머지를 현재 수로 말하지 않는다', async () => {
  const many = { waiting: 30, inPassFolder: 30, items: [copy(1)], next: 1 };
  expect(await told(many)).toContain(overview.passCopy.waiting(30));
  withdrawalBook(now.api as Api).acted('p1/run/r/photo/2', {
    passCopyWarning: '다시 확인하십시오.',
  });
  const body = show(many);
  expect(body).toContain(overview.passCopy.checkingBody);
  expect(body).not.toContain(overview.passCopy.waiting(30));
  expect(body).not.toContain(overview.passCopy.more(29));
});
