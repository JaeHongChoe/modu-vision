import { expect, test, type Browser, type Page } from '@playwright/test';

// 독립 검토: 전달되지 않는 정정의 안내가 삭제 결과에 남는가. 서버의 수는 0이므로 답에 2건을 넣어 화면만 본다.

const PASSWORD = 'fixture-password-123';
const URL_ = () => process.env.MV_E2E_ASSISTANT_URL!;
const MESSAGE =
  '수신처에 전달되지 않는 판정 정정 통보가 2건 있습니다. 판정 번호 inspection-1, inspection-2. 변경된 판정을 수신처에 직접 알려 주십시오.';
const LOST = {
  undeliveredCorrections: 2,
  correctionIds: ['inspection-1', 'inspection-2'],
  correctionMessage: MESSAGE,
};

async function enter(browser: Browser, user: string, width: number, height: number) {
  const ctx = await browser.newContext({
    baseURL: URL_(),
    ignoreHTTPSErrors: true,
    viewport: { width, height },
  });
  await ctx.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
  const page = await ctx.newPage();
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(user);
  await page.getByLabel('비밀번호').fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByLabel(`계정 메뉴 (${user})`, { exact: true })).toBeVisible();
  const token = (await ctx.cookies()).find((c) => c.name === '__Host-mv-csrf')!.value;
  return { ctx, page, headers: { 'X-CSRF-Token': token, Origin: new URL(page.url()).origin } };
}

/** 관리 화면에서 모의 공급자의 키를 한 번 저장한다 */
async function connect(page: Page) {
  await page.getByLabel('계정 메뉴 (admin)', { exact: true }).click();
  await page.locator('.account-options').getByRole('link', { name: '관리', exact: true }).click();
  await page
    .getByRole('navigation', { name: '관리 구역' })
    .getByRole('link', { name: '도우미 설정' })
    .click();
  await expect(page.getByLabel('새 API 키')).toBeVisible();
  if (await page.getByText('키가 설정되어 있지 않습니다.').isVisible()) {
    await page.getByLabel('새 API 키').fill('sk-' + crypto.randomUUID());
    await page.getByRole('button', { name: '설정 저장' }).click();
    await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
  }
}

type Event = { type: string; target?: { removal?: object }; result?: { deleted?: string } };

async function twoLost(page: Page) {
  await page.route('**/assistant/runs/*/events**', async (route) => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    const body = (await response.json()) as { events: Event[] };
    for (const event of body.events) {
      if (event.target?.removal) Object.assign(event.target.removal, LOST);
      if (event.result?.deleted) Object.assign(event.result, LOST);
    }
    return route.fulfill({ response, json: body });
  });
}

for (const user of ['admin', 'member'] as const)
  for (const answer of ['arrives', 'lost'] as const)
    for (const [width, height] of [
      [1366, 768],
      [390, 700],
    ] as const)
      test(`${user} ${answer} ${width}`, async ({ browser }) => {
        // W21: 답을 잃은 담당자는 지난 기록도 읽을 수 없고, 카드에 있던 안내까지 사라진다
        test.fail(user === 'member' && answer === 'lost');
        const admin = await enter(browser, 'admin', 1366, 900);
        const seat = user === 'admin' ? undefined : await enter(browser, user, 1366, 900);
        try {
          await connect(admin.page);
          const made = await admin.page.request.post('/api/v2/projects', {
            headers: admin.headers,
            data: { name: '정정 안내 확인', task: 'classification' },
          });
          expect(made.status()).toBe(201);
          const id = ((await made.json()) as { id: string }).id;
          if (seat) {
            const me = await seat.page.request.get('/api/session/me');
            const given = await admin.page.request.put(`/api/v2/projects/${id}/access/assignment`, {
              headers: admin.headers,
              data: { userId: ((await me.json()) as { id: string }).id, role: 'manager' },
            });
            expect(given.status()).toBe(200);
          }
          const page = (seat ?? admin).page;
          await twoLost(page);
          await page.goto('/p/' + id + '/operate');
          await page.setViewportSize({ width, height });
          const panel = page.locator('[data-assistant-panel]');
          if (!(await panel.isVisible())) await page.locator('.assistant-toggle').click();
          await panel
            .getByLabel('도우미에게 요청')
            .fill('[프로젝트 삭제] 이 프로젝트를 삭제하십시오.');
          await panel.getByRole('button', { name: '보내기', exact: true }).click();
          const card = panel.locator('.tl-card.approval');
          await expect(card).toContainText(MESSAGE);
          await page.route('**/assistant/runs/*/approval', async (route) => {
            const response = await route.fetch();
            if (answer === 'lost') return route.abort('connectionreset');
            const body = (await response.json()) as { removal: object };
            Object.assign(body.removal, LOST);
            return route.fulfill({ response, json: body });
          });
          const yes = card.getByRole('button', { name: '승인하고 실행' });
          await card.evaluate((el) => el.scrollIntoView({ block: 'end' }));
          await yes.scrollIntoViewIfNeeded();
          await yes.click();
          await expect(page).toHaveURL(URL_() + '/');
          await page.waitForTimeout(12_000);
          await expect(panel.getByRole('alert').filter({ hasText: MESSAGE })).toBeInViewport({
            ratio: 1,
          });
        } finally {
          await admin.ctx.close();
          await seat?.ctx.close();
        }
      });

for (const answer of ['arrives', 'lost'] as const)
  test(`오늘 화면 ${answer}`, async ({ browser }) => {
    // W21: 화면은 연결 실패만 알리고, 삭제된 프로젝트의 안내는 남지 않는다
    test.fail(answer === 'lost');
    const { ctx, page, headers } = await enter(browser, 'admin', 1366, 768);
    try {
      const name = '화면 삭제 ' + answer;
      const made = await page.request.post('/api/v2/projects', {
        headers,
        data: { name, task: 'classification' },
      });
      expect(made.status()).toBe(201);
      const id = ((await made.json()) as { id: string }).id;
      await page.route(`**/projects/${id}/removal-holds**`, async (route) => {
        const response = await route.fetch();
        return route.fulfill({ response, json: { ...(await response.json()), ...LOST } });
      });
      await page.route(new RegExp(`/projects/${id}\\?expected`), async (route) => {
        const url = new URL(route.request().url());
        url.searchParams.set('expectedUndeliveredCorrections', '0');
        url.searchParams.set('expectedCorrectionIds', '[]');
        const response = await route.fetch({ url: url.href });
        expect(response.status()).toBe(200);
        if (answer === 'lost') return route.abort('connectionreset');
        const body = (await response.json()) as { removed: object };
        Object.assign(body.removed, LOST);
        return route.fulfill({ response, json: body });
      });
      await page.goto('/');
      await page.getByRole('button', { name: `'${name}' 더보기` }).click();
      await page.getByRole('menuitem', { name: '삭제' }).click();
      const ask = page.getByRole('alertdialog');
      await expect(ask).toContainText(MESSAGE);
      await ask.getByRole('button', { name: '영구 삭제' }).click();
      await expect
        .poll(async () => (await page.request.get('/api/v2/projects/' + id)).status())
        .toBe(404);
      await page.waitForTimeout(10_000);
      await expect(page.getByRole('alert').filter({ hasText: MESSAGE })).toBeInViewport();
    } finally {
      await ctx.close();
    }
  });
