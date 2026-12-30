import { expect, test } from '@playwright/test';
import { cpus } from 'node:os';
import { randomBytes } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { colourImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';

/** Temporary measurement for R769. Always red: it reports. */
test('sets', async ({ page }) => {
  test.setTimeout(3_000_000);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const said: string[] = [String(cpus()[0]?.model)];
  const measure = async (name: string, good: number, bad: number, doubt: number, moved: number) => {
    const created = await send(page, '/projects', 'POST', {
      name: 'sets ' + randomBytes(3).toString('hex'),
      task: 'classification',
    });
    const id: string = created.value.id;
    for (const [prefix, label, n, seed, red] of [
      ['good', '정상', good, 0, false],
      ['bad', '불량', bad, 1000, true],
      ['doubt', '불량', doubt, 2000, false],
    ] as const)
      if (n)
        await importPhotos(
          page,
          id,
          Array.from({ length: n }, (_, i) => ({
            name: `${prefix}-${i}.png`,
            data: colourImage(seed + i, red),
          })),
          label,
        );
    expect((await saveGoodLabel(page, '/projects/' + id, '정상')).status).toBe(200);
    const held = (await send(page, `/projects/${id}/photos?label=정상&split=test&limit=${moved}`)).value
      .items as { id: string; revision: number }[];
    const answer = await send(page, `/projects/${id}/photos/move`, 'POST', {
      ids: held.map((p) => p.id),
      label: '불량',
      revisions: Object.fromEntries(held.map((p) => [p.id, p.revision])),
    });
    expect(answer.status, JSON.stringify(answer.value)).toBe(200);
    const sides = answer.value.items.map((p: { split: string }) => p.split);
    expect(sides).toEqual(Array(moved).fill('test'));
    const began = Date.now();
    const model = await train(page, id, { speed: 'fast' });
    const took = Math.round((Date.now() - began) / 1000);
    const got = await send(page, `/projects/${id}/models/${model}/results`);
    const r = got.value;
    if (!r?.mistakes) {
      const jobs = (await send(page, `/projects/${id}`)).value;
      throw new Error(
        `${name} ${got.status} ${JSON.stringify(r).slice(0, 1500)} MODEL ${model} ${JSON.stringify(jobs).slice(0, 1500)} ${said.join(' | ')}`,
      );
    }
    type M = { truth?: string; name?: string; photoId?: string; confidence?: number };
    said.length === 1 && said.push(JSON.stringify(r.mistakes[0]));
    const wrong = r.mistakes.filter((m: M) => m.truth === '불량');
    const sure = r.mistakes.map((m: M) => m.confidence ?? 0).sort();
    const found = (readdirSync(process.env.MV_TEAM_DATA!, { recursive: true }) as string[]).filter((f) =>
      f.endsWith(join(model, 'model_meta.json')),
    );
    const folder = join(process.env.MV_TEAM_DATA!, found[0] ?? '', '..');
    const json = (file: string) => JSON.parse(readFileSync(join(folder, file), 'utf8'));
    const meta = json('model_meta.json');
    const recipe = json('getitune-input.json');
    const facts = [meta.checkpoint_selection, meta.epochsRun, meta.validation_metrics, meta.trainingOptions?.seed, meta.trainingOptions?.startNumber, recipe.normal_classes, meta.classes];
    said.push(
      `${name}: missed ${wrong.length} of ${r.evaluationFacts?.defects} (doubt ${wrong.filter((m: M) => held.some((p) => JSON.stringify(m).includes(p.id))).length}), false ${r.mistakes.length - wrong.length}, sure ${sure[0]}..${sure.at(-1)}, ${took} s kept ${JSON.stringify(facts)}`,
    );
  };
  for (let i = 0; i < 34; i++) await measure('S160-160+8', 160, 160, 0, 8);
  throw new Error(said.join('\n'));
});
