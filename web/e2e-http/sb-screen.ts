import { expect, type Page } from '@playwright/test';

export async function inspectScreen(page: Page, name: string) {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.locator('.journey button:enabled').first().focus();
  await page.keyboard.press('Tab');
  await expect(page.locator(':focus')).toBeInViewport({ ratio: 0.999 });
  if (!process.env.SB_SHOTS) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.waitForTimeout(200);
      await page.screenshot({
        path: `${process.env.SB_SHOTS}/${name}-${width}-${colorScheme}.png`,
      });
    }
  }
}
