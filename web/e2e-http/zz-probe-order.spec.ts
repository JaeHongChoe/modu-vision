// @ts-nocheck
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, detectionImage, fixture, sleep, upload } from './site-helpers';

const say = (...a: unknown[]) => console.log('PROBE', ...a);
const N = Number(process.env.PROBE_N ?? 12);

const coco = (names: string[]) =>
  JSON.stringify({
    images: names.map((file_name, id) => ({ id, file_name, width: 160, height: 96 })),
    categories: [{ id: 1, name: 'scratch' }],
    annotations: names.map((_, id) => ({ id, image_id: id, category_id: 1, bbox: [40, 30, 40, 14] })),
  });

async function preview(page: Page, id: string, dir: string) {
  await page.goto(`/p/${id}/data`);
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: '이름표 가져오기' }).click();
  await page.getByRole('radio', { name: 'COCO', exact: true }).check();
  await page.getByRole('radio', { name: /^확인한 이름표로 가져오기/ }).check();
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 고르기' }).click();
  await (await chooser).setFiles(dir);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  await expect(page.getByRole('group', { name: '미리보기 결과' })).toContainText('아직 등록하지', {
    timeout: 60_000,
  });
}

type Variant = 'asis' | 'hold8' | 'cancelFirst' | 'cancelLast' | 'slowGet' | 'firstCancelLate' | 'throttle';

async function importRun(page: Page, v: Variant) {
  const { id } = await api<{ id: string }>('/projects', { name: 'probe ' + v, task: 'detection' });
  await upload(id, [{ name: 'seed.png', path: 'seed.png', buffer: detectionImage(99, false).buffer }]);
  const work = mkdtempSync(join(tmpdir(), 'coco-'));
  const dir = join(work, 'set');
  mkdirSync(join(dir, 'images'), { recursive: true });
  for (let i = 0; i < 3; i++)
    writeFileSync(join(dir, 'images', `part_${i}.png`), detectionImage(20 + i, true).buffer);
  writeFileSync(join(dir, 'annotations.json'), coco(['part_0.png', 'part_1.png', 'part_2.png']));
  const log: string[] = [];
  const t0 = Date.now();
  const short = (u: string) => u.replace(/^.*\/projects\/[^/]+/, '').replace(/[0-9a-f]{32}/g, 'J');
  const mark = (s: string) => log.push(`${Date.now() - t0}ms ${s}`);
  page.on('request', (r) => {
    if (/jobs\/|apply|reserve/.test(r.url())) mark(`> ${r.method()} ${short(r.url())}`);
  });
  page.on('requestfailed', (r) => {
    if (/jobs\/|apply|reserve/.test(r.url())) mark(`x ${r.method()} ${short(r.url())} ${r.failure()?.errorText}`);
  });
  page.on('response', async (r) => {
    if (!/jobs\/|apply|reserve/.test(r.url())) return;
    const text = await r.text().catch(() => '?');
    const state = /"state":\s*"(\w+)"/.exec(text)?.[1] ?? /"code":\s*"(\w+)"/.exec(text)?.[1] ?? '';
    mark(`< ${r.status()} ${r.request().method()} ${short(r.url())} ${state}`);
  });
  const start = page.getByRole('button', { name: '가져오기', exact: true });
  const cancel = page.getByRole('button', { name: '취소', exact: true });
  let outcome = '';
  try {
    if (v === 'throttle') {
      const cdp = await page.context().newCDPSession(page);
      await cdp.send('Emulation.setCPUThrottlingRate', { rate: 8 });
    }
    await preview(page, id, dir);
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    await page.route('**/imports/reserve', async (route) => { await gate; await route.continue(); }, { times: 1 });
    if (v === 'firstCancelLate')
      await page.route('**/jobs/*/cancel', async (route) => { await sleep(3000); await route.continue(); }, { times: 1 });
    await start.click();
    try { await cancel.click(); } finally { release(); }
    await expect(page.getByText('가져오기를 취소했습니다. 프로젝트에 사진과 이름표를 등록하지 않았습니다.')).toBeVisible();
    mark('first cancelled');
    let saved!: () => void;
    const committed = new Promise<void>((r) => (saved = r));
    const lose = new Promise<void>((r) => (release = r));
    await page.route('**/label-imports/apply', async (route) => {
      const response = await route.fetch();
      mark('apply stored ' + response.status());
      saved();
      await lose;
      await route.abort('connectionreset');
    }, { times: 1 });
    if (v === 'slowGet')
      await page.route(/\/jobs\/[0-9a-f]+$/, async (route) => { await sleep(3000); await route.continue(); }, { times: 1 });
    if (v === 'cancelLast')
      await page.route('**/jobs/*/cancel', async (route) => { await sleep(3000); await route.continue(); }, { times: 1 });
    await start.click();
    await committed;
    if (v === 'hold8') await sleep(8000);
    const answered = v === 'cancelFirst' ? page.waitForResponse('**/jobs/*/cancel') : null;
    try { await cancel.click(); mark('second cancel clicked'); await answered; } finally { release(); }
    const done = page.getByRole('status', { name: '가져오기를 마쳤습니다' });
    await expect(done).toContainText('사진 3장을 확인한 이름표로 가져왔습니다.', { timeout: 5000 });
    await expect(done).toContainText('취소가 늦어 가져오기가 이미 끝났습니다.');
    outcome = 'ok';
  } catch (e) {
    const shown = await page.getByRole('dialog').innerText().catch(() => '(no dialog)');
    outcome = 'FAIL ' + String(e).split('\n')[0] + ' | shown: ' + shown.replace(/\s+/g, ' ').slice(-700);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
  return { outcome, log };
}

for (const v of ['asis', 'throttle', 'hold8', 'cancelFirst', 'cancelLast', 'slowGet', 'firstCancelLate'] as Variant[])
  test(`import ${v}`, async ({ browser }) => {
    test.setTimeout(600_000);
    const n = v === 'asis' || v === 'throttle' ? N : 2;
    let ok = 0;
    for (let i = 0; i < n; i++) {
      const page = await browser.newPage({ baseURL: test.info().project.use.baseURL });
      const r = await importRun(page, v);
      if (r.outcome === 'ok') ok++;
      if (r.outcome !== 'ok' || i === 0) say('import', v, i, r.outcome, '\n    ' + r.log.join('\n    '));
      await page.close();
    }
    say('import', v, `${ok} of ${n} as expected`);
  });

test('upload: stopped before the first part is stored', async ({ page }) => {
  test.setTimeout(300_000);
  type Item = { recipe: string; task: string; state: string; fileName: string; pendingUpload?: { uploadId: string; receivedBytes: number; sizeBytes: number } | null };
  const files = async () => (await api<{ items: Item[] }>('/server/pretrained')).items;
  const item = (await files()).find((i) => i.state === 'missing')!;
  const name = item.task === 'detection' ? '불량 위치 검출용' : '불량 영역 분할용';
  const work = mkdtempSync(join(tmpdir(), 'pre-'));
  const path = join(work, item.fileName);
  writeFileSync(path, randomBytes(36 * 1024 * 1024 + 123));
  const pendingOf = async () => (await files()).find((i) => i.recipe === item.recipe)?.pendingUpload;
  const card = page.locator('.pretrained-card', { hasText: `${name} ·` });
  for (const mode of ['free', 'free', 'free', 'free', 'free', 'free', 'holdFirst', 'holdSecond'] as const) {
    await page.goto('/admin/pretrained');
    const block = card.locator('.upload-block');
    let n = 0;
    const t0 = Date.now();
    const times: string[] = [];
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    let entered!: () => void;
    const reached = new Promise<void>((r) => (entered = r));
    await page.route('**/server/pretrained/uploads/*', async (route) => {
      if (route.request().method() !== 'PUT') return route.fallback();
      n++;
      const mine = n;
      times.push(`part ${mine} sent ${Date.now() - t0}ms`);
      if ((mode === 'holdFirst' && mine === 1) || (mode === 'holdSecond' && mine === 2)) {
        entered();
        await gate;
      }
      await route.continue().catch(() => undefined);
    });
    page.on('response', (r) => {
      if (r.request().method() === 'PUT' && r.url().includes('/pretrained/uploads/')) times.push(`part stored ${Date.now() - t0}ms`);
    });
    await block.getByLabel(`${name} 사전 학습 파일 선택`).setInputFiles(path);
    if (mode !== 'free') await reached;
    const seen = block.getByText(/받음 \(\d+%\)/);
    await expect(seen).toBeVisible();
    const text = await seen.innerText();
    times.push(`text seen ${Date.now() - t0}ms "${text}"`);
    await block.getByRole('button', { name: '멈춤' }).click();
    await expect(block.getByText(/멈췄습니다/)).toBeVisible();
    release();
    times.push(`stopped ${Date.now() - t0}ms`);
    const pending = await pendingOf();
    say('upload', mode, 'received', pending?.receivedBytes, 'of', pending?.sizeBytes, times.join('; '));
    await sleep(1500);
    say('upload', mode, 'received 1.5 s later', (await pendingOf())?.receivedBytes);
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await page.reload();
    await expect(card).toBeVisible();
    await sleep(500);
    say('upload', mode, 'after reload:', (await card.innerText()).replace(/\s+/g, ' ').slice(-420));
    if (mode === 'holdFirst') {
      await card.locator('.upload-block').getByLabel(`${name} 사전 학습 파일 선택`).setInputFiles(path);
      await expect(card.getByText('파일을 모두 받았습니다.', { exact: false })).toBeVisible({ timeout: 60_000 });
      say('upload holdFirst: sent again to the end, all received');
    }
    const left = await pendingOf();
    if (left) await api(`/server/pretrained/uploads/${left.uploadId}`, undefined, 'DELETE');
  }
  rmSync(work, { recursive: true, force: true });
});

test.only('histogram: the counts walk over the whole range', async ({ page }) => {
  test.setTimeout(600_000);
  const id = (JSON.parse(await fixture('evaluation_charts_fixture')) as { detection: string }).detection;
  type Photo = { photoId: string; name: string; defective: boolean; score: number | null; overflow: number | null };
  let make: (seed: Photo) => Photo[] = (s) => [s];
  await page.route('**/evaluation-charts*', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const p = body.preview;
    p.photos = make(p.photos.find((x: Photo) => x.defective));
    const floor = (t: number) => Math.min(t, Math.max(0.3, t - 0.2));
    for (const s of p.sweep) {
      const c = { total: p.photos.length, good: 0, defects: 0, missed: 0, rejected: 0, review: 0, reviewGood: 0, reviewDefect: 0 };
      for (const x of p.photos as Photo[]) {
        const o = x.score === null || x.score < floor(s.threshold) ? 'pass' : x.score >= s.threshold ? 'fail' : 'review';
        if (x.defective) c.defects++; else c.good++;
        if (x.defective && o === 'pass') c.missed++;
        if (!x.defective && o === 'fail') c.rejected++;
        if (o === 'review') { c.review++; if (x.defective) c.reviewDefect++; else c.reviewGood++; }
      }
      s.opened = c;
    }
    await route.fulfill({ response, json: body });
  });
  await page.setViewportSize({ width: 1280, height: 860 });
  await page.goto(`/p/${id}/result`);
  const font = await page.evaluate(() => {
    const c = document.createElement('canvas').getContext('2d')!;
    c.font = `700 12px ${getComputedStyle(document.body).fontFamily}`;
    const m = c.measureText('합격 10');
    return { asc: m.fontBoundingBoxAscent, desc: m.fontBoundingBoxDescent, digit: c.measureText('10').width };
  });
  say('font 12px bold', JSON.stringify(font));
  let equal = 0, below = 0, over = 0, cases = 0, inkOver = 0;
  for (const width of [1280, 1366, 1920, 700])
    for (const count of [1, 2, 3, 4, 5, 6, 9, 10, 20, 100, 250])
      for (const score of [null, 0.01, 0.15, 0.31, 0.39, 0.4, 0.41, 0.75, 0.79]) {
        if (width !== 1280 && ![1, 3, 10, 100].includes(count)) continue;
        await page.setViewportSize({ width, height: 860 });
        make = (seed) => [
          ...Array.from({ length: count }, (_, i) => ({ ...seed, name: `d${i}.png`, defective: true, score, overflow: null })),
          { ...seed, name: 'g.png', defective: false, score: 0.2, overflow: null },
        ];
        await page.goto(`/p/${id}/result`);
        const chart = page.getByTestId('threshold-preview');
        await expect(chart).toBeVisible();
        await chart.getByRole('slider', { name: '판정 기준' }).press('End');
        const r = await chart.locator('g[data-lane]').first().evaluate((lane) => {
          const labels = [...lane.querySelectorAll('.sh-zone-label')].map((n) => n.getBoundingClientRect());
          const counts = [...lane.querySelectorAll('.sh-missed-mark text')].map((n) => ({ t: n.textContent, r: n.getBoundingClientRect(), v: (n.getAttribute('transform') ?? '').includes('rotate') }));
          const bottom = Math.max(...labels.map((l) => l.bottom));
          return counts.map((c) => ({
            t: c.t, v: c.v, gap: Math.round((c.r.top - bottom) * 100) / 100,
            crosses: labels.some((l) => l.left < c.r.right && c.r.left < l.right && c.r.top < l.bottom),
            besides: labels.some((l) => l.left < c.r.right && c.r.left < l.right),
          }));
        });
        for (const c of r) {
          cases++;
          if (c.gap === 0) equal++;
          else if (c.gap > 0) below++;
          else over++;
          if (c.crosses) inkOver++;
          if (width === 1280 || c.gap < 0) say('hist', width, `count ${count} score ${score}`, JSON.stringify(c));
        }
        if (process.env.MV_CAPTURE_DIR && width === 1280 && (score === 0.15 || score === 0.31) && [3, 10, 100].includes(count))
          await chart.locator('.score-histogram').screenshot({ path: join(process.env.MV_CAPTURE_DIR, `hist-${count}-${score}.png`) });
      }
  say('hist total', cases, 'touching exactly', equal, 'lower', below, 'higher than the label bottom', over, 'boxes crossing', inkOver);
});
