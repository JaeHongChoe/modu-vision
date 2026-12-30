import { expect, test } from '@playwright/test';
import { cpus, availableParallelism } from 'node:os';
import { randomBytes } from 'node:crypto';
import { colourImage, partImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';

/** Temporary measurement for R769: what the five picture sets and the coloured one give on this machine. Always red: it reports. */
test('sets', async ({ page }) => {
  test.setTimeout(3_000_000);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const said: string[] = [`${cpus()[0]?.model} x${availableParallelism()}`];
  const measure = async (name: string, folders: [string, string, number, (i: number) => Buffer][]) => {
    const created = await send(page, '/projects', 'POST', {
      name: 'sets ' + randomBytes(3).toString('hex'),
      task: 'classification',
    });
    const id: string = created.value.id;
    for (const [prefix, label, n, make] of folders)
      await importPhotos(
        page,
        id,
        Array.from({ length: n }, (_, i) => ({ name: `${prefix}-${i}.png`, data: make(i) })),
        label,
      );
    expect((await saveGoodLabel(page, '/projects/' + id, '정상')).status).toBe(200);
    const began = Date.now();
    const model = await train(page, id, { speed: 'fast' });
    const r = (await send(page, `/projects/${id}/models/${model}/results`)).value;
    const wrong = r.mistakes.filter((m: { truth?: string }) => m.truth === '불량');
    said.push(
      `${name}: missed ${wrong.length} of ${r.evaluationFacts.defects} (doubt ${wrong.filter((m: { name?: string }) => m.name?.startsWith('doubt')).length}), false ${r.mistakes.length - wrong.length}, first ${JSON.stringify(r.mistakes.slice(0, 3).map((m: { name?: string; confidence?: number }) => [m.name, m.confidence]))}, ${Math.round((Date.now() - began) / 1000)} s`,
    );
  };
  for (const set of [7, 7, 6, 9, 5, 8])
    await measure(`set ${set}`, [
      ['good', '정상', set === 7 ? 160 : 120, (i) => partImage(set * 10_000 + 5000 + i, false)],
      ['bad', '불량', 60, (i) => partImage(set * 10_000 + 6000 + i, true)],
      ['doubt', '불량', 40, (i) => partImage(set * 10_000 + 7000 + i, false)],
    ]);
  for (const base of [0, 1000, 2000])
    await measure(`colour ${base}`, [
      ['good', '정상', 160, (i) => colourImage(base + i, false)],
      ['bad', '불량', 120, (i) => colourImage(base + 200 + i, true)],
      ['doubt', '불량', 40, (i) => colourImage(base + 400 + i, false)],
    ]);
  throw new Error(said.join('\n'));
});
