import { expect, test, type Browser, type Page } from '@playwright/test';

/**
 * S182: 브라우저를 닫았다가 다시 열어도 로그인한 사람은 하던 일을 이어서 하고 로그아웃할 수 있다.
 * 닫은 브라우저에는 수명이 있는 쿠키만 남는다. 여기서는 그 쿠키만 가진 새 창으로 재현하고,
 * 실제 Edge와 Chrome을 닫았다가 여는 일은 e2e-windows/first-hour.spec.ts가 한다.
 */
const CSRF = '__Host-mv-csrf';

async function signedIn(browser: Browser) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signIn(page);
  return { context, page };
}

async function signIn(page: Page) {
  if (page.url() === 'about:blank') await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
}

async function createProject(page: Page, name: string) {
  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
}

/** 로그인해야 읽을 수 있는 목록을 이 화면의 쿠키로 읽어 본 답 */
const reading = (page: Page) => page.evaluate(async () => (await fetch('/api/v2/projects')).status);

async function signOut(page: Page) {
  // 새 화면이 다 열리면 초점이 제목으로 가고 열려 있던 메뉴가 닫힌다. 그때는 사람처럼 메뉴를 다시 연다.
  const button = page.getByRole('button', { name: '로그아웃', exact: true });
  await expect(async () => {
    if (!(await button.isVisible())) await page.getByLabel(/계정 메뉴/).click();
    await button.click({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
}

test('브라우저를 닫았다가 다시 열어도 작업을 저장하고 로그아웃한다', async ({ browser }) => {
  const { context } = await signedIn(browser);
  const kept = await context.storageState();
  await context.close();
  const again = await browser.newContext({
    storageState: { ...kept, cookies: kept.cookies.filter((cookie) => cookie.expires !== -1) },
  });
  const page = await again.newPage();
  await page.goto('/');
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  await createProject(page, '다시 연 브라우저');
  await expect(page).toHaveURL(/\/data$/);
  await signOut(page);
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
  expect(await reading(page)).toBe(401);
  await again.close();
});

test('변경에 필요한 쿠키가 없으면 권한이 아니라 다시 로그인을 안내하고, 로그인하면 이어서 한다', async ({
  browser,
}) => {
  const { context, page } = await signedIn(browser);
  await page.goto('/admin');
  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill('쿠키 없는 저장');
  await context.clearCookies({ name: CSRF });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
  await expect(page.locator('body')).toContainText('다시 로그인');
  await expect(page.locator('body')).not.toContainText('권한이 없습니다');
  // 화면을 새로 고쳐도 로그인한 것처럼 보이지 않는다
  await page.reload();
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
  await signIn(page);
  await createProject(page, '다시 로그인한 뒤 저장');
  await expect(page).toHaveURL(/\/data$/);
  await context.close();
});

test('변경에 필요한 쿠키가 없어도 로그아웃한다', async ({ browser }) => {
  const { context, page } = await signedIn(browser);
  await context.clearCookies({ name: CSRF });
  await signOut(page);
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
  expect(await reading(page)).toBe(401);
  await context.close();
});
