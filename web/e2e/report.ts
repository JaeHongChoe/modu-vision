import { join } from 'node:path';
import { expect, type Page } from '@playwright/test';

export async function checkReportThemes(page: Page) {
  const report = page.getByRole('button', { name: /^모델 결과 보고서/ });
  for (const width of [1280, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await report.click();
      const csv = page.getByRole('button', { name: '모델 평가 집계 CSV 내려받기' });
      await expect(csv).toBeVisible();
      await expect(report).toBeEnabled();
      await expect(page.getByRole('button', { name: 'HTML로 내려받기' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'XLSX로 내려받기' })).toBeVisible();
      if (process.env.MV_CAPTURE_DIR) {
        const task = (await page.locator('.reading-result').count()) ? 'reading' : 'restoration';
        await page.screenshot({
          fullPage: true,
          path: join(process.env.MV_CAPTURE_DIR, `result-${task}-${colorScheme}-${width}.png`),
        });
        await page.locator('.report-box').screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `report-${task}-${colorScheme}-${width}.png`),
        });
      }
      const download = page.waitForEvent('download');
      await csv.click();
      expect((await download).suggestedFilename()).toMatch(/\.csv$/);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        page.viewportSize()!.width,
      );
    }
  }
}
