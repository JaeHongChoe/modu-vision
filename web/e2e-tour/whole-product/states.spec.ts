import { test } from '@playwright/test';
import { calm, open, snap, state, type Who } from './kit';

/** 답이 오지 않는 화면과 서버가 실패한 화면. 로그인과 계정의 답은 그대로 둔다. */
const main = `/p/${state.main}`;
const pages: [string, Who, string][] = [
  ['today', 'quality', '/'],
  ['data', 'quality', `${main}/data`],
  ['train', 'quality', `${main}/train`],
  ['result', 'quality', `${main}/result`],
  ['operate', 'quality', `${main}/operate`],
  ['inspect', 'quality', `${main}/operate/inspect`],
  ['run', 'inspector', `${main}/operate/inspect/${state.runs.main!.at(-1)}`],
  ['model', 'quality', `${main}/operate/model`],
  ['records', 'quality', `${main}/operate/records`],
  ['trends', 'quality', `${main}/operate/trends`],
  ['drift', 'quality', `${main}/operate/drift`],
  ['settings', 'quality', `${main}/settings`],
  ['admin', 'admin', '/admin'],
  ['users', 'admin', '/admin/users'],
  ['storage', 'admin', '/admin/storage'],
];
for (const [name, who, path] of pages) {
  test(`waiting-${name}`, async ({ browser }) => {
    const page = await open(browser, who);
    // 프로젝트의 이름은 오고 화면이 물은 나머지는 오지 않는다
    await page.route(
      /\/api\/(v2\/projects\/[^/]+\/.+|v2\/(home|server).*|session\/users.*)/,
      () => {},
    );
    await page.goto(path);
    await page.waitForTimeout(2500);
    await snap(page, `waiting-${name}`, '1366-light');
    await page.context().close();
  });
  test(`failed-${name}`, async ({ browser }) => {
    const page = await open(browser, who);
    await page.route(
      /\/api\/(v2\/projects(\/.+)?|v2\/(home|server).*|session\/users.*)$/,
      (route) =>
        route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: '{"code":"internal_error","message":"요청을 처리하지 못했습니다."}',
        }),
    );
    await page.goto(path);
    await page.waitForTimeout(4000);
    await calm(page);
    await snap(page, `failed-${name}`, '1366-light');
    await page.context().close();
  });
}
