import { expect, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

export async function capture(page: Page, name: string) {
  const path = process.env.MV_ASSIST_ARTIFACTS;
  if (!path) return;
  mkdirSync(path, { recursive: true });
  for (const width of [1280, 820]) {
    await page.setViewportSize({ width, height: 860 });
    await page.evaluate(() => window.scrollTo(0, 0));
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.screenshot({
        path: join(path, name + '-' + width + '-' + colorScheme + '.png'),
        fullPage: true,
      });
    }
    console.log(
      'layout',
      name,
      width,
      await page.evaluate(() => ({
        height: document.documentElement.scrollHeight,
        words: (document.querySelector<HTMLElement>('#main')?.innerText ?? '').trim().split(/\s+/)
          .length,
      })),
    );
  }
  await page.setViewportSize({ width: 1280, height: 860 });
}
export async function draw(
  page: Page,
  method: 'hand' | 'box' | 'point',
  rect: number[],
  reviewOnNavigation = false,
) {
  const start = performance.now();
  const assisted = method !== 'hand';
  const toggle = page.getByRole('button', { name: '보조 도구' });
  if (assisted && (await toggle.getAttribute('aria-pressed')) !== 'true') await toggle.click();
  const stage = page.locator('.det-main .stage');
  if (!assisted) {
    await expect(stage).toHaveAttribute('aria-busy', 'false');
    await expect(page.getByRole('button', { name: '+ 박스 추가', exact: true })).toBeEnabled();
  }
  await stage.scrollIntoViewIfNeeded();
  if (assisted)
    await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
  const area = (await stage.boundingBox())!;
  const [x, y, w, h] = rect as [number, number, number, number];
  if (method === 'point')
    await page.mouse.click(area.x + (x + w / 2) * area.width, area.y + (y + h / 2) * area.height);
  else {
    const pad = method === 'box' ? 0.015 : 0;
    await page.mouse.move(area.x + (x - pad) * area.width, area.y + (y - pad) * area.height);
    await page.mouse.down();
    await page.mouse.move(
      area.x + (x + w + pad) * area.width,
      area.y + (y + h + pad) * area.height,
      { steps: 4 },
    );
    await page.mouse.up();
  }
  if (assisted) {
    const accept = page.getByRole('button', { name: '채택 A', exact: true });
    await expect(accept).toBeEnabled({ timeout: 45000 });
    if (!reviewOnNavigation) {
      await accept.click();
      await expect(accept).toBeDisabled();
      await toggle.click();
    }
  } else await expect(page.locator('.save-line')).toContainText('저장됨');
  return performance.now() - start;
}
