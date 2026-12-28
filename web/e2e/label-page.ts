import type { Locator, Page } from '@playwright/test';

/** 검토용 폴더를 지정했을 때만 두 창 크기의 결과를 남긴다. */
export async function captureLabelPage(page: Page, name: string, target?: Locator) {
  const dir = process.env.MV_LABEL_PAGE_DIR;
  const initial = page.viewportSize();
  if (!dir || !initial) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await target?.evaluate((el) => el.scrollIntoView({ block: 'center', behavior: 'instant' }));
    await page.screenshot({ path: `${dir}/${name}-${width}.png`, animations: 'disabled' });
  }
  await page.setViewportSize(initial);
}
