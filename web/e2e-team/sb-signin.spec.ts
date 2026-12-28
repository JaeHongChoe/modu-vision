import { expect, test } from '@playwright/test';

test('로그인이 거절되면 계정 상태를 단정하지 않고 관리자에게 문의하도록 안내합니다', async ({
  page,
}) => {
  await page.goto('/');
  const username = page.getByLabel('로그인 아이디');
  await username.fill(crypto.randomUUID());
  await page.keyboard.press('Tab');
  await expect(page.locator('#login-password')).toBeFocused();
  await page.keyboard.type(crypto.randomUUID());
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: '로그인', exact: true })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('alert')).toContainText('사용 중지 여부는 관리자에게 문의하십시오.');
  if (process.env.SB_SHOTS) {
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      for (const colorScheme of ['light', 'dark'] as const) {
        await page.emulateMedia({ colorScheme });
        await page.waitForTimeout(200);
        await page.screenshot({
          path: `${process.env.SB_SHOTS}/signin-${width}-${colorScheme}.png`,
        });
      }
    }
  }
});
