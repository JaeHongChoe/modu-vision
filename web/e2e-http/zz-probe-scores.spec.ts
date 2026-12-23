// @ts-nocheck
import { expect, test, type Page } from '@playwright/test';
import { api, barImage, fixture, until, upload } from './site-helpers';

const say = (...a: unknown[]) => console.log('PROBE', ...a);
type Photo = { photoId: string; name: string; defective: boolean; score: number | null; overflow: number | null };

async function gaps(page: Page) {
  const chart = page.getByTestId('threshold-preview');
  await expect(chart).toBeVisible();
  await chart.getByRole('slider', { name: '판정 기준' }).press('End');
  const lane = chart.locator('g[data-lane]').first();
  const bottom = await lane
    .locator('.sh-zone-label')
    .evaluateAll((n) => Math.max(...n.map((x) => x.getBoundingClientRect().bottom)));
  const out: { n: string; byTheTest: number; withoutHalo: number; ink?: number }[] = [];
  for (const c of await lane.locator('.sh-missed-mark text').all()) {
    const rect = await c.evaluate((e) => e.getBoundingClientRect().top);
    out.push({
      n: (await c.textContent())!,
      byTheTest: Math.round(((await c.boundingBox())!.y - bottom) * 100) / 100,
      withoutHalo: Math.round((rect - bottom) * 100) / 100,
    });
  }
  return out;
}

test('walk with the measure of the test', async ({ page }) => {
  test.setTimeout(600_000);
  const id = (JSON.parse(await fixture('evaluation_charts_fixture')) as { detection: string }).detection;
  let make: (seed: Photo) => Photo[] = (s) => [s];
  await page.route('**/evaluation-charts*', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const p = body.preview;
    p.photos = make(p.photos.find((x: Photo) => x.defective));
    await route.fulfill({ response, json: body });
  });
  await page.setViewportSize({ width: 1280, height: 860 });
  const touching: string[] = [];
  let cases = 0;
  for (const count of [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 20, 100, 250])
    for (const score of [null, 0.01, 0.39, 0.4, 0.41, 0.79]) {
      make = (seed) => Array.from({ length: count }, (_, i) => ({ ...seed, name: `d${i}.png`, defective: true, score, overflow: null }));
      await page.goto(`/p/${id}/result`);
      const [g] = await gaps(page);
      cases++;
      if (!(g!.byTheTest > 0)) touching.push(`${count}@${score}`);
      if (score === 0.4) say('walk', count, JSON.stringify(g));
    }
  say('walk: the expression of the spec is false in', touching.length, 'of', cases, touching.join(' '));
});

for (let round = 0; round < 4; round++)
  test(`trained scores ${round}`, async ({ page }) => {
    test.setTimeout(1_200_000);
    const { id } = await api<{ id: string }>('/projects', { name: 'probe 회전 ' + round, task: 'detection' });
    await api(`/projects/${id}/labels`, { name: '긁힘' });
    const items = Array.from({ length: 40 }, (_, i) => ({ name: `bar-${String(i).padStart(2, '0')}.png`, ...barImage(i) }));
    await upload(id, items.map((it) => ({ name: it.name, buffer: it.buffer })));
    const photos = (await api<{ items: { id: string; name: string; revision: number }[] }>(`/projects/${id}/photos?limit=500`)).items.sort((a, b) => a.name.localeCompare(b.name));
    for (const [i, p] of photos.entries())
      await api(`/projects/${id}/photos/${p.id}/annotation`, {
        revision: p.revision, reviewed: true,
        boxes: [{ id: `b${i}`, cls: '긁힘', rotated: items[i]!.rotated, ...items[i]!.envelope }],
      }, 'PUT');
    const t0 = Date.now();
    const job = await api<{ id: string }>(`/projects/${id}/training`, {
      confirmations: ['pretrained_required'], advanced: { model: 'oriented_yolox_tiny', epochs: 40 },
    });
    const done = await until('학습', () => api<{ state: string; error?: string }>(`/projects/${id}/jobs/${job.id}`), (j) => ['done', 'failed', 'stopped'].includes(j.state), 1_000_000);
    expect(done.state, done.error).toBe('done');
    const model = (await api<{ latestModelId: string }>(`/projects/${id}`)).latestModelId;
    const p = (await api<{ preview: { photos: Photo[] } }>(`/projects/${id}/models/${model}/evaluation-charts`)).preview;
    const rows = p.photos.map((x) => ({ n: x.name.slice(4, 6), s: x.score })).sort((a, b) => a.n.localeCompare(b.n));
    await page.goto(`/p/${id}/result`);
    say('trained', round, Math.round((Date.now() - t0) / 1000) + 's', 'photos', rows.map((r) => r.n).join(','), 'scores', rows.map((r) => r.s).join(','));
    say('trained', round, 'counts', JSON.stringify(await gaps(page)));
  });
