// @ts-nocheck
import { expect, test as shared } from '@playwright/test';
import { test as direct } from 'playwright/test';
import { createServer } from 'node:http';
const ROUNDS = 400;
for (const [name, test] of [['as every spec imports it', shared], ['straight from the tool', direct]])
  test(`route withdrawn under a request: ${name}`, async ({ page }) => {
    test.setTimeout(900_000);
    const arrived = new Set<string>();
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
      for (let i = 0; i < ROUNDS; i++) {
        await page.route('**/apply*', async (route) => { await route.fetch(); await route.abort('connectionreset'); }, { times: 1 });
        const ok = await page.evaluate(async (n) => {
          await fetch(`/apply?${n}`, { method: 'POST' }).catch(() => undefined);
          return fetch(`/next?${n}`, { signal: AbortSignal.timeout(1500) }).then(() => true, () => false);
        }, i);
        if (!ok) { lost++; if (!arrived.has(`/next?${i}`)) neverLeft++; }
      }
    } finally { server.closeAllConnections(); server.close(); }
    console.log('PROBE race |', name, '| rounds', ROUNDS, '| lost', lost, '| never reached the server', neverLeft);
    expect(arrived.size).toBeGreaterThan(0);
  });
