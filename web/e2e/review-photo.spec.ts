import { expect, test } from '@playwright/test';
import { openFaultApp } from './fault-app';
import { confirmKey } from './confirm';

for (const kind of ['anomaly', 'segmentation', 'patch']) {
  test(`${kind} 색 표시와 테두리는 따로 켜고 합격 전에는 색을 지운다`, async ({ page }) => {
    await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast');
    await page.evaluate((kind) => {
      const { api, change } = window.runFaults;
      change.listInspectionRows = (rows: { items: object[] }) => ({
        ...rows,
        items: rows.items.map((row) => ({
          ...row,
          explanationUrl: null,
          threshold: 0.5,
          score: 0.9,
          ...(kind === 'patch'
            ? {
                candidates: [
                  { x: 1024, y: 512, width: 100, height: 100, area: 10000, peakScore: 0.9 },
                ],
              }
            : { regions: [{ x: 1024, y: 512, w: 100, h: 100, confidence: 0.9 }] }),
          ...(kind === 'segmentation' ? { overlayUrl: 'mask' } : { heatmapUrl: 'map' }),
        })),
      });
      api.inspectionPhotoView = async () => ({
        width: 2304,
        photoContent: 'a'.repeat(64),
        height: 1152,
        tileSize: 1024,
        maxLevel: 2,
        baseLongSide: 2048,
      });
      api.inspectionViewUrl = (_project, _run, id, part, paint) => {
        if (part !== 'base') return `/held-tile/${id}-${part.col}-${part.row}`;
        const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="2048" height="1024" viewBox="0 0 2304 1152"><rect width="2304" height="1152" fill="silver"/><text x="80" y="80">${id}</text>${paint ? '<rect x="1024" y="512" width="100" height="100" fill="red"/>' : ''}</svg>`;
        return 'data:image/svg+xml,' + encodeURIComponent(svg);
      };
    }, kind);
    await page.route('**/held-tile/*', () => {});
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 15000 });
    const paint = page.getByRole('checkbox', { name: '기준 이상 영역에 색 표시' });
    const lines = page.locator('.review .zs-outlines');
    const pass = page.locator('.review .decide-btn.pass');
    const count = () => page.evaluate(() => window.runFaults.asked.decideInspection.length);
    for (const key of ['p', 'f']) {
      for (let i = 0; i < 12; i++) {
        await page.locator('.review .zs-viewport').focus();
        if (await pass.count()) break;
        await page.keyboard.press(']');
      }
      await expect(pass).toBeEnabled();
      await expect(lines).toBeVisible();
      await expect(paint).not.toBeChecked();
      await paint.check();
      await expect(page.locator('.zs-paint')).toBeVisible();
      await page.locator('.review .zs-viewport').focus();
      if (key === 'p') {
        await page.keyboard.press('Shift+0');
        await expect(page.locator('.review .zs')).toHaveAttribute(
          'data-original-not-seen',
          'loading',
        );
        await page.keyboard.press('p');
        await expect(page.locator('.decide-armed')).toContainText('원본을 받는 중입니다');
        await expect(page.locator('.decide-armed')).toContainText('색 표시를 껐습니다');
        await expect(page.locator('.zs-paint')).toHaveCount(0);
        expect(await count()).toBe(0);
      }
      await confirmKey(page, key === 'p' ? 'Enter' : key);
      await expect.poll(count).toBe(key === 'p' ? 1 : 2);
    }
    await expect(paint).not.toBeChecked();
  });
}
