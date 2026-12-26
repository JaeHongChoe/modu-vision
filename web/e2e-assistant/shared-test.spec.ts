import { expect, test, type Page } from '@playwright/test';

// 길목을 하나 남기는 공통 준비(shared-test.ts)가 빠지면 실패한다. 남은 길목이 없으면 웹 서버가 대신 답한다.
// 이 설정에는 baseURL이 없다. 다른 시험처럼 서버 주소를 직접 주고 창을 연다.
const site = () => ({ baseURL: process.env.MV_E2E_NOKEY_URL!, ignoreHTTPSErrors: true });
const answer = (page: Page) =>
  page.evaluate(async () => (await fetch('/standing-route-of-the-browser-specs')).text());

test('어떻게 연 창이든 한 번짜리 길목을 쓴 뒤에 공통 길목이 남고, 길목을 두기 전에는 없다', async ({
  page,
  browser,
}) => {
  const context = await browser.newContext(site());
  const whole = await browser.newContext(site());
  const own = await browser.newPage(site());
  const pages = [page, await page.context().newPage(), await context.newPage(), own];
  const once = { times: 1 };
  try {
    for (const opened of pages) {
      await opened.goto(site().baseURL);
      expect(await answer(opened)).not.toBe('standing');
      await opened.route('**/used-once', (route) => route.abort(), once);
      await opened.evaluate(() => fetch('/used-once').catch(() => undefined));
      expect(await answer(opened)).toBe('standing');
    }
    // 창 묶음 전체에 둔 길목도 같다
    const inWhole = await whole.newPage();
    await inWhole.goto(site().baseURL);
    await whole.route('**/used-once', (route) => route.abort(), once);
    await inWhole.evaluate(() => fetch('/used-once').catch(() => undefined));
    expect(await answer(inWhole)).toBe('standing');
  } finally {
    await own.close();
    await whole.close();
    await context.close();
  }
});

test('길목을 모두 거두어도 공통 길목은 남고, 그 뒤의 한 번짜리 길목을 쓴 뒤에도 남는다', async ({
  page,
  context,
}) => {
  await page.goto(site().baseURL);
  // 길목을 둔 적이 없으면 거두어도 새로 생기지 않는다
  await page.unrouteAll({ behavior: 'wait' });
  expect(await answer(page)).not.toBe('standing');
  for (const target of [page, context, page]) {
    await target.route('**/used-once', (route) => route.abort(), { times: 1 });
    await target.unrouteAll({ behavior: 'wait' });
    expect(await answer(page)).toBe('standing');
    await target.route('**/used-once', (route) => route.abort(), { times: 1 });
    await page.evaluate(() => fetch('/used-once').catch(() => undefined));
    expect(await answer(page)).toBe('standing');
  }
});

test('길목을 모두 거두는 동안 일하던 처리 하나가 먼저 끝나도 나머지는 제 답을 보낸다', async ({
  page,
}) => {
  await page.goto(site().baseURL);
  const release: (() => void)[] = [];
  for (const name of ['first', 'second'])
    await page.route('**/working-' + name, async (route) => {
      await new Promise<void>((done) => release.push(done));
      await route.fulfill({ contentType: 'text/plain', body: name });
    });
  const ask = (name: string) =>
    page.evaluate(async (path) => (await fetch(path)).text(), '/working-' + name);
  const first = ask('first');
  await expect.poll(() => release.length).toBe(1);
  const second = ask('second');
  await expect.poll(() => release.length).toBe(2);
  const emptied = page.unrouteAll({ behavior: 'wait' });
  release[0]!();
  expect(await first).toBe('first');
  // 가로채기가 꺼졌다면 이 왕복 뒤에는 둘째 요청이 이미 웹 서버로 갔다
  await page.evaluate(() => fetch('/').then((answered) => answered.text()));
  release[1]!();
  await emptied;
  expect(await second).toBe('second');
});
