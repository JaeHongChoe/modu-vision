import { expect, test, type Page } from '@playwright/test';
import { screenCode } from './screenCode';

/**
 * 다른 창이 설정을 저장하거나 다시 평가한 것이 열려 있는 결과 화면에 언제 보이는가 (V33, A4).
 * 답 하나가 오는 데 ANSWER초가 걸릴 때: 보이는 동안에는 30초와 답 둘 안에 지난 수치를 거두고, 30초와 답 넷 안에 새 수치를
 * 보인다. 창으로 돌아오면 간격을 기다리지 않는다: 답 하나 뒤에 거두고 답 셋 뒤에 새 수치를 보인다.
 * 결과 본문도 그 안에 있다 (V49): 보이는 동안에는 30초와 답 셋, 돌아오면 답 하나 뒤에 새 본문이 지난 본문을 대신한다.
 */
const EVERY = 30;
const ANSWER = 0.5;
const STEP = 0.1;
/** 답 n개가 이어서 오는 시간. 멈춘 시계에서는 답 하나가 화면에 닿는 것이 다음 걸음이므로 답마다 한 걸음을 더한다 */
const answers = (n: number) => n * (ANSWER + STEP) + 1e-6;

interface Remote {
  settings: string;
  evaluations: string[];
  sent: { forecast: number; project: number; list: number; body: number };
  bodyMs: number;
}
const remote = (page: Page) =>
  page.evaluate(() => (window as unknown as { remote: Remote }).remote);
const forecast = (page: Page) => page.locator('#forecast');
const body = (page: Page) => page.locator('#body');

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
    .poll(
      async () => {
        await step(page);
        return forecast(page).textContent();
      },
      { timeout: 45_000, intervals: [0] },
    )
    .toBe('1 first');
  await expect(body(page)).toHaveText('1 first');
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

/** 바뀐 뒤 지난 수치를 거둔 때와 새 수치를 보인 때, 새 본문이 온 때(초) */
async function times(page: Page, after: string, most: number) {
  let gone: number | null = null;
  let shown: number | null = null;
  let read: number | null = null;
  for (let n = 1; n * STEP <= most; n++) {
    const at = n * STEP;
    await step(page);
    const text = await forecast(page).textContent();
    if (gone === null && text !== '1 first') gone = at;
    if (shown === null && text === after) shown = at;
    const now = await body(page).textContent();
    if (read === null && now === after) read = at;
    // 새 본문이 온 뒤에는 지난 본문으로 돌아가지 않는다
    if (read !== null) expect(now).toBe(after);
    if (shown !== null && read !== null) return { gone: gone!, shown, body: read };
  }
  throw Error(
    `${most}초 안에 새 수치를 보이지 않았습니다: ${await forecast(page).textContent()}, ${await body(page).textContent()}`,
  );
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
    const { gone, shown, body: whole } = await times(page, after, 2 * EVERY);
    expect(gone).toBeGreaterThan(EVERY / 2);
    expect(gone).toBeLessThanOrEqual(EVERY + answers(2));
    expect(shown).toBeLessThanOrEqual(EVERY + answers(4));
    expect(whole).toBeLessThanOrEqual(EVERY + answers(3));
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
    const { gone, shown, body: whole } = await times(page, after, EVERY / 2);
    expect(gone).toBeLessThanOrEqual(answers(1));
    expect(shown).toBeLessThanOrEqual(answers(3));
    expect(whole).toBeLessThanOrEqual(answers(1));
  });
  test(`바뀌기 전에 보낸 본문 조회가 늦게 와도: ${name}의 본문이 마지막에 남는다`, async ({
    page,
  }) => {
    await open(page);
    // 지난 상태를 담은 조회가 두 간격이 지나도록 오지 않는다
    await page.evaluate(
      (after) => {
        const at = window as unknown as { remote: Remote; readBody: () => void };
        at.remote.bodyMs = after;
        at.readBody();
      },
      2 * EVERY * 1000,
    );
    await step(page);
    await make(page);
    const { body: whole } = await times(page, after, 2 * EVERY - 2 * STEP);
    expect(whole).toBeLessThanOrEqual(EVERY + answers(3));
    for (let at = 0; at < 2 * EVERY; at += 5) {
      await step(page, 5);
      await expect(body(page)).toHaveText(after);
    }
  });
}
