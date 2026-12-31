import { expect, type Browser, type Page } from '@playwright/test';
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

export const { WALK, SHOTS } = process.env as { WALK: string; SHOTS: string };
export const photos = join(WALK, 'photos');
export const state = JSON.parse(readFileSync(join(WALK, 'state.json'), 'utf8')) as Record<
  string,
  string
> & {
  runs: Record<string, string[]>;
};
const people = () =>
  JSON.parse(readFileSync(join(WALK, 'people.json'), 'utf8')) as Record<
    string,
    { name: string; password: string }
  >;
export type Who = 'admin' | 'quality' | 'inspector' | 'second' | 'labeller' | 'viewer';
export type Look = '1366-light' | '1366-dark' | '1920-light' | '1920-dark' | '420-light';
export const ALL: Look[] = ['1366-light', '1366-dark', '1920-light', '1920-dark'];
/** 두 크기와 두 배색을 한 번씩. EVERY_LOOK=1이면 모든 장면을 네 모습으로 찍는다 */
export const PAIR: Look[] = process.env.EVERY_LOOK ? ALL : ['1366-light', '1920-dark'];
export const size = (look: Look) =>
  look.startsWith('420')
    ? { width: 420, height: 800 }
    : look.startsWith('1366')
      ? { width: 1366, height: 768 }
      : { width: 1920, height: 1080 };

export async function signIn(page: Page, who: Who) {
  const { name, password } = people()[who]!;
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(name);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible({
    timeout: 60_000,
  });
}

/** 한 사람의 창. 로그인은 사람마다 한 번 하고 저장해 둔 것을 쓴다. 안내를 이미 읽은 사람으로 연다. */
export async function open(
  browser: Browser,
  who: Who,
  look: Look = '1366-light',
  keepGuide = false,
) {
  mkdirSync(join(WALK, 'sessions'), { recursive: true });
  const kept = join(WALK, 'sessions', `${who}-${process.env.TEST_PARALLEL_INDEX}.json`);
  const context = await browser.newContext({
    viewport: size(look),
    colorScheme: look.endsWith('dark') ? 'dark' : 'light',
    ...(existsSync(kept) && !keepGuide ? { storageState: kept } : {}),
  });
  const page = await context.newPage();
  await page.goto('/');
  const box = page.getByLabel('로그인 아이디');
  const today = page.getByRole('heading', { level: 1, name: '오늘' });
  await box.or(today).first().waitFor({ timeout: 60_000 });
  if (await box.isVisible()) {
    await signIn(page, who);
    const guide = page.getByRole('button', { name: '확인했습니다' });
    await page.waitForTimeout(500);
    if (!keepGuide) {
      if (await guide.count()) await guide.first().click();
      writeFileSync(kept, JSON.stringify(await context.storageState()));
    }
  }
  return page;
}

/** 움직임과 불러오기가 끝난 화면 */
export async function calm(page: Page) {
  await page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
  await page
    .waitForFunction(
      () =>
        !/불러오는 중|확인하고 있습니다/.test(document.querySelector('#main')?.textContent ?? ''),
      null,
      { timeout: 8000 },
    )
    .catch(() => {});
  await page.waitForTimeout(350);
}

export async function snap(page: Page, name: string, look: Look, whole = false) {
  mkdirSync(SHOTS, { recursive: true });
  const save = (tail: string) =>
    page.screenshot({ path: join(SHOTS, `${name}-${look}${tail}.png`), animations: 'disabled' });
  await save('');
  if (!whole) return;
  const { height } = size(look);
  const full = await page.evaluate(() => document.documentElement.scrollHeight);
  appendFileSync(join(SHOTS, 'heights.tsv'), `${name}\t${look}\t${full}\n`);
  const step = height - 150; // 머리글 아래에 앞 화면의 끝이 조금 겹친다
  for (let i = 1; i <= 4 && i * step < full - 160; i++) {
    await page.evaluate((y) => window.scrollTo(0, y), i * step);
    await page.waitForTimeout(150);
    await save(`-s${i}`);
  }
  await page.evaluate(() => window.scrollTo(0, 0));
}

export const button = (p: Page, name: string | RegExp) =>
  p.getByRole('button', typeof name === 'string' ? { name, exact: true } : { name }).first();

/** 화면을 열고 한 동작을 한 뒤 두 모습으로 찍는다. 동작이 실패해도 그때의 화면은 남긴다. */
export async function scene(
  browser: Browser,
  name: string,
  who: Who,
  path: string,
  act: (p: Page) => Promise<unknown>,
) {
  const page = await open(browser, who, PAIR[0], name === 'guide');
  await page.goto(path);
  await calm(page);
  try {
    await act(page);
  } finally {
    await calm(page);
    for (const look of PAIR) {
      await page.emulateMedia({ colorScheme: look.endsWith('dark') ? 'dark' : 'light' });
      await page.setViewportSize(size(look));
      await page.waitForTimeout(400);
      await snap(page, name, look);
    }
    await page.context().close();
  }
}
