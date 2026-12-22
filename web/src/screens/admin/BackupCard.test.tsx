import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { BackupOverview } from '../../api/setup';
import { backups as M } from '../../messages.adminSetup';
import { BackupCard } from './BackupCard';

let data: BackupOverview;
vi.mock('../../api/setupHooks', () => ({
  useBackups: () => ({ isSuccess: true, isPending: false, isError: false, data }),
}));

const page = () =>
  renderToStaticMarkup(
    <MemoryRouter>
      <BackupCard />
    </MemoryRouter>,
  );

describe('백업 파일 전체 크기', () => {
  beforeEach(() => {
    data = {
      teamInstall: true,
      schedule: 'active',
      files: {
        count: 9,
        bytes: 9 * 1024 ** 3,
        keptCount: 2,
        keptBytes: 3 * 1024 ** 3,
        nextFits: true,
      },
    };
  });

  it('전체 크기와 자동으로 지우지 않는 백업의 크기를 함께 보인다', () => {
    const html = page();
    expect(html).toContain(M.filesTotal(9, '9.0 GiB'));
    expect(html).toContain(M.filesKept(2, '3.0 GiB'));
    expect(html).not.toContain(M.lowSpace);
  });

  it('다음 백업을 저장할 공간이 부족하면 경고한다', () => {
    data.files!.nextFits = false;
    expect(page()).toContain(M.lowSpace);
  });

  it('폴더를 읽지 못하면 크기를 0으로 보이지 않는다', () => {
    data.files = null;
    expect(page()).toContain(M.filesUnknown);
    expect(page()).not.toContain(`<td>${M.filesTotal(0, '0 B')}</td>`);
  });
});
