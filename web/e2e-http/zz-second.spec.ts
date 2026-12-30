import { test } from '@playwright/test';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { writeSegmentationSet } from './images';
import { api, call, upload } from './site-helpers';

/** Temporary measurement for R771: the requests of the training helper and the answers of the server, in order. Always red: it reports. */
test('second training', async () => {
  test.setTimeout(2_400_000);
  const { id } = await api<{ id: string }>('/projects', { name: 'second', task: 'segmentation' });
  const dir = writeSegmentationSet(join(process.env.MV_E2E_TMP!, 'second-inputs'), 12, 6);
  await upload(id, readdirSync(dir).map((name) => ({ name, buffer: readFileSync(join(dir, name)) })));
  const said: string[] = [];
  const latest = async () => (await api<{ latestModelId: string | null }>(`/projects/${id}`)).latestModelId;
  for (const stop of [false, false, true, false, false, false]) {
    const before = await latest();
    const t = Date.now();
    const job = await api<{ id: string }>(`/projects/${id}/training`, {
      speed: 'fast',
      confirmations: ['pretrained_required'],
    });
    if (stop) await call(`/projects/${id}/jobs/${job.id}/cancel`, { method: 'POST', json: {} });
    let j: { state: string; stage?: string; error?: string } = { state: '' };
    const seen: string[] = [];
    do {
      j = await api(`/projects/${id}/jobs/${job.id}`);
      if (seen.at(-1) !== `${j.state}/${j.stage}`) seen.push(`${j.state}/${j.stage}`);
      if (!['done', 'failed', 'stopped'].includes(j.state)) await new Promise((r) => setTimeout(r, 50));
    } while (!['done', 'failed', 'stopped'].includes(j.state));
    const after = await latest();
    said.push(
      `stop=${stop} new job=${job.id !== before} states=${seen.join('>')} error=${j.error ?? ''} latest is the new job=${after === job.id} latest unchanged=${after === before} ${Math.round((Date.now() - t) / 1000)} s`,
    );
  }
  throw new Error(said.join('\n'));
});
