import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { join } from 'node:path';
import { startJoin } from '../src/messages.sfStart';

// 보이는 프로젝트가 없는 팀원의 오늘 화면: 새 프로젝트를 만들 수 있지만, 이미 있는 프로젝트에서 일할 사람은
// 누구에게 역할을 요청할지 처음 안내를 닫은 뒤에도 읽을 수 있다.
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

test('프로젝트가 없는 팀원에게는 역할을 요청할 사람을 알리고, 관리자에게는 알리지 않는다', async ({
  page,
  browser,
}) => {
  const username = 'join-' + randomBytes(3).toString('hex');
  const temporary = 'harbour ' + randomBytes(6).toString('hex');
  const own = 'lantern ' + randomBytes(6).toString('hex');
  // 같은 서버의 다른 시험이 모두에게 열린 프로젝트를 만들어 두었을 수 있어 목록만 비워 답한다.
  const none = (p: Page) =>
    p.route(
      (url) => url.pathname === '/api/v2/projects',
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback();
        const response = await route.fetch();
        const body = (await response.json()) as object;
        await route.fulfill({ response, json: { ...body, items: [] } });
      },
    );
  await none(page);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  const cards = (p: Page) => p.locator('fieldset.taskcards').first();
  await expect(cards(page)).toBeVisible();
  await expect(page.getByText(startJoin)).toHaveCount(0);

  const made = await page.evaluate(
    async (body) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch('/api/session/users', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: JSON.stringify(body),
      });
      return response.status;
    },
    { username, password: temporary },
  );
  expect(made).toBeLessThan(300);

  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 768 },
  });
  try {
    const person = await context.newPage();
    await none(person);
    await login(person, username, temporary);
    await person.getByLabel('새 비밀번호', { exact: true }).fill(own);
    await person.getByLabel('새 비밀번호 확인').fill(own);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    const guide = person.getByRole('region', { name: /^처음 오셨습니다/ });
    await guide.getByRole('button', { name: '확인했습니다' }).click();
    await expect(guide).toHaveCount(0);
    await expect(person.getByText(startJoin)).toBeInViewport({ ratio: 1 });
    // 새 프로젝트를 만드는 길은 그대로다
    await expect(cards(person)).toBeVisible();
    const dir = process.env.MV_CAPTURE_DIR;
    if (dir)
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await person.setViewportSize({ width, height });
        await person.screenshot({ path: join(dir, `start-join-${width}.png`) });
      }
  } finally {
    // 화면은 목록을 다시 읽는다. 시험이 끝날 때 가던 요청은 이 시험의 실패가 아니다.
    for (const open of [page, ...context.pages()])
      await open.unrouteAll({ behavior: 'ignoreErrors' });
    await context.close();
  }
});
