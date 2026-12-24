// @ts-nocheck
import { expect, test } from '@playwright/test';
import { fixture } from './site-helpers';
test('picture', async ({ page }) => {
  const id = JSON.parse(await fixture('evaluation_charts_fixture')).detection;
  let n = 10;
  await page.route('**/evaluation-charts*', async (route) => {
    const response = await route.fetch(); const body = await response.json();
    const d = body.preview.photos.find((p) => p.defective);
    body.preview.photos = Array.from({ length: n }, (_, i) => ({ ...d, name: `d${i}.png`, score: 0.4, overflow: null }));
    await route.fulfill({ response, json: body });
  });
  for (n of [10, 100]) {
    await page.goto(`/p/${id}/result`);
    const chart = page.getByTestId('threshold-preview');
    await chart.getByRole('slider', { name: '판정 기준' }).press('End');
    const b = (await chart.locator('.score-histogram').screenshot()).toString('base64');
    for (let i = 0, k = 0; i < b.length; i += 3000, k++) console.log(`PICTURE ${n} ${String(k).padStart(3, '0')} ${b.slice(i, i + 3000)}`);
  }
});
