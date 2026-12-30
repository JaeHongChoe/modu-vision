import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { inspection } from '../src/messages';
import { partImage } from './images';
import { call, fixture } from './site-helpers';

test('새 기준은 저장하고 위치를 찾지 못하는 운영 모델의 검사는 거절한다', async ({ page }) => {
  const id = (await fixture('evaluation_fixture', 'operating-segmentation')).trim();
  const path = `/projects/${id}/models/job_browser_saved_evaluation/inspections/upload`;
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir) mkdirSync(dir, { recursive: true });
  await page.goto(`/p/${id}/result`);
  await page.getByText('종류별 표, 사진별 판정과 판정 기준', { exact: true }).click();
  const card = page.locator('.threshold-card');
  await card.getByRole('slider').press('End');
  await card.getByRole('button', { name: '기준 저장', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '변경한 기준 저장' }).click();
  const notice = page.getByText(/판정 기준을 저장했습니다\. 이 모델로 검사하지 마십시오\./);
  await expect(notice).toBeVisible();
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await expect(notice).toBeVisible();
    if (dir)
      await page.screenshot({ path: join(dir, `threshold-${width}.png`), animations: 'disabled' });
  }
  const body = new FormData();
  body.append('files', new Blob([new Uint8Array(partImage(15, true))]), 'part.png');
  const refused = await call(path, { method: 'POST', body });
  expect(refused).toMatchObject({
    status: 409,
    body: { code: 'model_may_not_inspect', details: { reason: 'few_located' } },
  });
  await page.goto(`/p/${id}/operate/inspect`);
  const warning = page.getByText(inspection.gate.recall).first();
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await expect(warning).toBeVisible();
    await warning.scrollIntoViewIfNeeded();
    if (dir)
      await page.screenshot({ path: join(dir, `refusal-${width}.png`), animations: 'disabled' });
  }
});
