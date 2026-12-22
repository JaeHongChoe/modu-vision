import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { BackupControls, BackupOverview } from '../../api/setup';
import { backups as M } from '../../messages.adminSetup';
import { drill as D, keep as K, schedule as S, startBackup as T } from '../../messages.serverCare';
import { BackupCard } from './BackupCard';

let data: BackupOverview;
let controls: BackupControls | undefined;
vi.mock('../../api/setupHooks', () => ({
  useBackups: () => ({ isSuccess: true, isPending: false, isError: false, data }),
  useBackupControls: () => ({ data: controls }),
  useBackupAction: () => ({ isPending: false, error: null, mutate: () => {}, reset: () => {} }),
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

describe('예약 상태와 관리 작업', () => {
  beforeEach(() => {
    data = {
      teamInstall: true,
      schedule: 'active',
      intervalSeconds: 86400,
      alertAfterSeconds: 93600,
    };
    controls = {
      start: { blockedBy: null, runningWork: { training: 0, inspections: 0, other: 0 } },
      keep: { count: 7, source: 'environment', environmentCount: 7, changeable: true },
      drill: null,
      scheduleCommands: [],
    };
  });

  it('실패 사유를 실패 시각과 함께 보이고, 사유가 없는 이전 기록은 없다고 알린다', () => {
    data.scheduledFailureAt = '2026-12-22T03:00:00Z';
    data.scheduledFailureReason = '디스크 여유 공간이 부족합니다.';
    expect(page()).toContain('디스크 여유 공간이 부족합니다.');
    data.scheduledFailureReason = null;
    expect(page()).toContain(S.noReason);
  });

  it('예약이 없으면 설치 명령을 그대로 보인다', () => {
    data.schedule = 'missing';
    controls!.scheduleCommands = ['cd /srv/app', 'deploy/install-service'];
    controls!.start.blockedBy = 'no_schedule';
    const html = page();
    expect(html).toContain(S.missing);
    expect(html).toContain('cd /srv/app\ndeploy/install-service');
    expect(html).toContain(T.blocked.no_schedule);
    expect(html).not.toContain(T.submit);
  });

  it('알림 기한이 예약 간격보다 짧으면 알린다', () => {
    expect(page()).not.toContain(S.alertShort);
    data.intervalSeconds = 7 * 86400;
    expect(page()).toContain(S.alertShort);
  });

  it('읽지 못한 알림 기한과 예약 간격을 꺼짐이나 0으로 보이지 않는다', () => {
    data.alertAfterSeconds = 0;
    expect(page()).toContain('<td>꺼짐</td>');
    data.alertAfterSeconds = null;
    data.intervalSeconds = null;
    const html = page();
    expect(html).not.toContain('<td>꺼짐</td>');
    expect(html).toContain(S.alertAfter(null));
    expect(html).toContain(`<td>${S.every(null)}</td>`);
  });

  it('멈춘 시계와 끝나지 않은 백업을 알린다', () => {
    data.lastSuccessAhead = true;
    data.scheduledCutAt = '2026-12-22T03:00:00Z';
    expect(page()).toContain(S.ahead);
    expect(page()).toContain('끝나지 않았습니다');
  });

  it('학습이 실행 중이면 확인하기 전에는 시작할 수 없다', () => {
    controls!.start.runningWork = { training: 2, inspections: 1, other: 0 };
    const html = page();
    expect(html).toContain(T.accept({ training: 2, inspections: 1, other: 0 }));
    expect(html).toMatch(new RegExp(`<button[^>]*disabled[^>]*>${T.submit}</button>`));
  });

  it('보관 개수의 우선순위를 보이고, 읽지 못한 개수를 기본값으로 보이지 않는다', () => {
    expect(page()).toContain(K.precedence(7));
    controls!.keep = {
      count: null,
      source: 'saved',
      environmentCount: 7,
      error: '파일 손상',
      changeable: true,
    };
    const html = page();
    expect(html).toContain('파일 손상');
    expect(html).not.toContain(K.current(7));
  });

  it('대조 기준이 부족한 점검을 일치로 보이지 않는다', () => {
    controls!.drill = {
      state: 'unverified',
      startedAt: '2026-12-22T03:00:00Z',
      archive: 'a.tar.gz',
      latest: false,
    };
    const html = page();
    expect(html).toContain(D.state.unverified);
    expect(html).toContain(D.notLatest);
    expect(html).not.toContain(`<strong>${D.state.succeeded}</strong>`);
  });
});
