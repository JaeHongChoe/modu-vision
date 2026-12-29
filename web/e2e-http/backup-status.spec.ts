import { expect, test } from '@playwright/test';
import { api } from './site-helpers';

test('백업의 마지막 성공과 그 뒤의 미완료를 구분하고 새 설치의 복원 근거를 읽는다', async ({
  page,
}) => {
  const success = '2026-05-01T01:00:46+00:00';
  const start = '2026-05-03T01:00:07+00:00';
  const archive = '기록-'.repeat(20) + '이번주.tar.gz';
  const backup = {
    teamInstall: true,
    schedule: 'active',
    lastSuccessAt: success,
    nextRunAt: '2026-05-04T01:00:00+00:00',
    history: [
      { kind: 'scheduled', result: 'unconfirmed', startedAt: start },
      {
        kind: 'manual',
        result: 'succeeded',
        finishedAt: success,
        archive: '이전-경로/저장-위치\\' + archive,
        photos: 18,
        projects: 3,
        models: 1,
        decisions: 1,
        sizeBytes: 7123,
        durationSeconds: 0.1,
      },
    ],
    lastRestore: {
      finishedAt: success,
      verified: true,
      modelFiles: 2,
      projects: 3,
      photos: 18,
      models: 1,
      decisions: 1,
    },
  };
  await page.route('**/server/admin-summary', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), backup } });
  });
  let state = 'verified';
  await page.route('**/server/backups', async (route) => {
    const response = await route.fetch();
    const json =
      state === 'verified'
        ? backup
        : state === 'photos'
          ? { ...backup, lastRestore: { ...backup.lastRestore, photosVerified: true } }
          : state === 'legacy'
            ? {
                ...backup,
                history: [],
                lastSuccessAt: null,
                lastRestore: { ...backup.lastRestore, modelFiles: null, verified: false },
              }
            : {
                ...backup,
                history: [],
                historyIncomplete: true,
                lastRestore: null,
                restoreIncomplete: true,
              };
    await route.fulfill({ response, json });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin');
  const tile = page.locator('[aria-labelledby="summary-backup"]');
  await expect(tile).toHaveAttribute('data-tone', 'warn');
  await expect(tile).toContainText(/마지막 성공 2026-05-0[12]/);
  await expect(tile).toContainText('결과 없이 끝남');
  await expect(tile).toContainText(/결과 없이 끝남 · 시작 [\d-]+ \d\d:\d\d:07/);
  const zone = process.env.MV_TIMEZONE!;
  await expect(tile).toContainText(zone);
  await expect(tile).toContainText(/마지막 성공 [\d-]+ \d\d:\d\d:46/);
  let resume!: () => void;
  const delay = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route('**/server/disk-usage', async (route) => {
    await delay;
    await route.continue();
  });
  const disk = page.waitForResponse('**/server/disk-usage');
  await tile.getByRole('link', { name: '백업 열기' }).click();
  const heading = page.getByRole('heading', { name: '백업', exact: true });
  try {
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport();
  } finally {
    resume();
  }
  // 백업은 용량과 따로 열린다. 늦게 온 용량이 백업의 제목에서 초점과 자리를 빼앗지 않는다.
  await (await disk).finished();
  await expect(page.locator('[aria-labelledby="disk-server"]')).toHaveCount(0);
  await expect(heading).toBeFocused();
  const top = () => heading.evaluate((h) => h.getBoundingClientRect().top);
  // 제목은 화면 이름과 두 구분 바로 아래에 있다: 고정된 머리글에 가리지 않고 화면의 위쪽 절반에 보인다
  await expect.poll(top).toBeLessThan(768 / 2);
  expect(await top()).toBeGreaterThanOrEqual(65);
  const region = page.getByRole('region', { name: '백업' });
  const history = region.locator('table.backup-history tbody tr');
  await expect(history).toHaveCount(2);
  await expect(history.first()).toContainText('결과 없이 끝남');
  await expect(history.first()).toContainText('시작');
  await expect(history.first()).not.toContainText(/0장|0건|0초|0 Mi?B|성공/);
  await expect(history.last()).toContainText('1초 미만');
  await expect(region).toContainText(zone);
  await expect(history.first().locator('td').first()).toContainText(/\d\d:\d\d:07/);
  await expect(history.last().locator('td').first()).toContainText(/\d\d:\d\d:46/);
  await expect(history.first().locator('summary')).toHaveCount(0);
  const name = history.last().getByText(archive, { exact: true });
  await expect(name).toBeHidden();
  await history.last().getByText('백업 파일 이름', { exact: true }).click();
  await expect(name).toBeVisible();
  await expect(region).not.toContainText(/이전-경로|저장-위치/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    await page.evaluate(() => innerWidth),
  );
  await expect(region).toContainText('수량과 해시 일치');
  await expect(region).toContainText('모델 파일 2개');
  await expect(region).toContainText('경로 변경 전, 설정 파일 포함');
  await expect(region).toContainText('프로젝트 3개');
  await expect(region).toContainText('사진 18장');
  await expect(region).toContainText('모델 수량과 해시 일치');
  await expect(region).toContainText('검사 전에 사진을 원본과 대조하십시오.');
  await expect(region).not.toContainText('사진 목록과 파일 해시 일치');
  state = 'photos';
  await page.reload();
  await expect(region).toContainText('사진 목록과 파일 해시 일치');
  await expect(region).not.toContainText('검사 전에 사진을 원본과 대조하십시오.');
  state = 'legacy';
  await page.reload();
  await expect(region).toContainText('비교 기준이 없는 이전 형식');
  await expect(region).not.toContainText(/수량과 해시 일치|모델 파일 0개/);
  await expect(region).toContainText('복원 후');
  state = 'broken';
  await page.reload();
  await expect(region).toContainText('백업 기록 일부를 읽지 못했습니다');
  await expect(region).toContainText('복원 결과를 읽지 못했습니다');
  await expect(region).not.toContainText(/아직 백업 기록이 없습니다|수량과 해시 일치/);
});

test('관리 요약은 최근 성공 뒤 실패의 종료와 결과 없이 끝남의 시작을 각각 한 번만 표시한다', async ({
  page,
}) => {
  const success = '2026-05-01T01:00:20+00:00';
  const results = [
    { result: 'unconfirmed', startedAt: '2026-05-01T01:00:55+00:00' },
    { result: 'failed', finishedAt: '2026-05-01T01:00:42+00:00' },
    { result: 'unconfirmed', startedAt: '2026-05-01T01:00:39+00:00' },
    { result: 'failed', finishedAt: '2026-05-01T01:00:28+00:00' },
    { result: 'succeeded', finishedAt: success },
    { result: 'failed', finishedAt: '2026-05-01T01:00:14+00:00' },
  ];
  let history = results;
  await page.route('**/server/admin-summary', async (route) => {
    const response = await route.fetch();
    const backup = {
      teamInstall: true,
      schedule: 'active',
      lastSuccessAt: success,
      nextRunAt: '2026-05-02T01:00:20+00:00',
      history: history.map((record) => ({ kind: 'manual', ...record })),
    };
    await route.fulfill({ response, json: { ...(await response.json()), backup } });
  });
  await page.goto('/admin');
  const card = page.locator('[aria-labelledby="summary-backup"]');
  await expect(card).toHaveAttribute('data-tone', 'warn');
  await expect(card).toContainText(/마지막 성공 [\d-]+ \d\d:\d\d:20/);
  await expect(card).toContainText(/결과 없이 끝남 · 시작 [\d-]+ \d\d:\d\d:55/);
  await expect(card).toContainText(/백업 실패 · 종료 [\d-]+ \d\d:\d\d:42/);
  await expect(card.getByText(/결과 없이 끝남/)).toHaveCount(1);
  await expect(card.getByText(/백업 실패 · 종료/)).toHaveCount(1);
  const zone = process.env.MV_TIMEZONE!;
  await expect(card).toContainText('현장 시간대 · ' + zone);
  expect((await card.innerText()).split(zone)).toHaveLength(2);
  history = results.slice(4);
  await page.reload();
  await expect(card).toHaveAttribute('data-tone', 'ok');
  await expect(card).not.toContainText(/백업 실패|결과 없이 끝남/);
});

test('복원한 백업의 기준 시각과 첫 판정 시각을 대조한 뒤 전체 기간의 결정 기록을 연다', async ({
  page,
}) => {
  await api('/projects', { name: '복원 대조', task: 'classification' });
  const hash = '3a7f'.repeat(16);
  const full = {
    projects: 3,
    models: 1,
    modelFiles: 4,
    photos: 15,
    decisions: 21,
    verified: true,
    photosVerified: true,
    resetItems: [],
    archiveSha256: hash,
    decisionFilesVerified: true,
    snapshotAt: '2026-05-02T14:59:55Z',
    latestDecisionAt: '2026-05-01T13:03:24-04:00',
    finishedAt: '2026-05-06T04:05:36Z',
    undatedDecisions: 0,
    clockMismatch: false,
    access: {
      backedUpAt: '2026-05-02T14:59:55Z',
      listed: true,
      lineKeysCount: 1,
      accountsCount: 1,
      openProjectsCount: 0,
      lineKeys: [{ id: 'k1', name: '1호기', project: '하우징', issuedAt: '2026-05-01T00:00:00Z' }],
      accounts: [
        {
          username: 'member',
          administrator: false,
          disabled: false,
          roles: [{ project: '하우징', role: 'inspector' }],
        },
      ],
      openProjects: [],
    },
  };
  let receipt: Record<string, unknown> = full;
  const backup = () => ({
    teamInstall: true,
    schedule: 'active',
    lastSuccessAt: '2026-05-07T01:00:07Z',
    nextRunAt: '2026-05-08T01:00:00Z',
    history: [],
    lastRestore: receipt,
  });
  await page.route(/\/server\/admin-summary(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), backup: backup() } });
  });
  await page.route('**/server/backups', (route) => route.fulfill({ json: backup() }));
  const stamp = (iso: string) =>
    new Intl.DateTimeFormat('sv-SE', {
      timeZone: process.env.MV_TIMEZONE,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }).format(new Date(iso));
  await page.setViewportSize({ width: 1366, height: 768 });
  const tile = page.locator('[aria-labelledby="summary-backup"]');
  await page.goto('/admin');
  await expect(tile).toHaveAttribute('data-tone', 'ok');
  await expect(tile).toContainText('마지막 성공 ' + (await stamp(backup().lastSuccessAt)));
  await expect(tile).toContainText('백업 기준 시각 ' + (await stamp(full.snapshotAt)));
  await expect(tile).toContainText('마지막 복원 ' + (await stamp(full.finishedAt)));
  await expect(tile).not.toContainText(hash);
  await tile.getByRole('link', { name: '백업 열기' }).click();
  const box = page.getByRole('region', { name: '백업', exact: true });
  await expect(box).toContainText('결정 기록 파일 해시 일치');
  await expect(box).toContainText('복원 당시 프로젝트 3개 · 사진 15장 · 모델 1개 · 판정 21건');
  await expect(box).toContainText('백업 기준 시각 ' + (await stamp(full.snapshotAt)));
  await expect(box).toContainText('마지막 판정 시각 ' + (await stamp(full.latestDecisionAt)));
  await expect(box).toContainText('판정 번호별 첫 판정 기준');
  await expect(box).toContainText('비운영 검사 포함');
  await expect(box).toContainText('판정 수정 시각 제외');
  await expect(box).toContainText('백업 기준 시각부터 복원 완료까지');
  await expect(box).toContainText('출하를 보류');
  await expect(box).toContainText(
    '백업 시각 ' + (await stamp(full.access.backedUpAt)) + ' 뒤에 회수한 라인 키',
  );
  await box.getByText('회수하지 않은 라인 키 1개', { exact: true }).click();
  await expect(box.getByText('1호기', { exact: true })).toBeVisible();
  await box.getByText('계정과 역할 1개', { exact: true }).click();
  await expect(box.getByRole('listitem').filter({ hasText: 'member' })).toContainText(
    '사용 중 · 하우징 검사자',
  );
  await expect(box).toContainText('팀 전체에 열린 프로젝트 없음');
  const file = box.getByText(hash, { exact: true });
  await expect(file).toBeHidden();
  await box.getByText('복원에 사용한 파일의 SHA-256', { exact: true }).click();
  await expect(file).toBeVisible();
  await file.scrollIntoViewIfNeeded();
  await expect(file).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1366);
  await box.getByRole('link', { name: '프로젝트별 결정 기록 보기' }).click();
  await expect(page).toHaveURL(/\/admin\/decisions\?project=[^&#]+$/);
  await expect(page.getByRole('heading', { name: '결정 기록', level: 1 })).toBeVisible();

  for (const [change, notice] of [
    [{ undatedDecisions: 1, latestDecisionAt: null }, '판정 시각 미확인 1건'],
    [{ clockMismatch: true }, '시각의 순서가 맞지 않습니다.'],
    [{ archiveSha256: null }, '백업 파일 해시 미확인'],
    [
      {
        snapshotAt: null,
        latestDecisionAt: null,
        decisionFilesVerified: false,
        undatedDecisions: null,
      },
      '결정 기록 파일 해시 미확인',
    ],
  ] as const) {
    receipt = { ...full, ...change };
    await page.goto('/admin');
    await expect(tile).toHaveAttribute('data-tone', 'warn');
    await expect(tile).toContainText(notice);
    await tile.getByRole('link', { name: '백업 열기' }).click();
    await expect(box).toContainText(notice);
    const compare = box.getByRole('link', { name: '프로젝트별 결정 기록 보기' });
    expect(await compare.evaluate((link) => link.getClientRects().length)).toBe(1);
    if ('clockMismatch' in change || 'snapshotAt' in change) {
      await expect(box).not.toContainText('백업 기준 시각부터 복원 완료까지');
      await expect(box).toContainText('현장 기록 전체');
    }
    if ('clockMismatch' in change)
      await expect(box).toContainText('백업과 복원에 사용한 서버의 시계를 확인하십시오.');
    if ('latestDecisionAt' in change) {
      await expect(box).not.toContainText(await stamp(full.latestDecisionAt));
      await expect(box).not.toContainText('복원한 판정 없음');
    }
    if ('snapshotAt' in change) {
      await expect(box).not.toContainText('결정 기록 파일 해시 일치');
      await expect(box).toContainText('백업 기준 시각 확인 불가');
    }
    if ('archiveSha256' in change)
      await expect(box.getByText('복원에 사용한 파일의 SHA-256', { exact: true })).toHaveCount(0);
  }
  receipt = { ...full, decisions: 0, latestDecisionAt: null };
  await page.reload();
  await expect(box).toContainText('복원한 판정 없음');
  await expect(box).not.toContainText('판정 시각 미확인');
  await expect(box.getByRole('link', { name: '프로젝트별 결정 기록 보기' })).toHaveCount(0);
});

test('관리 요약은 복원한 사진의 대조 여부와 제외 항목을 각각 확인한다', async ({ page }) => {
  const time = '2026-05-01T01:00:46+00:00';
  const legacy = {
    finishedAt: time,
    verified: false,
    photos: 18,
    models: 1,
    modelFiles: null,
    projects: 3,
    decisions: 1,
    resetItems: [],
  };
  const checked = { ...legacy, verified: true, modelFiles: 14 };
  const timed = {
    ...checked,
    archiveSha256: 'c'.repeat(64),
    snapshotAt: '2026-05-01T01:00:00Z',
    latestDecisionAt: '2026-04-30T13:00:00Z',
    undatedDecisions: 0,
    decisionFilesVerified: true,
  };
  const full = { ...timed, photosVerified: true };
  type Receipt = Omit<typeof checked, 'modelFiles' | 'resetItems'> & {
    modelFiles: number | null;
    photosVerified?: boolean | null | undefined;
    latestDecisionAt?: string | null;
    resetItems?: string[] | null;
  };
  let receipt: Receipt | null = checked;
  await page.route(/\/server\/admin-summary(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    const state = await response.json();
    await route.fulfill({
      response,
      json: {
        ...state,
        backup: {
          teamInstall: true,
          schedule: 'active',
          lastSuccessAt: time,
          nextRunAt: '2026-05-02T01:00:00+00:00',
          lastRestore: receipt,
          restoreIncomplete: receipt === null,
        },
        alerts: { projectsChecked: 1, projectsWithIssues: 0, incomplete: false },
      },
    });
  });
  const backup = page.locator('[aria-labelledby="summary-backup"]');
  const alerts = page.locator('[aria-labelledby="summary-alerts"]');
  for (const photosVerified of [undefined, null, false]) {
    receipt = { ...timed, photosVerified };
    await page.goto('/admin');
    await expect(backup).toHaveAttribute('data-tone', 'warn');
    await expect(backup).toContainText('마지막 복원');
    await expect(backup).toContainText('모델 수량과 해시 일치');
    await expect(backup).toContainText('검사 전에 사진을 원본과 대조하십시오.');
    await expect(backup).not.toContainText(/사진 목록과 파일 해시 일치|복원 확인/);
    await expect(alerts).toHaveAttribute('data-tone', 'ok');
  }
  receipt = { ...checked, photosVerified: true };
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'warn');
  await expect(backup).toContainText('결정 기록 파일 해시 미확인');
  await expect(backup).toContainText('백업 기준 시각 확인 불가');
  await expect(backup).toContainText('사진 목록과 파일 해시 일치');
  receipt = full;
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'ok');
  await expect(backup).toContainText('모델 수량과 해시 일치');
  await expect(backup).toContainText('사진 목록과 파일 해시 일치');
  await expect(backup).not.toContainText('원본과 대조');
  await expect(backup).toContainText('결정 기록 파일 해시 일치');
  receipt = { ...timed, photos: 0 };
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'ok');
  await expect(backup).not.toContainText(/사진 목록과 파일 해시|원본과 대조/);
  const noPhotosOrModels = { photos: 0, models: 0, modelFiles: 0 };
  receipt = { ...checked, ...noPhotosOrModels };
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'warn');
  await expect(backup).toContainText('복원할 모델 파일 없음');
  await expect(backup).toContainText('결정 기록 파일 해시 미확인');
  await expect(backup).not.toContainText('해시 일치');
  receipt = { ...timed, ...noPhotosOrModels };
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'ok');
  await expect(backup).toContainText('복원할 모델 파일 없음');
  await expect(backup).toContainText('결정 기록 파일 해시 일치');
  await expect(backup).not.toContainText(/모델 수량과 해시 일치|사진 목록과 파일 해시 일치/);
  receipt = { ...timed, ...noPhotosOrModels, decisions: 0, latestDecisionAt: null };
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'ok');
  await expect(backup).toContainText('복원할 모델 파일 없음');
  await expect(backup).not.toContainText('해시 일치');
  receipt = legacy;
  await page.reload();
  await expect(backup).toHaveAttribute('data-tone', 'warn');
  await expect(backup).toContainText('이전 형식');
  await expect(backup).not.toContainText(/해시 일치|복원 확인/);
  for (const last of [{ ...full, resetItems: null }, null]) {
    receipt = last;
    await page.reload();
    await expect(backup).toHaveAttribute('data-tone', 'warn');
    await expect(backup).toContainText(
      last ? '제외 항목을 확인할 수 없습니다.' : '복원 결과를 읽지 못했습니다.',
    );
    await expect(alerts).toHaveAttribute('data-tone', 'info');
    await expect(alerts).toContainText('복원 후 웹훅 수신 확인');
    await expect(alerts).toContainText('웹훅 설정의 제외 여부를 확인할 수 없습니다.');
    await expect(alerts).not.toContainText('웹훅 설정이 제외되었습니다.');
    await expect(alerts).toContainText('시험 전송');
    await expect(alerts).toContainText('조치할 알림이 없습니다.');
  }
});

test('백업에 실패한 프로젝트의 원본만 열고 오류 문장만으로 대상을 고르지 않는다', async ({
  page,
}) => {
  const project = await api<{ id: string }>('/projects', {
    name: '백업 확인 대상',
    task: 'classification',
  });
  const other = await api<{ id: string }>('/projects', {
    name: '다른 대상',
    task: 'classification',
  });
  const error = '재확인 필요 · 프로젝트 ' + project.id + ' · 사진 누락';
  await page.route('**/server/backups', (route) =>
    route.fulfill({
      json: {
        teamInstall: true,
        schedule: 'inactive',
        history: [
          {
            result: 'failed',
            kind: 'manual',
            finishedAt: '2026-05-03T01:00:00+00:00',
            error,
            photoProjectId: project.id,
          },
          { result: 'failed', kind: 'manual', finishedAt: '2026-05-02T01:00:00+00:00', error },
          {
            result: 'failed',
            kind: 'manual',
            finishedAt: '2026-05-01T01:00:00+00:00',
            error: '사진 누락',
            photoProjectId: 'gone',
          },
        ],
      },
    }),
  );
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/storage?project=' + other.id + '#backup-title');
  const rows = page.locator('.backup-history tbody tr');
  const region = page.locator('[aria-labelledby="originals-title"]');
  const selected = page.locator('[aria-labelledby="disk-project"]').getByRole('combobox');
  const heading = page.getByRole('heading', { name: '사진 원본', exact: true });
  await expect(rows.nth(1)).toContainText(error);
  await expect(rows.nth(1).getByRole('link')).toHaveCount(0);
  await rows.first().getByRole('link', { name: '사진 원본 확인' }).click();
  await expect(page).toHaveURL('/admin/storage?project=' + project.id + '#originals-title');
  await expect(selected).toHaveValue(project.id);
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport();
  expect(await heading.evaluate((n) => n.getBoundingClientRect().top)).toBeGreaterThanOrEqual(65);
  await expect(region).toContainText('백업 확인 대상');
  await expect(region).toContainText(project.id);
  await expect(region).not.toContainText(other.id);
  await region.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(region).toContainText('색인과 같습니다');
  // 원본은 `용량과 보관`에 있다. 백업 기록으로 돌아가 다음 기록을 연다
  await page
    .getByRole('navigation', { name: '저장 공간의 구분' })
    .getByRole('link', { name: '백업', exact: true })
    .click();
  await rows.last().getByRole('link', { name: '사진 원본 확인' }).click();
  await expect(selected).toHaveValue('');
  const missing = page.getByRole('alert').filter({ hasText: '프로젝트를 찾을 수 없습니다' });
  await expect(missing).toBeInViewport();
  await expect(region).toHaveCount(0);
  await expect(page.getByRole('button', { name: '재색인', exact: true })).toHaveCount(0);
});

test('복원한 수량과 별도로 연결 정보를 다시 설정할 항목을 구별한다', async ({ page }) => {
  let resetItems: string[] | null = ['webhook', 'assistant', 'service', 'tls'];
  let models = 1;
  await page.route('**/server/backups', (route) =>
    route.fulfill({
      json: {
        teamInstall: true,
        schedule: 'active',
        history: [],
        lastRestore: {
          finishedAt: '2026-05-01T01:00:46+00:00',
          verified: true,
          modelFiles: models ? 2 : 0,
          projects: 3,
          photos: 18,
          models,
          decisions: 1,
          resetItems,
        },
      },
    }),
  );
  await page.goto('/admin/storage#backup-title');
  const receipt = page.getByRole('region', { name: '백업' });
  await expect(receipt).toContainText('수량과 해시 일치');
  const missing = receipt.getByRole('status').filter({ hasText: '복원 당시 제외된 항목' });
  for (const text of [
    '도우미 키',
    '새 서명 암호',
    'TLS 개인 키',
    '서비스',
    '시험 통보',
    '시험 전송',
  ])
    await expect(missing).toContainText(text);
  await expect(missing).not.toContainText(/아직 설정되지|설정하지 않았습니다/);
  resetItems = ['assistant'];
  await page.reload();
  await expect(missing).toContainText('도우미 키');
  await expect(missing).not.toContainText(/서명 키|서명 암호|시험 통보|시험 전송|TLS 개인 키/);
  resetItems = null;
  await page.reload();
  await expect(receipt).toContainText('제외 항목을 확인할 수 없습니다');
  resetItems = [];
  await page.reload();
  await expect(receipt).toContainText('수량과 해시 일치');
  await expect(receipt).not.toContainText(/복원 당시 제외된 항목|제외 항목을 확인할 수 없습니다/);
  models = 0;
  await page.reload();
  await expect(receipt).toContainText('복원할 모델 파일 없음');
  await expect(receipt).not.toContainText('모델 수량과 해시 일치');
  await expect(receipt).toContainText('검사 전에 사진을 원본과 대조하십시오.');
});

test('관리 요약에서 200개 이후의 알림 조회를 다시 시도하고 조회하지 못한 프로젝트도 찾는다', async ({
  page,
}) => {
  const first = await api<{ id: string }>('/projects', { name: '첫 알림', task: 'classification' });
  const last = await api<{ id: string }>('/projects', {
    name: '다음 알림',
    task: 'classification',
  });
  const unknown = await api<{ id: string }>('/projects', {
    name: '상태 미확인',
    task: 'classification',
  });
  const offsets: number[] = [];
  let failed = false;
  await page.route(/\/server\/admin-summary(?:\?.*)?$/, async (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get('alertOffset') ?? 0);
    offsets.push(offset);
    if (offset === 200 && !failed) {
      failed = true;
      return route.abort('connectionreset');
    }
    const response = await route.fetch();
    const data = await response.json();
    const alerts =
      offset === 0
        ? {
            projectsChecked: 200,
            projectsWithIssues: 1,
            incomplete: true,
            failedAlerts: 2,
            retryingAlerts: 3,
            heldAlerts: 5,
            suspendedRejectProjects: 1,
            blockedMailProjects: 1,
            nextOffset: 200,
            nextDigest: 'a'.repeat(64),
            affectedProjects: [{ id: first.id, name: '첫 알림' }],
          }
        : {
            projectsChecked: 1,
            projectsWithIssues: 1,
            incomplete: true,
            failedAlerts: 1,
            retryingAlerts: 1,
            heldAlerts: 2,
            suspendedRejectProjects: 1,
            blockedMailProjects: 1,
            nextOffset: null,
            beforeDigest: 'a'.repeat(64),
            affectedProjects: [{ id: last.id, name: '다음 알림' }],
            unavailableProjects: [{ id: unknown.id, name: '상태 미확인' }],
          };
    await route.fulfill({ response, json: { ...data, alerts } });
  });
  await page.goto('/admin');
  const tile = page.locator('[aria-labelledby="summary-alerts"]');
  await expect(tile).toContainText('전송하지 못한 운영 알림 2건');
  const next = tile.getByRole('button', { name: '다음 프로젝트 확인' });
  await expect(next).toBeVisible();
  await next.click();
  await expect(tile.getByRole('alert')).toContainText('다음 프로젝트의 알림을 읽지 못했습니다');
  await expect(tile).toContainText('전송하지 못한 운영 알림 2건');
  await tile.getByRole('button', { name: '다시 시도' }).click();
  await expect(tile).toContainText('전송하지 못한 운영 알림 3건');
  await expect(tile).toContainText('재전송 대기 중인 운영 알림 4건');
  await expect(tile).toContainText('웹훅 전송을 보류한 운영 알림 7건');
  await expect(tile.locator('.summary-value')).toContainText(
    '운영 모델의 자동 불합격이 중지된 프로젝트 2개',
  );
  await expect(tile).toContainText('메일 중계 서버 설정 확인이 필요한 프로젝트 2개');
  await expect(tile).toContainText('확인한 프로젝트 201개');
  await expect(tile.getByRole('heading', { name: '알림', exact: true })).toBeFocused();
  await expect(tile.locator('.summary-value')).toBeInViewport();
  await expect(tile).toContainText('조회하지 못한 프로젝트 1개');
  await expect(tile).not.toContainText('정상');
  await expect(next).toHaveCount(0);
  const settings = tile.getByRole('link', { name: '통보 설정 열기', exact: true });
  await expect(settings).toHaveText('통보 설정 열기');
  await expect(settings).toHaveAttribute('href', '/admin/line-keys');
  await expect(tile.getByRole('link', { name: '상태 미확인 운영 현황' })).toBeVisible();
  const group = tile.locator('details').filter({ hasText: '첫 알림' });
  if (!(await group.evaluate((n) => (n as HTMLDetailsElement).open)))
    await group.locator('summary').click();
  await expect(group.getByRole('link', { name: '첫 알림 운영 현황' })).toBeVisible();
  await group.getByRole('link', { name: '다음 알림 운영 현황' }).click();
  await expect(page).toHaveURL('/p/' + last.id + '/operate');
  expect(offsets).toEqual([0, 200, 200]);
});

test('관리 요약은 프로젝트 목록이 달라지면 합계를 보류하고 첫 쪽부터 다시 확인한다', async ({
  page,
}) => {
  const offsets: number[] = [];
  await page.route(/\/server\/admin-summary(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    const summary = await response.json();
    const offset = Number(new URL(route.request().url()).searchParams.get('alertOffset') ?? 0);
    offsets.push(offset);
    const alerts = offset
      ? { projectsChecked: 1, beforeDigest: 'b'.repeat(64), failedAlerts: 1 }
      : offsets.length === 1
        ? { projectsChecked: 200, nextDigest: 'a'.repeat(64), nextOffset: 200, incomplete: true }
        : { projectsChecked: 200, unreadableFolders: 1, incomplete: true, failedAlerts: 2 };
    await route.fulfill({ response, json: { ...summary, alerts } });
  });
  await page.goto('/admin');
  const tile = page.locator('[aria-labelledby="summary-alerts"]');
  await tile.getByRole('button', { name: '다음 프로젝트 확인' }).click();
  await expect(tile).toContainText('프로젝트 목록이 바뀌었습니다.');
  await expect(tile).toHaveAttribute('data-tone', 'warn');
  await expect(tile.getByRole('alert')).toContainText('합계를 표시하지 않습니다.');
  await expect(tile).not.toContainText(/201개|알림 1건|조치할 알림이 없습니다/);
  await tile.getByRole('button', { name: '처음부터 다시 확인' }).click();
  await expect(tile).toContainText('프로젝트 폴더 1개의 정보를 읽지 못했습니다.');
  await expect(tile).toContainText('전송하지 못한 운영 알림 2건');
  await expect(tile).toHaveAttribute('data-tone', 'warn');
  await expect(tile.getByRole('heading', { name: '알림', exact: true })).toBeFocused();
  expect(offsets).toEqual([0, 200, 0]);
});

test('관리 요약은 조치할 알림 수와 복원 뒤 웹훅 수신 확인을 구별한다', async ({ page }) => {
  let resetItems = ['webhook'];
  await page.route(/\/server\/admin-summary(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    const summary = await response.json();
    await route.fulfill({
      response,
      json: {
        ...summary,
        alerts: { projectsChecked: 1, projectsWithIssues: 0, incomplete: false },
        backup: {
          ...summary.backup,
          teamInstall: true,
          lastRestore: {
            finishedAt: '2026-05-01T01:00:46+00:00',
            verified: true,
            projects: 1,
            photos: 0,
            decisions: 0,
            models: 0,
            modelFiles: 0,
            resetItems,
          },
        },
      },
    });
  });
  await page.goto('/admin');
  const alerts = page.locator('[aria-labelledby="summary-alerts"]');
  await expect(alerts).toContainText('조치할 알림이 없습니다.');
  await expect(alerts.locator('.summary-value')).toHaveText('복원 후 웹훅 수신 확인');
  await expect(alerts).toContainText('복원 당시 웹훅 설정이 제외되었습니다.');
  await expect(alerts).toContainText('시험 전송');
  await expect(alerts).not.toContainText('정상');
  await expect(alerts.getByRole('link')).toHaveAttribute('href', '/admin/line-keys#webhook-title');
  await expect(alerts.getByRole('link')).toHaveText('통보 설정 열기');
  await expect(alerts.getByRole('link')).toHaveAccessibleName('통보 설정 열기');
  resetItems = ['assistant'];
  await page.reload();
  await expect(alerts).toContainText('조치할 알림이 없습니다.');
  await expect(alerts).not.toContainText('웹훅');
});
