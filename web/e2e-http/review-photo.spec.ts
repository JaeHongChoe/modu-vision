import { expect, test, type Page } from '@playwright/test';
import { api, fixture } from './site-helpers';

type Run = { project: string; run: string };

async function open(page: Page, { project, run }: Run, index: number) {
  await page.goto(`/p/${project}/operate/inspect/${run}`);
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page
    .locator('table.run-table tbody tr')
    .filter({ hasText: `sample-${index}.png` })
    .getByRole('button')
    .first()
    .click();
  await page.waitForFunction(() => document.querySelector('.review[data-confirm-photo]'));
}

async function recorded({ project, run }: Run, index: number, decision: string) {
  type Action = {
    decision: string;
    seen: { reasons: string[]; originalNotSeen: string | null; betweenPressesMs: number | null };
  };
  const last = async () => {
    const { items } = await api<{ items: { decisionId: string; overrideHistory: Action[] }[] }>(
      `/projects/${project}/decisions?limit=100`,
    );
    return items.find((row) => row.decisionId === `${run}-${index + 1}`)?.overrideHistory.at(-1);
  };
  await expect.poll(async () => (await last())?.decision).toBe(decision);
  return (await last())!.seen;
}

test.describe('고해상도 화면', () => {
  test.use({ deviceScaleFactor: 2 });
  test('맞춤에서 필요한 원본 조각을 기다리는 동안 첫 합격과 확정 기록', async ({ page }) => {
    const run = JSON.parse(await fixture('review_photo_fixture')) as Run;
    await page.setViewportSize({ width: 1920, height: 1080 });
    // 4초: 느린 기기에서도 두 번째 누름까지 원본이 오지 않는다 (1초이면 그 사이에 도착할 때가 있다)
    for (const [i, delay] of [100, 300, 4000, Infinity].entries()) {
      const tile = new RegExp(`/photos/${i + 1}/view/0/1/0[.]jpg`);
      let started!: (at: number) => void;
      const base = new Promise<number>((done) => (started = done));
      let release!: () => void;
      const hold = new Promise<void>((done) => (release = done));
      page.on('requestfinished', (request) => {
        if (request.url().includes('/photos/' + (i + 1) + '/view/base.jpg')) started(Date.now());
      });
      let requested = false;
      await page.route(tile, async (route) => {
        requested = true;
        const response = await route.fetch();
        const start = await base;
        if (isFinite(delay))
          await new Promise((done) => setTimeout(done, Math.max(0, delay - (Date.now() - start))));
        else await hold;
        console.log('delivery', delay, Date.now() - start);
        await route.fulfill({ response });
      });
      await open(page, run, i);
      const start = await base;
      const loading =
        (await page.locator('.review .zs').getAttribute('data-original-not-seen')) === 'loading';
      console.log(
        'first',
        delay,
        Date.now() - start,
        await page.locator('.zs-viewport').getAttribute('data-zoom'),
      );
      await page.keyboard.press('p');
      expect(requested).toBe(true);
      if (loading) {
        await expect(page.locator('.decide-armed')).toContainText('원본을 받는 중입니다');
        await page.waitForFunction(() => document.querySelector('.review[data-confirm-photo]'));
        await page.keyboard.press('Enter');
      }
      const seen = await recorded(run, i, 'OK');
      console.log('tile delay', delay, loading, seen.originalNotSeen, seen.betweenPressesMs);
      expect(seen.originalNotSeen).toBe(loading && delay >= 1000 ? 'loading' : null);
      expect(seen.reasons).toEqual(loading && delay >= 1000 ? ['original'] : []);
      if (delay <= 300) expect(loading).toBe(false);
      if (delay >= 1000) expect(loading).toBe(true);
      release();
      await page.unrouteAll({ behavior: 'wait' });
    }
  });
});

test('다음 사진은 미리 받은 주소 그대로 보여 준다', async ({ page }) => {
  const run = JSON.parse(await fixture('review_photo_fixture')) as Run;
  const asked = new Map<string, Set<string>>();
  page.on('request', (request) => {
    const { pathname, searchParams } = new URL(request.url());
    const photo = /\/photos\/(\d+)\/view\/base[.]jpg$/.exec(pathname)?.[1];
    if (photo && searchParams.get('overlay') !== 'true')
      asked.set(photo, (asked.get(photo) ?? new Set()).add(searchParams.get('content') ?? ''));
  });
  await open(page, run, 0);
  // 보고 있는 사진 뒤의 두 장을 미리 받는다
  await expect.poll(() => asked.size).toBeGreaterThanOrEqual(3);
  const name = page.locator('.review-side .name');
  for (const next of ['sample-1.png', 'sample-2.png']) {
    await page.locator('.review .zs-viewport').focus();
    await page.keyboard.press(']');
    await expect(name).toHaveText(next);
    await page.waitForFunction(() => document.querySelector('.review[data-confirm-photo]'));
  }
  // 주소가 다르면 같은 사진을 두 번 받는다
  for (const [photo, contents] of asked)
    expect([...contents], `사진 ${photo}`).toEqual([expect.stringMatching(/^[0-9a-f]{64}$/)]);
});

async function capture(page: Page, name: string) {
  if (!process.env.SB_SHOTS) return;
  await page.waitForTimeout(350);
  await page.screenshot({
    path: `${process.env.SB_SHOTS}/${name}-${page.viewportSize()!.width}.png`,
  });
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  for (const kind of ['anomaly', 'segmentation', 'patch']) {
    test(`${kind} ${width} 사진은 테두리만 보이고 합격 전 색을 걷으며 불합격은 한 번에 기록한다`, async ({
      page,
    }) => {
      const run = JSON.parse(await fixture('review_photo_fixture', kind)) as Run;
      await page.setViewportSize({ width, height });
      await open(page, run, 0);
      const review = page.locator('.review');
      const pass = review.locator('.decide-btn.pass');
      const lines = review.locator('.zs-outlines');
      const paint = review.getByRole('checkbox', { name: '기준 이상 영역에 색 표시' });
      const color = review.locator('.zs-paint').first();
      const name = review.locator('.review-side .name');
      await expect(lines).toBeVisible();
      await expect(paint).not.toBeChecked();
      await expect(color).toHaveCount(0);
      await capture(page, kind);
      const place = await pass.boundingBox();
      await paint.check();
      await expect(color).toBeVisible();
      await review.locator('.zs-viewport').focus();
      await page.keyboard.press('o');
      await expect(lines).toHaveCount(0);
      await expect(color).toHaveCount(0);
      await page.keyboard.press('o');
      await expect(lines).toBeVisible();
      await expect(color).toBeVisible();
      expect(await pass.boundingBox()).toEqual(place);
      await page.keyboard.press('Shift+0');
      await expect(review.locator('.zs-tile.ready').first()).toBeVisible();
      await expect(review.locator('.zs')).toHaveAttribute('data-original-not-seen', '');
      await page.keyboard.press('p');
      await expect(review.locator('.decide-armed')).toContainText('색 표시를 껐습니다');
      await expect(color).toHaveCount(0);
      await expect(pass).toBeDisabled();
      if (kind === 'anomaly') await capture(page, 'notice');
      await expect(pass).toBeEnabled();
      expect(await pass.boundingBox()).toEqual(place);
      await page.keyboard.press('Enter');
      const saved = await recorded(run, 0, 'OK');
      expect(saved.reasons).toEqual(['cover', 'part', 'judgement']);
      expect(saved.betweenPressesMs).toBeGreaterThanOrEqual(400);
      await expect(name).toHaveText('sample-1.png');
      await expect(paint).not.toBeChecked();
      await expect(pass).toBeEnabled();
      if (kind === 'anomaly') {
        await page.route(/\/photos\/2\/view\/base.jpg.*overlay=true/, (route) => route.abort(), {
          times: 1,
        });
      }
      await paint.check();
      if (kind === 'anomaly') {
        await expect(review.getByText(/색 표시를 불러오지 못했습니다/)).toBeVisible();
        await capture(page, 'error');
        await paint.uncheck();
        await paint.check();
      }
      await expect(color).toBeVisible();
      await page.keyboard.press('f');
      await recorded(run, 1, 'NG');
      await expect(name).toHaveText('sample-2.png');
      await expect(paint).not.toBeChecked();
      await expect(pass).toBeEnabled();
      await paint.check();
      await review.locator('.zs-viewport').focus();
      await page.route(/\/view\/0\/1\/0\.jpg/, () => {});
      await page.keyboard.press('Shift+0');
      await expect(review.locator('.zs')).toHaveAttribute('data-original-not-seen', 'loading');
      await page.keyboard.press('p');
      const notice = review.locator('.decide-armed');
      await expect(notice).toContainText('원본을 받는 중입니다');
      await expect(notice).toContainText('색 표시를 껐습니다');
      await expect(notice).toContainText('사진의 일부만');
      await expect(pass).toBeEnabled();
      await page.keyboard.press('Enter');
      expect((await recorded(run, 2, 'OK')).originalNotSeen).toBe('loading');
      await expect(name).toHaveText('sample-3.png');
      await expect(review.getByRole('checkbox', { name: '기준 이상 영역 없음' })).toBeDisabled();
      await expect(color).toHaveCount(0);
      if (kind === 'anomaly') await capture(page, 'empty');
    });
  }

for (const kind of ['anomaly', 'segmentation', 'patch'])
  test(`${kind} 원본 크기를 받지 못해도 찾은 곳의 테두리가 사진에 있다`, async ({ page }) => {
    const run = JSON.parse(await fixture('review_photo_fixture', kind)) as Run;
    await page.route(/\/photos\/\d+\/view$/, (route) => route.fulfill({ status: 503, body: '{}' }));
    await open(page, run, 0);
    const review = page.locator('.review');
    const photo = review.locator('.review-image img.zs-photo').first();
    const lines = review.getByRole('checkbox', { name: '찾은 영역 표시(테두리)' });
    await expect(review.locator('.zs')).toHaveAttribute('data-original-not-seen', 'size-unknown');
    await expect(lines).toBeChecked();
    // 찾은 곳(1092, 516부터 120×120)의 왼쪽 테두리와 한가운데의 색. 사진은 긴 변 2,048로 줄어 온다.
    const colours = () =>
      photo.evaluate((img: HTMLImageElement) => {
        const canvas = document.createElement('canvas');
        canvas.width = img.naturalWidth;
        canvas.height = img.naturalHeight;
        const context = canvas.getContext('2d')!;
        context.drawImage(img, 0, 0);
        const at = (x: number, y: number) => {
          const scale = img.naturalWidth / 2304;
          const [red, green] = context.getImageData(x * scale, y * scale, 1, 1).data;
          return red! - green!;
        };
        return { edge: at(1093, 600), inside: at(1180, 600) };
      });
    await expect.poll(async () => (await colours()).edge).toBeGreaterThan(120);
    expect(Math.abs((await colours()).inside)).toBeLessThan(30);
    await lines.uncheck();
    await expect.poll(async () => Math.abs((await colours()).edge)).toBeLessThan(30);
    await lines.check();
    await expect.poll(async () => (await colours()).edge).toBeGreaterThan(120);
    await page.waitForFunction(() => document.querySelector('.review[data-confirm-photo]'));
    await page.keyboard.press('p');
    await expect(review.locator('.decide-armed')).toContainText('원본을 보지 못했습니다');
    await page.unrouteAll({ behavior: 'wait' });
  });
