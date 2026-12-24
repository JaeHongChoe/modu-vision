// @ts-nocheck
import { test as base, type BrowserContext, type Page } from 'playwright/test';

// e2e-http와 e2e-team의 모든 시험이 '@playwright/test'로 가져오는 모듈이다. 두 설정 파일의 tsconfig 항목이
// (tsconfig.browser-specs.json) 그 이름을 이 파일로 잇는다. 시험 파일은 고치지 않아도 되고 새 시험도 저절로 따른다.
export * from 'playwright/test';

/** 제품이 요청하지 않는 주소. shared-test.spec.ts만 이 주소를 불러 길목이 남아 있는지 본다. */
export const STANDING_ROUTE = '**/standing-route-of-the-browser-specs';

/**
 * 창이 첫 길목(route)을 둘 때 아무 요청과도 맞지 않는 길목 하나를 함께 두어 끝까지 남긴다.
 *
 * Playwright는 마지막 길목이 없어질 때 요청 가로채기를 끈다. `{ times: 1 }` 길목은 쓰이는 순간 없어지는데, 그때 화면이
 * 곧바로 보낸 요청은 브라우저를 떠나지 못하고 사라져 화면이 끝없이 기다린다. 길목이 하나 남아 있으면 가로채기를 끄지 않는다.
 *
 * 창을 열 때 미리 두지 않는 까닭: 가로채기를 켜는 순간 브라우저가 기억한 사진을 버리고 캐시를 끈다. 미리 켜 두면 도중에 둔
 * 사진 길목이 이미 받은 사진에 듣지 않고, 길목을 쓰지 않는 시험도 캐시 없이 돌게 된다.
 */
function keepOneRoute(target: BrowserContext | Page) {
  const route = target.route.bind(target);
  let standing: ReturnType<typeof route> | undefined;
  target.route = async (...args) => {
    await (standing ??= route(STANDING_ROUTE, (asked) =>
      asked.fulfill({ contentType: 'text/plain', body: 'standing' }),
    ));
    return route(...args);
  };
}

export const test = base.extend<object, object>({
  browser: [
    async ({ browser }, use) => {
      // page 준비 과정, browser.newContext()와 browser.newPage()가 모두 이 함수로 창을 만든다.
      const open = browser.newContext.bind(browser);
      browser.newContext = async (options) => {
        const context = await open(options);
        keepOneRoute(context);
        context.on('page', keepOneRoute);
        return context;
      };
      await use(browser);
      browser.newContext = open;
    },
    { scope: 'worker' },
  ],
});
