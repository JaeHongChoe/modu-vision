import { expect, test, type Page } from '@playwright/test';
import { screenCode } from './screenCode';

/**
 * 승인 카드의 이른 누름 (V39): 사진이 있는 카드와 없는 카드가 같다. 단추는 꺼지지 않고 받지 않은 까닭을 말한다. 그 말은 시간이
 * 차고 3초 동안 보인 뒤에 거두며, 자리는 남는다. 받은 승인과 함께 서지 않는다.
 */
const REFUSED = '승인 요청이 화면에 나온 직후의 누름은 받지 않았습니다.';
const approved = (page: Page) => page.evaluate(() => document.body.dataset.approved);
const approve = (page: Page) => page.getByRole('button', { name: '승인하고 실행' });
const said = (page: Page) => page.locator('[data-early]').getByText(REFUSED);

async function open(page: Page, card: string) {
  await page.setViewportSize({ width: 800, height: 900 });
  await page.route('**/guard-test', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<div id="root"></div>' }),
  );
  await page.route(/\/inspections\/.*\/image/, (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"/>',
    }),
  );
  // 시계를 세워 두고 시험이 넘긴다: 이른 누름과 때가 찬 누름이 기계의 빠르기에 달리지 않는다
  await page.clock.install({ time: new Date('2026-12-30T01:00:00Z') });
  await page.clock.pauseAt(new Date('2026-12-30T01:00:01Z'));
  await page.goto('/guard-test' + card);
  await page.addScriptTag({ content: await screenCode('e2e/guard-approval.tsx') });
  await expect(approve(page)).toBeVisible();
  // 읽어 주는 칸이 받는 글을 센다
  await page.evaluate(() => {
    document.body.dataset.heard = '0';
    new MutationObserver((changes) => {
      const added = changes.flatMap((change) => [...change.addedNodes]);
      const heard = Number(document.body.dataset.heard) + added.length;
      document.body.dataset.heard = String(heard);
    }).observe(document.querySelector('[data-early]')!, { childList: true });
  });
  const check = page.getByRole('checkbox');
  if (await check.count()) await check.check();
}
const heard = (page: Page) => page.evaluate(() => Number(document.body.dataset.heard));

for (const [name, card] of [
  ['사진이 있는 카드', ''],
  ['사진이 없는 카드', '#plain'],
] as const) {
  test(`${name}: 이른 누름마다 까닭을 말하고, 시간이 차면 받는다`, async ({ page }) => {
    await open(page, card);
    await expect(approve(page)).toHaveAttribute('aria-disabled', 'true');
    expect(await approve(page).evaluate((button: HTMLButtonElement) => button.disabled)).toBe(
      false,
    );
    await approve(page).click({ force: true });
    await expect(said(page)).toBeVisible();
    expect(await heard(page)).toBe(1);
    await approve(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => heard(page)).toBe(2);
    expect(await approved(page)).toBeUndefined();
    const place = await approve(page).boundingBox();
    // 시간이 차면 말이 남아 있어도 단추는 받는다
    await page.clock.runFor(1000);
    await expect(approve(page)).not.toHaveAttribute('aria-disabled');
    await expect(said(page)).toBeVisible();
    await page.clock.runFor(3000);
    await expect(said(page)).toBeHidden();
    expect(await approve(page).boundingBox()).toEqual(place);
    await approve(page).click();
    await expect.poll(() => approved(page)).toBeTruthy();
    expect(await heard(page)).toBe(2);
  });

  test(`${name}: 말이 보이는 동안 승인하면 그 말은 함께 사라진다`, async ({ page }) => {
    await open(page, card);
    await approve(page).click({ force: true });
    await expect(said(page)).toBeVisible();
    await page.clock.runFor(1000);
    await expect(said(page)).toBeVisible();
    await approve(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => approved(page)).toBeTruthy();
    await expect(said(page)).toBeHidden();
  });
}
