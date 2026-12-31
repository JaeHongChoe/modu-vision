import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { CopyReport } from '../../api/setup';
import { copyReports as M } from '../../messages.adminSetup';
import { CopyReportCard } from './CopyReportCard';

let items: CopyReport[];
vi.mock('../../api/setupHooks', () => ({
  useCopyReports: () => ({ isSuccess: true, isPending: false, isError: false, data: { items } }),
  useConfirmCopyRemoval: () => ({ isPending: false, error: null, mutate: vi.fn() }),
}));

const page = (team = true) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <CopyReportCard team={team} />
    </MemoryRouter>,
  );

describe('검사 사본 정리', () => {
  it('허용한 경로 밖의 출력은 사본을 세지 못한 이유와 서버 폴더 링크를 보인다', () => {
    const error = '이 출력 폴더는 허용한 경로 밖에 있습니다.';
    items = [
      {
        folderId: 'f1',
        name: '보관함',
        output: '/srv/out',
        outsideRoots: true,
        error,
        unrecorded: 2,
      },
    ];
    const html = page();
    expect(html).toContain(error);
    expect(html).toContain('href="/admin/folders"');
    expect(html).toContain('관리 → 서버 폴더');
    expect(html).not.toContain(M.unrecordedNote);
    expect(html).toContain(M.unchecked);
    items = [
      {
        folderId: 'f1',
        name: '보관함',
        output: '/srv/out',
        error: '출력 폴더를 읽을 수 없습니다.',
      },
    ];
    expect(page()).not.toContain('/admin/folders');
  });

  it('출력 폴더마다 지운 수와 남긴 수를 이유와 함께 보인다', () => {
    items = [
      {
        folderId: 'f1',
        name: '보관함',
        output: '/srv/out',
        checkedAt: 1_800_000_000,
        days: 30,
        removed: 12,
        removedTotal: 1_340,
        removedAt: 1_800_000_000,
        left: { not_expired: 7, before_period: 5, changed: 2, input: 0 },
        unrecorded: 0,
      },
    ];
    const html = page();
    expect(html).toContain('보관함');
    expect(html).toContain('마지막 점검 12장 · 누적 1,340장');
    expect(html).toContain(M.leftValue(M.reasons.not_expired!, 7));
    expect(html).toContain(M.leftValue(M.reasons.before_period!, 5));
    expect(html).toContain(M.leftValue(M.reasons.changed!, 2));
    expect(html).not.toContain(M.reasons.input);
    expect(html).not.toContain(M.unrecordedNote);
  });

  it('기록이 없는 사본은 수와 위치를 알리고 직접 지우도록 안내한다', () => {
    items = [
      {
        folderId: 'f1',
        name: '보관함',
        output: '/srv/out',
        checkedAt: 1_800_000_000,
        days: 0,
        unrecorded: 3_200,
        unrecordedAt: 1_800_000_000,
        unrecordedFolders: ['합격', '분류 · 나사'],
      },
    ];
    const html = page();
    expect(html).toContain('3,200장');
    expect(html).toContain('위치: 합격, 분류 · 나사');
    expect(html).toContain(M.unrecordedNote);
    expect(html).toContain(M.daysValue(0));
  });

  it('임시 이름으로 남은 파일은 이름과 원래 위치를 보인다', () => {
    items = [
      {
        folderId: 'f1',
        name: '보관함',
        output: '/srv/out',
        checkedAt: 1_800_000_000,
        left: { unavailable: 1 },
        waiting: { '.modu-expired-0a': '합격/1-사진.jpg', '.modu-expired-0b': '' },
      },
    ];
    const html = page();
    expect(html).toContain(M.waitingNote);
    expect(html).toContain('.modu-expired-0a');
    expect(html).toContain(M.waitingPath('합격/1-사진.jpg'));
    expect(html).toContain(M.waitingPath(''));
  });

  const waiting = (confirmedAt: number | null): CopyReport => ({
    folderId: 'f1',
    name: '보관함',
    output: '/srv/out',
    checkedAt: 1_800_000_000,
    days: 30,
    left: { not_expired: 10, unconfirmed: 1_250 },
    question: {
      count: 1_250,
      total: 1_260,
      serverTime: 1_800_000_000,
      newestAt: 1_768_000_000,
      until: 1_797_408_000,
      confirmedAt,
    },
  });

  it('한 번에 지울 사본이 많으면 장수와 두 날짜를 보이고 확인을 받는다', () => {
    items = [waiting(null)];
    const html = page();
    expect(html).toContain(M.question.lead(1_250, 1_260));
    expect(html).toContain('1,250장');
    expect(html).toContain(M.question.serverTime);
    expect(html).toContain(M.question.newest);
    expect(html).toContain(M.question.confirm(1_250));
    expect(html).toMatch(/<button[^>]*disabled[^>]*>[^<]*(<[^>]*>)*사본 지우기/);
    expect(html).toContain(M.leftValue(M.reasons.unconfirmed!, 1_250));
    expect(html).toContain(M.question.waits);
    expect(html).toContain('type="password"');
    // 계정이 없는 설치에서는 화면을 쓰는 사람이 비밀번호 없이 답한다.
    expect(page(false)).not.toContain('type="password"');
    expect(page(false)).toContain(M.question.confirm(1_250));
  });

  it('확인한 뒤에는 다시 묻지 않는다', () => {
    items = [waiting(1_800_000_100)];
    const html = page();
    expect(html).toContain('사본을 지우는 중입니다');
    expect(html).not.toContain('type="password"');
  });

  it('점검하지 않은 출력을 사본이 없는 출력으로 보이지 않는다', () => {
    items = [{ folderId: 'f2', name: '새 출력', output: '/srv/new' }];
    expect(page()).toContain(M.notChecked);
    expect(page()).toContain(M.unrecordedValue(null, null));
    expect(page()).toContain(`<td>${M.unchecked}</td>`);
  });
});
