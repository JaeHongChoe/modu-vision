import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { colourImage, writeFolder } from './images';
import { answerNormal, api, confirmScratchStart, seedDetection, trainFast } from './site-helpers';

test('probe R714', async ({ page }) => {
  test.setTimeout(3_000_000);
  const work = mkdtempSync(join(tmpdir(), 'mv-probe-'));
  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill('probe (여러 후보)');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const id = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (await chooser).setFiles(writeFolder(work, 160, ['정상', '불량'], false, 100, colourImage));
  await expect(page.getByText(/사진 320장을 가져왔습니다/)).toBeVisible({ timeout: 120_000 });
  await answerNormal(page, '정상');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const t0 = Date.now();
  let last = '';
  for (;;) {
    const p = await api<{ latestSearchId: string | null }>(`/projects/${id}`);
    const j = p.latestSearchId
      ? await api<{ state: string; candidates: { state: string; model?: string; error?: string; progress?: Record<string, unknown> }[] }>(
          `/projects/${id}/jobs/${p.latestSearchId}`,
        )
      : null;
    const server = JSON.stringify(
      j && [j.state, ...j.candidates.map((c) => [c.model, c.state, c.error, c.progress?.stage, c.progress?.epoch, c.progress?.epochs, c.progress?.fraction])],
    );
    const bars = await page
      .locator('#main [role="progressbar"]')
      .evaluateAll((b) => b.map((x) => x.getAttribute('aria-valuenow')).join(','))
      .catch(() => 'x');
    const now = await page.locator('ol.steps > li.now').allInnerTexts().catch(() => []);
    const line = `${server} bars=${bars} now=${now.join('/').replace(/\s+/g, ' ')} ${new URL(page.url()).pathname}`;
    if (line !== last) console.log(`P714 ${Math.round((Date.now() - t0) / 1000)}s ${line}`);
    last = line;
    if (/\/result$/.test(page.url())) break;
    if (Date.now() - t0 > 2_600_000) break;
    await page.waitForTimeout(1000);
  }
});

test('probe R715', async () => {
  test.setTimeout(3_000_000);
  const t0 = Date.now();
  const { id } = await seedDetection('probe 40', 40, 28);
  console.log(`P715 seed ${Math.round((Date.now() - t0) / 1000)}s`);
  const t1 = Date.now();
  await trainFast(id);
  console.log(`P715 train ${Math.round((Date.now() - t1) / 1000)}s`);
});
