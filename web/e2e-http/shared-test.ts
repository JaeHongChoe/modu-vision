import { test as base, type BrowserContext, type Page } from 'playwright/test';
import { OPENED_ENV, OPENED_PREFIX } from './opened';

// e2e-http, e2e-team과 e2e-assistant의 모든 시험이 '@playwright/test'로 가져오는 모듈이다. 세 설정 파일의 tsconfig 항목이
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
 *
 * `unrouteAll`은 부르는 즉시 목록을 비우고, 일하던 처리가 끝나기를 기다린 뒤 가로채기를 끈다. 그래서 비운 바로 그 자리에서
 * 공통 길목을 다시 둔다. 목록이 비어 있는 순간이 없으므로 요청이 사라지지 않고, 둘 이상이 일하던 중에 하나가 먼저 끝나도
 * 나머지 요청을 Playwright가 처리 없이 보내 버리지 않는다("Route is already handled!").
 */
function keepOneRoute(target: BrowserContext | Page) {
  const route = target.route.bind(target);
  const unrouteAll = target.unrouteAll.bind(target);
  let standing: ReturnType<typeof route> | undefined;
  const hold = () =>
    (standing ??= route(STANDING_ROUTE, (asked) =>
      asked.fulfill({ contentType: 'text/plain', body: 'standing' }),
    ));
  target.route = async (...args) => {
    await hold();
    return route(...args);
  };
  target.unrouteAll = async (options) => {
    const emptied = unrouteAll(options);
    if (!standing) return emptied;
    standing = undefined;
    await Promise.all([hold(), emptied]);
  };
}

/**
 * 창 묶음을 닫기 전에 그 안의 길목을 모두 거두고, 일하던 처리의 오류를 버린다.
 *
 * 화면은 시험이 끝나는 순간에도 목록을 다시 묻는다. 그 요청을 받은 처리가 `route.fetch()`의 답을 기다리는 사이에 창이 닫히면
 * 오류가 나고, Playwright는 그 오류를 그때 돌던 시험이나 바로 다음 시험의 실패로 적는다. 닫힌 창의 답은 아무도 보지 않는다.
 * 시험이 도는 동안 처리에서 난 오류는 그대로 실패다.
 */
function endRoutesBeforeClosing(context: BrowserContext) {
  const close = context.close.bind(context);
  context.close = async (options) => {
    await Promise.all(
      [context, ...context.pages()].map((target) =>
        target.unrouteAll({ behavior: 'ignoreErrors' }).catch(() => undefined),
      ),
    );
    await close(options);
  };
}

export const test = base.extend<object, { openedServer: void }>({
  // 이름이 opened로 시작하는 묶음의 시험은 라인 연동과 자동 합격을 연 시험용 서버의 주소와 폴더를 쓴다 (opened.ts).
  // 묶음마다 작업 프로세스가 따로여서 다른 묶음의 환경은 바뀌지 않는다.
  openedServer: [
    // eslint-disable-next-line no-empty-pattern -- Playwright는 첫 인수를 구조 분해로만 받는다.
    async ({}, use, { project }) => {
      if (project.name.startsWith(OPENED_PREFIX))
        for (const [name, value] of Object.entries(process.env))
          if (name.startsWith(OPENED_ENV)) process.env[name.slice(OPENED_ENV.length)] = value;
      await use();
    },
    { scope: 'worker', auto: true },
  ],
  browser: [
    async ({ browser }, use) => {
      // page 준비 과정, browser.newContext()와 browser.newPage()가 모두 이 함수로 창을 만든다.
      const open = browser.newContext.bind(browser);
      browser.newContext = async (options) => {
        const context = await open(options);
        keepOneRoute(context);
        context.on('page', keepOneRoute);
        endRoutesBeforeClosing(context);
        return context;
      };
      await use(browser);
      browser.newContext = open;
    },
    { scope: 'worker' },
  ],
});
