// @ts-nocheck
import { expect, test } from '@playwright/test';
import { createServer } from 'node:http';

const ROUNDS = 400;
for (const variant of ['times1', 'plain', 'times1 with a second standing route'])
  test(`route withdrawn under a request: ${variant}`, async ({ page }) => {
    test.setTimeout(600_000);
    let arrived = new Set<string>();
    const server = createServer((req, res) => {
      if (req.url!.startsWith('/next')) arrived.add(req.url!);
      res.setHeader('Content-Type', req.url === '/' ? 'text/html' : 'application/json');
      res.end(req.url === '/' ? '<p>probe' : '{}');
    });
    await new Promise<void>((r) => server.listen(0, '127.0.0.1', r));
    const at = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
    let lost = 0, neverLeft = 0;
    try {
      await page.goto(at + '/');
      if (variant.includes('standing')) await page.route('**/nothing-asks-for-this', (r) => r.abort());
      for (let i = 0; i < ROUNDS; i++) {
        const handler = async (route: any) => { await route.fetch(); await route.abort('connectionreset'); };
        if (variant === 'plain') { if (i === 0) await page.route('**/apply*', handler); }
        else await page.route('**/apply*', handler, { times: 1 });
        const ok = await page.evaluate(async (n) => {
          const get = () => fetch(`/next?${n}`, { signal: AbortSignal.timeout(1500) }).then(() => true, () => false);
          await fetch(`/apply?${n}`, { method: 'POST' }).catch(() => undefined);
          return await get();
        }, i);
        if (!ok) { lost++; if (!arrived.has(`/next?${i}`)) neverLeft++; }
      }
    } finally {
      server.closeAllConnections(); server.close();
    }
    console.log('PROBE race', variant, '| rounds', ROUNDS, '| request after the abort without an answer', lost, '| of these never reached the server', neverLeft);
    expect(ROUNDS).toBeGreaterThan(0);
  });
