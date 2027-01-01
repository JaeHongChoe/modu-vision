import { expect, test, type Page } from '@playwright/test';
import { fixture } from './site-helpers';

/** 재검 두 장이 남은 프로젝트의 운영 현황. 목록과 두 번째 확인의 답을 시험이 붙잡는다. */
async function open(page: Page, size: readonly [number, number]) {
  const { project } = JSON.parse(await fixture('review_walk_fixture')) as { project: string };
  await page.setViewportSize({ width: size[0], height: size[1] });
  const list = new RegExp(`/projects/${project}/inspections\\?archive=available`);
  const sections = page.getByRole('navigation', { name: '운영 묶음' });
  const todo = page.getByRole('region', { name: '지금 할 일' });
  return { project, list, sections, todo };
}

/** 브라우저만 연결이 끊겼다고 알린다. 서버는 그대로 답한다. */
const flag = (page: Page, online: boolean) =>
  page.evaluate((on) => {
    Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => on });
    window.dispatchEvent(new Event(on ? 'online' : 'offline'));
  }, online);

const NONE = '검사 목록에 확인할 사진이 없습니다.';
const READING = '운영 현황을 불러오는 중…';

for (const size of [
  [1366, 768],
  [1920, 1080],
] as const) {
  for (const before of ['빈 목록', '두 장이 남은 목록'] as const) {
    test(`운영 현황에 돌아오면 앞서 받은 ${before}으로 할 일을 말하지 않는다 (${size[0]})`, async ({
      page,
    }) => {
      const { project, list, sections, todo } = await open(page, size);
      const count = todo.getByRole('button', { name: '재검 2장 확인 시작' });
      if (before === '빈 목록')
        await page.route(list, (route) => route.fulfill({ json: { items: [], unreadable: [] } }));
      await page.goto(`/p/${project}/operate`);
      if (before === '빈 목록') await expect(todo).toContainText(NONE);
      else await expect(count).toBeVisible();
      // 검사 화면도 같은 목록을 읽는다. 그 답까지 받은 뒤에 돌아온다.
      const read = page.waitForResponse(list);
      await sections.getByRole('link', { name: '검사', exact: true }).click();
      await (await read).finished();
      await expect(page.getByText('불러오는 중…')).toHaveCount(0);
      await expect(todo).toHaveCount(0);

      await page.unroute(list);
      let release!: () => void;
      const held = new Promise<void>((resolve) => (release = resolve));
      await page.route(list, async (route) => {
        await held;
        await route.continue().catch(() => undefined);
      });
      const second = page.waitForResponse(/\/review\?/);
      await sections.getByRole('link', { name: '현황', exact: true }).click();
      await second;
      await expect(todo).toContainText(READING);
      await expect(todo).not.toContainText(NONE);
      await expect(todo.getByRole('button', { name: '폴더 검사 시작' })).toHaveCount(0);
      await expect(todo).not.toContainText('재검 2장');
      release();
      await expect(count).toBeVisible();
      await expect(todo).not.toContainText(READING);
    });
  }

  test(`브라우저가 오프라인이라고 해도 서버가 답하면 읽고 저장한다 (${size[0]})`, async ({
    page,
    context,
  }) => {
    const { project, list, sections, todo } = await open(page, size);
    await page.route(list, (route) => route.fulfill({ json: { items: [], unreadable: [] } }));
    await page.goto(`/p/${project}/operate`);
    await expect(todo).toContainText(NONE);
    await sections.getByRole('link', { name: '검사', exact: true }).click();
    await page.unroute(list);
    await flag(page, false);
    await sections.getByRole('link', { name: '현황', exact: true }).click();
    await todo.getByRole('button', { name: '재검 2장 확인 시작' }).click();
    // 판정도 받는다
    await page.locator('.review[data-confirm-photo]').waitFor();
    await expect(page.getByText('서버에 연결하지 못했습니다.')).toHaveCount(0);
    const saved = page.waitForResponse(
      (response) => /\/decision$/.test(response.url()) && response.request().method() === 'POST',
    );
    await page.keyboard.press('f');
    expect((await saved).status()).toBe(200);
    await page.goto(`/p/${project}/operate`);
    await expect(todo.getByRole('button', { name: '재검 1장 확인 시작' })).toBeVisible();

    // 서버에 정말 닿지 않으면 옛 장수를 남기지 않고 실패를 말한다
    await sections.getByRole('link', { name: '검사', exact: true }).click();
    const main = page.locator('#main');
    await context.setOffline(true);
    try {
      await sections.getByRole('link', { name: '현황', exact: true }).click();
      await expect(main.getByRole('button', { name: /다시/ }).first()).toBeVisible();
      await expect(main).not.toContainText('재검 1장');
      await expect(main).not.toContainText(NONE);
    } finally {
      await context.setOffline(false);
    }
    await expect(todo.getByRole('button', { name: '재검 1장 확인 시작' })).toBeVisible();
  });
}
