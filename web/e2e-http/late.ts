import { test as base } from '@playwright/test';

export * from '@playwright/test';

/**
 * 상태를 알리는 0 ms 타이머를 늦춘다. 화면 자신의 상태가 먼저, 목록이 나중에 그려지는 드문 순서가 언제나 나온다.
 */
const late = () => {
  const real = window.setTimeout.bind(window);
  window.setTimeout = ((run: () => void, ms?: number, ...rest: unknown[]) =>
    real(run, ms || 40, ...rest)) as typeof window.setTimeout;
};

export const test = base.extend<object, object>({
  context: async ({ context }, use) => {
    await context.addInitScript(late);
    await use(context);
  },
  browser: [
    async ({ browser }, use) => {
      const context = browser.newContext.bind(browser);
      const page = browser.newPage.bind(browser);
      browser.newContext = async (options) => {
        const made = await context(options);
        await made.addInitScript(late);
        return made;
      };
      browser.newPage = async (options) => {
        const made = await page(options);
        await made.addInitScript(late);
        return made;
      };
      await use(browser);
    },
    { scope: 'worker' },
  ],
});
