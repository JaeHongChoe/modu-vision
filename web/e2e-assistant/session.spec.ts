import { expect, test, type Browser, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';

/**
 * 팀 서버의 계정 메뉴: `모든 기기에서 로그아웃`은 이 계정의 다른 브라우저 로그인까지 끝낸다
 * (POST /api/session/logout?everywhere=true). 보통 `로그아웃`은 이 브라우저만 끝낸다.
 */
const PASSWORD = 'fixture-password-123';
const URL_ = () => process.env.MV_E2E_NOKEY_URL!;

async function signedIn(browser: Browser, width = 1280) {
  const ctx = await browser.newContext({
    baseURL: URL_(),
    ignoreHTTPSErrors: true,
    viewport: { width, height: 900 },
  });
  const page = await ctx.newPage();
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('member');
  await page.getByLabel('비밀번호').fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByLabel('계정 메뉴 (member)', { exact: true })).toBeVisible();
  return { ctx, page };
}

const menu = (page: Page) => page.locator('.account-options');

test('모든 기기에서 로그아웃은 다른 브라우저의 로그인도 끝낸다', async ({ browser }) => {
  const a = await signedIn(browser);
  const b = await signedIn(browser, 820);
  try {
    // 메뉴 캡처 (합성 계정 이름만): 1280·820, 밝게·어둡게
    mkdirSync('docs/contracts', { recursive: true });
    for (const { page, width } of [
      { page: a.page, width: 1280 },
      { page: b.page, width: 820 },
    ])
      for (const scheme of ['light', 'dark'] as const) {
        await page.emulateMedia({ colorScheme: scheme });
        await page.getByLabel('계정 메뉴 (member)', { exact: true }).click();
        await expect(
          menu(page).getByRole('button', { name: '모든 기기에서 로그아웃' }),
        ).toBeVisible();
        // 메뉴의 단추는 모두 같은 모양이다
        await expect(menu(page).locator('.btn.ghost')).toHaveCount(0);
        await expect(menu(page)).toContainText('다른 브라우저와 기기의 로그인도 함께 끝납니다.');
        await page.screenshot({
          path: `docs/contracts/account-menu-${width}-${scheme}.png`,
          animations: 'disabled',
        });
        await page.keyboard.press('Escape');
        await expect(menu(page)).toBeHidden();
      }
    await a.page.emulateMedia({ colorScheme: 'light' });
    await a.page.getByLabel('계정 메뉴 (member)', { exact: true }).click();
    await menu(a.page).getByRole('button', { name: '모든 기기에서 로그아웃' }).click();
    await expect(a.page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
    // 다른 브라우저도 다음 요청에서 로그인 화면으로 돌아간다
    await b.page.reload();
    await expect(b.page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
  } finally {
    await a.ctx.close();
    await b.ctx.close();
  }
});
