// @ts-nocheck
import { expect, test as now } from '@playwright/test';
import { test as before } from './zz-old-shared';
import { test as direct } from 'playwright/test';
import { createServer } from 'node:http';
const ROUNDS = 400;
for (const [name, test] of [['with the change', now], ['without the change', before], ['without the shared line', direct]])
  for (const form of ['one request at the moment', 'requests back to back'])
    test(`unrouteAll under a request: ${name}, ${form}`, async ({ page }) => {
      test.setTimeout(900_000);
      const arrived = new Set<string>();
      const server = createServer((req, res) => {
        if (req.url!.startsWith('/next')) arrived.add(req.url!);
        res.setHeader('Content-Type', req.url === '/' ? 'text/html' : 'application/json');
        res.end(req.url === '/' ? '<p>probe' : '{}');
      });
      await new Promise<void>((r) => server.listen(0, '127.0.0.1', r));
      const at = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
      let lost = 0, neverLeft = 0, sent = 0;
      try {
        await page.goto(at + '/');
        await page.evaluate(() => {
          window.ask = (n) => fetch(`/next?${n}`, { signal: AbortSignal.timeout(1500) }).then(() => null, () => n);
        });
        for (let i = 0; i < ROUNDS; i++) {
          await page.route('**/blocked*', (route) => route.abort());
          const asking = page.evaluate(async ([i, chain]) => {
            const out = [];
            if (!chain) return { sent: 1, lost: [await window.ask(`${i}`)].filter(Boolean) };
            window.stop = false; let k = 0;
            const end = performance.now() + 3000;
            while (!window.stop && performance.now() < end) { const bad = await window.ask(`${i}-${k++}`); if (bad) { out.push(bad); break; } }
            return { sent: k, lost: out };
          }, [i, form !== 'one request at the moment']);
          if (form !== 'one request at the moment') await new Promise((r) => setTimeout(r, i % 7));
          await page.unrouteAll({ behavior: 'wait' });
          if (form !== 'one request at the moment') await page.evaluate(() => { window.stop = true; });
          const r = await asking;
          sent += r.sent; if (r.lost.length) lost++;
          for (const n of r.lost) if (!arrived.has(`/next?${n}`)) neverLeft++;
        }
      } finally { server.closeAllConnections(); server.close(); }
      console.log('PROBE unrouteAll |', name, '|', form, '| rounds', ROUNDS, '| requests', sent, '| rounds with a lost one', lost, '| never reached the server', neverLeft);
      expect(arrived.size).toBeGreaterThan(0);
    });
