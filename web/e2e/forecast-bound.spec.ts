import { expect, test, type Page } from '@playwright/test';
import { screenCode } from './screenCode';

/**
 * 다른 창이 설정을 저장하거나 다시 평가한 것이 열려 있는 결과 화면에 언제 보이는가 (V33, A4).
 * 답 하나가 오는 데 ANSWER초가 걸릴 때: 보이는 동안에는 30초와 답 둘 안에 지난 수치를 거두고, 30초와 답 넷 안에 새 수치를
 * 보인다. 창으로 돌아오면 간격을 기다리지 않는다: 답 하나 뒤에 거두고 답 셋 뒤에 새 수치를 보인다.
 */
const EVERY = 30;
const ANSWER = 0.5;
const STEP = 0.25;

interface Remote {
  settings: string;
  evaluations: string[];
  sent: { forecast: number; project: number; list: number };
}
const remote = (page: Page) =>
  page.evaluate(() => (window as unknown as { remote: Remote }).remote);
const forecast = (page: Page) => page.locator('#forecast');

async function step(page: Page, seconds = STEP) {
  await page.clock.runFor(seconds * 1000);
  // 답을 받아 다시 그리는 일은 시계가 아닌 차례로 돈다
  await page.evaluate(
    () =>
      new Promise<void>((done) => {
        const { port1, port2 } = new MessageChannel();
        port1.onmessage = () => done();
        port2.postMessage(null);
      }),
  );
}

async function open(page: Page) {
  // 시계를 세워 두고 시험이 넘긴다
  await page.clock.install({ time: new Date('2026-12-30T01:00:00Z') });
  await page.clock.pauseAt(new Date('2026-12-30T01:00:01Z'));
  await page.route('**/forecast-bound', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<div id="root"></div>' }),
  );
  await page.goto('/forecast-bound');
  await page.addScriptTag({ content: await screenCode('e2e/forecast-bound.tsx') });
  await expect
    .poll(async () => {
      await step(page);
      return forecast(page).textContent();
    })
    .toBe('1 first');
}

const changes = {
  '다른 창이 저장한 설정': {
    make: (page: Page) =>
      page.evaluate(() => void ((window as unknown as { remote: Remote }).remote.settings = '2')),
    after: '2 first',
    read: 'project',
  },
  '다른 창이 마친 재평가': {
    make: (page: Page) =>
      page.evaluate(
        () => void (window as unknown as { remote: Remote }).remote.evaluations.unshift('second'),
      ),
    after: '1 second',
    read: 'list',
  },
} as const;

/** 바뀐 뒤 지난 수치를 거둔 때와 새 수치를 보인 때(초) */
async function times(page: Page, after: string, most: number) {
  let gone: number | null = null;
  for (let at = STEP; at <= most; at += STEP) {
    await step(page);
    const text = await forecast(page).textContent();
    if (gone === null && text !== '1 first') gone = at;
    if (text === after) return { gone: gone!, shown: at };
  }
  throw Error(`${most}초 안에 새 수치를 보이지 않았습니다: ${await forecast(page).textContent()}`);
}

for (const [name, { make, after, read }] of Object.entries(changes)) {
  test(`보이는 동안: ${name}을 30초와 답을 받는 시간 안에 보인다`, async ({ page }) => {
    await open(page);
    // 가장 늦는 때: 화면이 막 읽어 간 바로 뒤에 바뀐다
    const before = (await remote(page)).sent[read];
    await expect
      .poll(
        async () => {
          await step(page);
          return (await remote(page)).sent[read];
        },
        { timeout: 45_000, intervals: [0] },
      )
      .toBeGreaterThan(before);
    await make(page);
    const { gone, shown } = await times(page, after, 2 * EVERY);
    expect(gone).toBeGreaterThan(EVERY / 2);
    expect(gone).toBeLessThanOrEqual(EVERY + 2 * ANSWER + STEP);
    expect(shown).toBeLessThanOrEqual(EVERY + 4 * ANSWER + STEP);
    await expect(page.locator('#history')).toHaveText(after.split(' ')[1]!);
  });

  test(`돌아왔을 때: ${name}을 간격을 기다리지 않고 보인다`, async ({ page }) => {
    await open(page);
    const show = (state: 'hidden' | 'visible') =>
      page.evaluate((state) => {
        Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
        document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
      }, state);
    await show('hidden');
    await step(page, 1);
    const { sent } = await remote(page);
    await make(page);
    await step(page, 2 * EVERY);
    // 보이지 않는 동안에는 묻지 않는다
    expect((await remote(page)).sent).toEqual(sent);
    await show('visible');
    const { gone, shown } = await times(page, after, EVERY / 2);
    expect(gone).toBeLessThanOrEqual(ANSWER + STEP);
    expect(shown).toBeLessThanOrEqual(3 * ANSWER + STEP);
  });
}
