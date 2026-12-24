import { expect, test, type Page } from '@playwright/test';

// 모든 창에 남는 길목(shared-test.ts)이 빠지면 실패한다. 길목이 없으면 웹 서버가 대신 답한다.
const answer = (page: Page) =>
  page.evaluate(async () => (await fetch('/standing-route-of-the-browser-specs')).text());

test('어떻게 연 창이든 공통 길목이 있고, 한 번짜리 길목을 쓴 뒤에도 남는다', async ({
  page,
  browser,
}) => {
  const context = await browser.newContext();
  const own = await browser.newPage();
  const pages = [page, await page.context().newPage(), await context.newPage(), own];
  try {
    for (const opened of pages) {
      await opened.goto('/');
      expect(await answer(opened)).toBe('standing');
      await opened.route('**/used-once', (route) => route.abort(), { times: 1 });
      await opened.evaluate(() => fetch('/used-once').catch(() => undefined));
      expect(await answer(opened)).toBe('standing');
    }
  } finally {
    await own.close();
    await context.close();
  }
});
