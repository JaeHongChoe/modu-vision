import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { BackupControls, BackupOverview } from '../../api/setup';
import { formatEventTime } from '../../domain/format';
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
  ).replaceAll('&#x27;', "'");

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

  it('다음 예약 백업 때 지울 업그레이드 전 백업의 이름을 미리 보인다', () => {
    expect(page()).not.toContain('업그레이드 전 백업 1개를 지웁니다');
    data.files!.upgradesToRemove = ['20261201T010203Z-0123456789ab-Abcdefgh.tar.gz'];
    const html = page();
    expect(html).toContain('다음 예약 백업이 성공하면 업그레이드 전 백업 1개를 지웁니다.');
    expect(html).toContain('20261201T010203Z-0123456789ab-Abcdefgh.tar.gz');
  });

  it('기록이 없는 백업과 끝까지 읽을 수 없는 백업은 위치와 크기를 보이고 할 일을 알린다', () => {
    expect(page()).not.toContain('성공한 기록이 없는');
    const [plain, broken] = ['20261201T010203Z-0123456789ab-Abcdefgh', '20261202T030000000000000Z'];
    data.files!.withoutRecord = [
      { name: `${plain}.tar.gz`, folder: 'backups', bytes: 2 * 1024 ** 3 },
    ];
    data.files!.damaged = [
      { name: `${broken}.tar.gz`, folder: 'backups/scheduled', bytes: 5 * 1024 ** 3 },
    ];
    data.issues = ['backups_unreadable'];
    const html = page();
    expect(html).toContain(M.withoutRecord(1));
    expect(html).toContain(`backups/${plain}.tar.gz</bdi> · 2.0 GiB`);
    expect(html).toContain(M.damagedFiles(1));
    expect(html).toContain(`backups/scheduled/${broken}.tar.gz</bdi> · 5.0 GiB`);
    expect(html).toContain(M.issue.backups_unreadable);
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
    expect(page()).toContain('결과 없이 끝나 실패로 표시합니다');
  });

  it('성공도 실패도 남기지 못한 백업을 실패로 보인다', () => {
    data.history = [
      { kind: 'scheduled', result: 'unconfirmed', startedAt: '2026-12-22T03:00:00Z' },
    ];
    expect(page()).toContain('<strong>실패 · 결과 없이 끝남</strong>');
  });

  it('백업이 데이터와 같은 디스크에 있을 때와 확인할 수 없을 때를 다른 디스크로 보이지 않는다', () => {
    for (const same of [true, null]) {
      data.sameFileSystem = same;
      const html = page();
      expect(html).toContain(`<td>${M.placeState(same)}</td>`);
      expect(html).toContain(`<p class="prelabel-note warn">${M.sameDisk}</p>`);
      expect(html).not.toContain(M.placeState(false));
    }
    data.sameFileSystem = false;
    expect(page()).toContain(`<td>${M.placeState(false)}</td>`);
  });

  it('마지막 백업의 SHA-256과 업그레이드 전 백업의 보관 개수를 보인다', () => {
    data.lastArchive = 'a.tar.gz';
    data.lastArchiveSha256 = 'ab'.repeat(32);
    data.upgradeKeep = 3;
    const html = page();
    expect(html).toContain('ab'.repeat(32));
    expect(html).toContain('업그레이드 전 백업은 최근 3개를 남깁니다');
  });

  it('첫 백업에 필요한 공간을 모르면 충분하다고 보이지 않는다', () => {
    data.files = { count: 0, bytes: 0, keptCount: 0, keptBytes: 0, nextFits: null };
    expect(page()).toContain(M.firstSize);
  });

  it('복원이 대조하지 못한 저장소와 버전 순서를 알린다', () => {
    const receipt = {
      finishedAt: '2026-12-22T03:00:00Z',
      verified: true,
      modelFiles: 1,
      projects: 1,
      photos: 0,
      models: 1,
      decisions: 0,
    };
    data.lastRestore = { ...receipt, storesVerified: true, newerThanServer: false };
    expect(page()).toContain(M.storesVerified);
    expect(page()).not.toContain(M.versionUnknown);
    data.lastRestore = { ...receipt, storesVerified: false, newerThanServer: null };
    expect(page()).toContain(M.storesUnknown);
    expect(page()).toContain(M.versionUnknown);
    data.lastRestore = receipt;
    expect(page()).toContain(M.storesUnknown);
    expect(page()).not.toContain(M.storesVerified);
  });

  it('복원한 뒤 백업할 때로 되돌아온 라인 키와 계정을 백업 시각과 함께 보인다', () => {
    const receipt = {
      finishedAt: '2026-12-22T03:00:00Z',
      verified: true,
      modelFiles: 0,
      projects: 1,
      photos: 0,
      models: 0,
      decisions: 0,
    };
    const access = {
      backedUpAt: '2026-12-21T03:00:00Z',
      listed: true,
      lineKeysCount: 2,
      accountsCount: 3,
      openProjectsCount: 1,
      lineKeys: [
        { id: 'k1', name: '1호기', project: '하우징', issuedAt: '2026-12-01T00:00:00Z' },
        { id: 'k2', name: null, project: '하우징', issuedAt: null },
      ],
      accounts: [
        { username: 'admin', administrator: true, disabled: false, roles: [] },
        {
          username: 'member',
          administrator: false,
          disabled: true,
          roles: [{ project: '하우징', role: 'inspector' }],
        },
        { username: 'guest', administrator: false, disabled: false, roles: null },
      ],
      openProjects: [{ project: '하우징', role: 'viewer' }],
    };
    data.lastRestore = { ...receipt, access };
    let html = page();
    expect(html.replaceAll('&#x27;', "'")).toContain(
      M.accessLead(formatEventTime(access.backedUpAt), false),
    );
    expect(html).toContain('1호기');
    expect(html).toContain(M.accessUnnamed('k2'));
    expect(html).toContain('하우징 검사자');
    expect(html).toContain(M.accessState(true));
    expect(html).toContain(M.accessRoleUnknown);
    expect(html).toContain(M.accessDefault('보기 전용'));
    data.lastRestore = {
      ...receipt,
      access: { ...access, lineKeysCount: null, lineKeys: null, accounts: null, listed: false },
    };
    html = page();
    expect(html).toContain(M.accessKeys(null, false));
    expect(html).not.toContain(M.accessKeys(0, false));
    expect(html).toContain(M.accessTooLong);
    data.lastRestore = receipt;
    expect(page()).toContain(M.accessMissing(false));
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
