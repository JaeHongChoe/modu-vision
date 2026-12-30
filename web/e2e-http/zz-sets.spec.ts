import { expect, test } from '@playwright/test';
import { readdirSync, readFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { colourImage } from './images';
import { api, call, trainFast, upload } from './site-helpers';

/* Temporary measurement for R769. Always red: it reports. */
/* eslint-disable @typescript-eslint/no-explicit-any */
function metaOf(model: string): any {
  for (const top of readdirSync(tmpdir())) {
    const projects = join(tmpdir(), top, 'projects');
    if (!existsSync(projects)) continue;
    for (const p of readdirSync(projects)) {
      const file = join(projects, p, 'models', model, 'model_meta.json');
      if (existsSync(file)) return JSON.parse(readFileSync(file, 'utf8'));
    }
  }
  return {};
}
test('sets', async () => {
  test.setTimeout(3_000_000);
  const said: string[] = [];
  const measure = async (name: string, good: number, bad: number, doubt: number, moved: number) => {
    const { id } = await api<{ id: string }>('/projects', { name, task: 'classification', variant: 'goodbad' });
    const base = `/projects/${id}`;
    const images = (prefix: string, folder: string, n: number, seed: number, defect: boolean) =>
      Array.from({ length: n }, (_, i) => ({
        name: `${prefix}-${i}.png`, path: `${folder}/${prefix}-${i}.png`, buffer: colourImage(seed + i, defect),
      }));
    await upload(id, [
      ...images('good', '정상', good, 0, false), ...images('bad', '불량', bad, 1000, true),
      ...images('doubt', '불량', doubt, 2000, false),
    ]);
    const saved = await call(base, { method: 'PATCH', json: { normalLabel: '정상' },
      headers: { 'If-Match': (await call(base)).headers.get('etag')! } });
    expect(saved.status).toBe(200);
    if (moved) {
      const { items } = await api<any>(`${base}/photos?label=${encodeURIComponent('정상')}&split=test&limit=${moved}`);
      const gone = await api<any>(`${base}/photos/move`, { ids: items.map((p: any) => p.id), label: '불량',
        revisions: Object.fromEntries(items.map((p: any) => [p.id, p.revision])) });
      expect(gone.items.map((p: any) => p.split)).toEqual(Array(moved).fill('test'));
    }
    const began = Date.now();
    const model = await trainFast(id);
    const r = await api<any>(`${base}/models/${model}/results`);
    const wrong = r.mistakes.filter((m: any) => m.truth === '불량').length;
    const meta = metaOf(model);
    said.push(`${name}: missed ${wrong} of ${r.evaluationFacts?.defects}, false ${r.mistakes.length - wrong}, ${Math.round((Date.now() - began) / 1000)} s, ${meta.engine} ${meta.recipe} ${JSON.stringify([meta.checkpoint_selection, meta.epochsRun])}`);
  };
  try {
    for (let i = 0; i < 6; i++) await measure('OLD160-120-40', 160, 120, 40, 0);
    for (let i = 0; i < 8; i++) await measure('NEW160-152+8', 160, 152, 0, 8);
    for (let i = 0; i < 4; i++) await measure('NEW320-280+8', 320, 280, 0, 8);
  } finally {
    throw new Error(said.join('\n'));
  }
});
