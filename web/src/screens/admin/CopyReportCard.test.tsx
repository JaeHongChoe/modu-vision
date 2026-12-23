import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { CopyReport } from '../../api/setup';
import { copyReports as M } from '../../messages.adminSetup';
import { CopyReportCard } from './CopyReportCard';

let items: CopyReport[];
vi.mock('../../api/setupHooks', () => ({
  useCopyReports: () => ({ isSuccess: true, isPending: false, isError: false, data: { items } }),
}));

const page = () => renderToStaticMarkup(<CopyReportCard />);

describe('검사 사본 정리', () => {
  it('출력 폴더마다 지운 수와 남긴 수를 이유와 함께 보인다', () => {
    items = [
      {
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

  it('점검하지 않은 출력을 사본이 없는 출력으로 보이지 않는다', () => {
    items = [{ name: '새 출력', output: '/srv/new' }];
    expect(page()).toContain(M.notChecked);
    expect(page()).toContain(M.unrecordedValue(null, null));
  });
});
