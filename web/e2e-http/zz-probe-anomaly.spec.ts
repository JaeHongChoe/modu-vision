// @ts-nocheck
import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { api, detectionImage, upload } from './site-helpers';

const say = (...a: unknown[]) => console.log('PROBE', ...a);
test('anomaly start with an interpreter that lacks the engine', async ({ page }) => {
  test.setTimeout(300_000);
  const python = process.env.MODU_ANOMALY_PYTHON;
  let has = 'no interpreter named';
  if (python)
    try {
      execFileSync(python, ['-c', 'import anomalib'], { stdio: 'pipe' });
      has = 'anomalib imports';
    } catch (e) {
      has = String((e as { stderr?: Buffer }).stderr ?? e).trim().split('\n').at(-1)!;
    }
  say('anomaly interpreter:', has, '| weights named:', !!process.env.MODU_ANOMALY_WEIGHTS);
  const { id } = await api<{ id: string }>('/projects', { name: 'probe 양품', task: 'anomaly' });
  await upload(id, Array.from({ length: 30 }, (_, i) => ({ name: `g${i}.png`, path: `good/g${i}.png`, buffer: detectionImage(i, false).buffer })));
  await page.goto(`/p/${id}/train`);
  const start = page.getByRole('button', { name: '학습 시작', exact: true });
  await expect(start).toBeVisible();
  for (const box of await page.getByRole('checkbox').all()) if (await box.isVisible()) await box.check().catch(() => {});
  say('anomaly start enabled', await start.isEnabled());
  await start.click({ timeout: 5000 }).catch((e) => say('click', String(e).slice(0, 200)));
  const t0 = Date.now();
  let last = '';
  while (Date.now() - t0 < 100_000) {
    const p = await api<{ activeJob?: { state: string }; [k: string]: unknown }>(`/projects/${id}`);
    const text = (await page.locator('main').innerText()).replace(/\s+/g, ' ');
    const jobs = JSON.stringify(await api(`/projects/${id}/jobs`).catch((e) => String(e).slice(0, 150))).slice(0, 900);
    const now = `${JSON.stringify(p.activeJob ?? null).slice(0, 300)} | jobs ${jobs}`;
    if (now !== last) say('anomaly', Math.round((Date.now() - t0) / 1000) + 's', now, '| url', new URL(page.url()).pathname, '| page', text.slice(0, 700));
    last = now;
    if (/"state":"(failed|done)"/.test(jobs)) break;
    await page.waitForTimeout(2000);
  }
  await page.waitForTimeout(3000);
  say('anomaly end', (await page.locator('main').innerText()).replace(/\s+/g, ' ').slice(0, 1500));
});
