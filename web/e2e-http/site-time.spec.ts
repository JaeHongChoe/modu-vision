import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import { chooseTask } from '../e2e/home';
import { SiteServer, type Seeded } from './site-time-server';

/**
 * 시계 셋을 서로 다르게 둔다: 서버 컴퓨터는 UTC, 현장(MV_TIMEZONE)은 서울, 브라우저는 뉴욕.
 * 모든 기록의 시각은 2026-12-23T21:08:00Z 하나이므로 현장에서는 24일 06:08, 서버에서는 23일 21:08,
 * 브라우저에서는 23일 16:08이다. 날짜까지 다르므로 잘못된 시계가 우연히 맞아 보일 수 없다.
 * 서버만 보는 빠른 시험은 backend/tests/test_site_time_2026_12_24.py에 있다.
 */
const AT = '2026-12-23T21:08:00+00:00';
const SITE = '2026-12-24 06:08';
const OTHER = /21:08|16:08|2026-12-23/;
const MISSING =
  '현장 시간대가 정해지지 않아 서버 시계의 시간대(UTC)로 표시하고 있습니다. 서비스 환경 파일에 MV_TIMEZONE을 적고 서비스를 다시 시작하십시오.';

test.use({ timezoneId: 'America/New_York' });

/** 화면에 나온 글과, 마우스를 올리거나 읽어 주는 프로그램만 듣는 글까지 */
const words = (page: Page) =>
  page.evaluate(() =>
    [
      document.body.innerText,
      ...[...document.querySelectorAll('[title],[aria-label]')].flatMap((e) => [
        e.getAttribute('title') ?? '',
        e.getAttribute('aria-label') ?? '',
      ]),
    ].join('\n'),
  );

async function onlySiteClock(page: Page, where: string) {
  const text = await words(page);
  expect(text, where).toContain(SITE);
  expect(text.match(new RegExp(`.*(?:${OTHER.source}).*`, 'g')) ?? [], where).toEqual([]);
}

/** 눈으로 볼 캡처. 폴더를 준 때에만 저장하며 저장소에는 넣지 않는다. */
async function capture(page: Page, name: string) {
  const folder = process.env.MV_SITE_TIME_SHOTS;
  if (!folder) return;
  const before = page.viewportSize()!;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: join(folder, `${name}-${width}.png`) });
  }
  await page.setViewportSize(before);
}

/** 팀 설치에만 있는 백업의 기록. 요약과 백업 화면의 나머지는 서버의 응답 그대로다. */
async function withBackup(page: Page) {
  const backup = {
    teamInstall: true,
    schedule: 'active',
    lastSuccessAt: AT,
    nextRunAt: AT,
    history: [
      {
        kind: 'manual',
        result: 'succeeded',
        finishedAt: AT,
        archive: 'week.tar.gz',
        photos: 18,
        projects: 3,
        models: 1,
        decisions: 1,
        sizeBytes: 7123,
        durationSeconds: 0.1,
      },
    ],
    lastRestore: {
      finishedAt: AT,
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
  await page.route('**/server/backups', (route) => route.fulfill({ json: backup }));
}

/** 시작 화면에서 시각을 적는 줄은 현장 알림이다. 자동 합격이 닫힌 알림 하나를 서버의 요약에 더한다. */
async function withNotice(page: Page) {
  await page.route(/\/api\/v2\/home(\?|$)/, async (route) => {
    const response = await route.fetch();
    const home = (await response.json()) as { items: object[] };
    const latestFieldNotice = { type: 'field_gate_closed', time: AT };
    await route.fulfill({
      response,
      json: { ...home, items: home.items.map((item) => ({ ...item, latestFieldNotice })) },
    });
  });
}

/** 확인을 기다리는 표본의 기한. 대기 표본이 있을 때만 나오므로 서버의 프로젝트 응답에 더한다. */
async function withDeadline(page: Page, project: string) {
  await page.route(`**/api/v2/projects/${project}`, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as { validationPolicy?: Record<string, unknown> | null };
    const field = { caught: 0, missed: 0, auditPending: 2, pendingDeadline: Date.parse(AT) / 1000 };
    const validationPolicy = {
      missRateUpper95: null,
      ...body.validationPolicy,
      fieldEvidence: field,
    };
    await route.fulfill({ response, json: { ...body, validationPolicy } });
  });
}

test.describe('서버 시계 UTC, 현장 서울, 브라우저 뉴욕', () => {
  let site: SiteServer;
  let seeded: Seeded;
  test.beforeAll(async () => {
    test.setTimeout(300_000);
    site = SiteServer.create('UTC', 'Asia/Seoul');
    seeded = await site.seed();
    await site.start();
  });
  test.afterEach(async ({ page }) => {
    // 검사 화면의 마지막 프로젝트 조회가 다음 시험에서 끝나지 않도록 응답까지 기다린다.
    await page.unrouteAll({ behavior: 'wait' });
  });
  test.afterAll(() => site?.stop());

  test('시작 화면, 검사, 운영 현황의 모든 시각이 현장의 시각이다', async ({ page }) => {
    await withNotice(page);
    await page.goto(site.url + '/');
    await expect(page.locator('.field-notice')).toContainText(SITE);
    await onlySiteClock(page, '시작 화면');
    // 설정이 옳으면 시간대 안내는 없다
    await expect(page.locator('.session-bar')).toHaveCount(0);

    const operate = `${site.url}/p/${seeded.project}/operate`;
    await withDeadline(page, seeded.project);
    await page.goto(operate);
    const state = page.locator('[aria-labelledby="op-status"]');
    // 모델의 이름에 든 시각과 지정한 시각이 같은 줄에서 같은 시계를 따른다
    await expect
      .poll(async () => (await state.innerText()).split(SITE).length - 1)
      .toBeGreaterThanOrEqual(2);
    // 기한도 현장의 시각이며, 한 곳만 다른 시계의 이름을 대지 않는다
    const todo = page.getByRole('region', { name: '지금 할 일' });
    await expect(todo).toContainText(
      `표본 확인 대기 부품 2개 · 가장 이른 기한 ${SITE}부품 하나에 여러 사진이`,
    );
    await expect(todo).not.toContainText('이 컴퓨터');
    await onlySiteClock(page, '운영 현황');
    await capture(page, 'operation');

    await page.goto(operate + '/inspect');
    await expect(page.locator('.inspector-runs tbody tr').first()).toContainText(SITE);
    await onlySiteClock(page, '검사 목록');

    await page.goto(`${operate}/inspect/${seeded.run}`);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect.poll(() => words(page)).toContain(SITE);
    await onlySiteClock(page, '검사');
    await capture(page, 'inspection');
  });

  test('관리 화면의 시각이 현장의 시각이고 시간대의 이름을 한 번 밝힌다', async ({ page }) => {
    await withBackup(page);
    await page.goto(site.url + '/admin');
    const tile = page.locator('[aria-labelledby="summary-backup"]');
    await expect(tile).toContainText('마지막 성공 ' + SITE);
    await expect(tile).toContainText('현장 시간대 · Asia/Seoul');
    await onlySiteClock(page, '관리 요약');
    await tile.getByRole('link', { name: '백업 열기' }).click();
    const card = page.getByRole('region', { name: '백업', exact: true });
    await expect(card).toContainText(SITE);
    await expect(card).toContainText('표시 시각은 현장 시간대(Asia/Seoul)를 따릅니다.');
    await expect(page.locator('body')).not.toContainText('America/New_York');
    await onlySiteClock(page, '백업');
    await capture(page, 'admin-backup');
  });

  test('화면을 연 뒤에 현장 시간대가 바뀌면 한 문장으로 새로 고침을 요청한다', async ({ page }) => {
    let zone = 'Asia/Seoul';
    await page.route('**/api/v2/server/clock', (route) =>
      route.fulfill({ json: { timeZone: zone, now: AT, problem: null } }),
    );
    await withNotice(page);
    await page.clock.install();
    await page.goto(site.url + '/');
    await expect(page.locator('.field-notice')).toContainText(SITE);
    zone = 'Europe/Berlin';
    await page.clock.runFor(6 * 60_000);
    const told = page.getByRole('alert').filter({ hasText: '현장 시간대가' });
    await expect(told).toContainText(
      '현장 시간대가 Asia/Seoul에서 Europe/Berlin(으)로 변경되었으므로 진행 중인 작업을 저장한 뒤 화면을 새로 고치십시오.',
    );
    // 새로 고치기 전에는 한 화면에 두 시계가 섞이지 않는다
    await onlySiteClock(page, '바뀐 뒤의 시작 화면');
    await told.getByRole('button', { name: '새로 고침' }).click();
    await expect(page.locator('.field-notice')).toContainText('2026-12-23 22:08');
    await expect(told).toHaveCount(0);
  });

  test('뒤 묶음의 자리는 아직 다른 시계를 쓴다', async ({ page }) => {
    // 고치는 묶음에서 이 줄이 실패하면 현장의 날짜(24일)로 바꾼다.
    await page.clock.setFixedTime(new Date(AT));
    await page.goto(site.url + '/');
    // 묶음 2: 시작 화면의 만든 날은 브라우저의 날짜다 (web/src/api/http/mapping.ts monthDay)
    await expect(page.locator('main')).toContainText(' · 12월 23일 생성');
    // 묶음 2: 새 프로젝트의 기본 이름에 든 날도 브라우저의 날짜다 (web/src/domain/tasks.ts defaultProjectName)
    await chooseTask(page, '불량 위치 검출');
    await expect(page.getByText("비워 두면 '불량 위치 검출 12월 23일'")).toBeVisible();
  });
});

for (const [name, zone, sentence] of [
  ['비어 있으면', null, MISSING],
  [
    '알 수 없는 이름이면',
    'Mars/Olympus',
    '현장 시간대 설정(Mars/Olympus)을 읽을 수 없어 서버 시계의 시간대(UTC)로 표시하고 있습니다. 서비스 환경 파일의 MV_TIMEZONE을 고친 뒤 서비스를 다시 시작하십시오.',
  ],
] as const)
  test(`설정이 ${name} 서버는 시작하고 관리자에게 알린다`, async ({ page }) => {
    const site = SiteServer.create('UTC', zone);
    try {
      await site.start();
      await withBackup(page);
      await page.goto(site.url + '/admin');
      await expect(page.locator('.session-bar')).toHaveText(sentence);
      // 서버 시계의 시각이라도 브라우저의 시각은 아니며, 그 이름을 밝힌다
      const tile = page.locator('[aria-labelledby="summary-backup"]');
      await expect(tile).toContainText('마지막 성공 2026-12-23 21:08');
      await expect(tile).toContainText('현장 시간대 · UTC');
      expect(await words(page)).not.toContain('16:08');
      expect(site.log.includes('names no time zone')).toBe(zone !== null);
      // 관리자가 접속하지 않는 현장에서도 서버의 기록이 빈 설정을 한 번 알린다
      expect(site.log.split('MV_TIMEZONE is not set').length - 1).toBe(zone === null ? 1 : 0);
      await capture(page, zone ? 'notice-unknown' : 'notice-unset');
    } finally {
      await site.stop();
    }
  });
