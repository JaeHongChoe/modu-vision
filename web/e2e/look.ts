import { expect, type Locator, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/** 두 화면 폭에서 가로로 넘치지 않는지 보고, MV_CAPTURE_DIR이 있으면 밝고 어두운 화면을 실제 크기로 남긴다. */
export async function look(page: Page, name: string, focus?: Locator) {
  for (const size of [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ]) {
    await page.setViewportSize(size);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      size.width,
    );
    if (!process.env.MV_CAPTURE_DIR) continue;
    await focus?.scrollIntoViewIfNeeded();
    mkdirSync(process.env.MV_CAPTURE_DIR, { recursive: true });
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `${name}-${colorScheme}-${size.width}.png`),
        animations: 'disabled',
      });
    }
  }
}
