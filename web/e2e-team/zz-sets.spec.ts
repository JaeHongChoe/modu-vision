import { expect, test } from '@playwright/test';
import { cpus } from 'node:os';
import { randomBytes } from 'node:crypto';
import { colourImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';

/** Temporary measurement for R769. Always red: it reports. */
test('sets', async ({ page }) => {
  test.setTimeout(3_000_000);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const said: string[] = [String(cpus()[0]?.model)];
  const measure = async (name: string, good: number, bad: number, doubt: number) => {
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
    const began = Date.now();
    const model = await train(page, id, { speed: 'fast' });
    const took = Math.round((Date.now() - began) / 1000);
    const r = (await send(page, `/projects/${id}/models/${model}/results`)).value;
    type M = { truth?: string; name?: string; confidence?: number };
    const wrong = r.mistakes.filter((m: M) => m.truth === '불량');
    const sure = r.mistakes.map((m: M) => m.confidence ?? 0).sort();
    const curve = (await send(page, `/projects/${id}/trainings/${model}/curves`)).value;
    const rounds = (curve?.epochs ?? curve?.points ?? [])
      .filter((_: unknown, i: number) => i % 5 === 4)
      .map((e: object) => Object.values(e).map((v) => (typeof v === 'number' ? +v.toFixed(3) : v)));
    said.push(
      `${name}: missed ${wrong.length} of ${r.evaluationFacts?.defects} (doubt ${wrong.filter((m: M) => m.name?.startsWith('doubt')).length}), false ${r.mistakes.length - wrong.length}, sure ${sure[0]}..${sure.at(-1)}, ${took} s ${JSON.stringify(rounds).slice(0, 260)}`,
    );
  };
  for (let i = 0; i < 6; i++) await measure('A160-120-40', 160, 120, 40);
  for (let i = 0; i < 6; i++) await measure('B320-280-40', 320, 280, 40);
  for (let i = 0; i < 3; i++) await measure('C160-160-0', 160, 160, 0);
  throw new Error(said.join('\n'));
});
