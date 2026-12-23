import { expect, test, type Page } from '@playwright/test';
import { build } from 'vite';
import { confirmKey } from './confirm';
import { cornersAtEveryScale } from './stage-corners';

// 확정하는 순간 사진 칸이 보여 주는 것: 밝기는 사진마다 원래대로, 막대는 초점을 놓아주고, 알림과 전체 사진 그림은
// 보는 자리를 가리지 않으며, 모든 사진은 맞춤으로 열린다. 화면이 쓰게 될 함수와 값은 시험 화면(stage-bench.tsx)에서,
// 지금 화면이 그대로 받는 것은 실제 한 장씩 확인(가짜 어댑터)에서 본다.

test.describe.configure({ mode: 'parallel' });

let bundle: Promise<{ script: string; css: string }> | null = null;
/** 시험 화면을 실제 부품과 스타일로 묶는다 (작업자마다 한 번) */
function benchBundle() {
  bundle ??= build({
    configFile: false,
    logLevel: 'error',
    define: { 'process.env.NODE_ENV': '"production"' },
    build: {
      write: false,
      lib: { entry: 'e2e/stage-bench.tsx', name: 'StageBench', formats: ['iife'] },
    },
  }).then((made) => {
    const result = Array.isArray(made) ? made[0] : made;
    if (!result || !('output' in result)) throw Error('시험 화면을 준비하지 못했습니다.');
    let script = '';
    let css = '';
    for (const part of result.output) {
      if (part.type === 'chunk') script += part.code;
      else if (part.fileName.endsWith('.css')) css += String(part.source);
    }
    if (!script || !css) throw Error('시험 화면의 코드나 스타일이 없습니다.');
    return { script, css };
  });
  return bundle;
}

const COLORS: Record<string, string> = { a: '#777f88', b: '#9a8f80', c: '#6f8478' };
const picture = (id: string, w: number, h: number) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="100%" height="100%" fill="${COLORS[id]}"/><circle cx="50%" cy="50%" r="20%" fill="#fff" opacity=".3"/></svg>`;

interface Net {
  /** 이 사진의 바탕을 늦게 준다 (ms) */
  delay?: Record<string, number>;
  tiles?: 'ok' | 'fail';
}

async function openBench(page: Page, size = { width: 1366, height: 768 }, net: Net = {}) {
  const { script, css } = await benchBundle();
  await page.setViewportSize(size);
  await page.route('**/stage-bench', (route) =>
    route.fulfill({
      contentType: 'text/html; charset=utf-8',
      body: '<!doctype html><html lang="ko"><body><div id="root"></div></body></html>',
    }),
  );
  await page.route('**/bench/**', async (route) => {
    const url = new URL(route.request().url());
    const id = url.pathname.split('/')[2]!;
    const svg = (w: number, h: number) =>
      route.fulfill({ contentType: 'image/svg+xml', body: picture(id, w, h) });
    if (url.pathname.endsWith('base.svg')) {
      const wait = net.delay?.[id];
      if (wait) await new Promise((done) => setTimeout(done, wait));
      return id === 'c' ? svg(1600, 1200) : svg(2048, 1638);
    }
    if (net.tiles === 'fail') return route.fulfill({ status: 503, body: '' });
    return svg(Number(url.searchParams.get('w')), Number(url.searchParams.get('h')));
  });
  await page.goto('/stage-bench');
  await page.addStyleTag({ content: css });
  await page.addScriptTag({ content: script });
  await drawn(page, 'a');
}

const viewport = (page: Page) => page.locator('.zs-viewport');
const zoomOf = async (page: Page) => Number(await viewport(page).getAttribute('data-zoom'));
const drawn = (page: Page, id: string) =>
  expect
    .poll(() =>
      page
        .locator(`.zs-photo[src*="/${id}/base"]`)
        .evaluate((e: HTMLImageElement) => e.complete && e.naturalWidth > 0)
        .catch(() => false),
    )
    .toBe(true);
const values = (page: Page, scale?: number) =>
  page.evaluate((s) => window.bench.stage.values(s), scale);
const open = async (page: Page, index: number) => {
  await page.evaluate((n) => window.bench.open(n), index);
  await drawn(page, 'abc'[index]!);
};
const filterOf = (page: Page) =>
  page
    .locator('img.zs-photo')
    .first()
    .evaluate((e) => getComputedStyle(e).filter);

type Rect = { left: number; top: number; right: number; bottom: number };
const rect = (page: Page, selector: string) =>
  page
    .locator(selector)
    .first()
    .evaluate((e): Rect => {
      const r = e.getBoundingClientRect();
      return { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
    });
const overlap = (a: Rect, b: Rect) =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

/** 실제 한 장씩 확인을 열고 확정할 수 있는 사진까지 간다 */
async function openReview(page: Page, size = { width: 1366, height: 768 }) {
  await page.setViewportSize(size);
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 20_000 });
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  const heading = page.getByLabel('한 장씩 확인').getByRole('heading');
  await expect(heading).toBeVisible();
  for (let i = 0; i < 6 && !(await reject.isVisible()); i++) {
    const before = await heading.innerText();
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(before);
  }
  await expect(reject).toBeEnabled();
  return heading;
}

test.describe('실제 한 장씩 확인', () => {
  test('한 사진의 밝기 300%는 다음 사진에도, 돌아온 사진에도 없다', async ({ page }) => {
    const heading = await openReview(page);
    const first = await heading.innerText();
    await page.getByRole('button', { name: '밝기·대비' }).click();
    await page.getByRole('slider', { name: '밝기' }).fill('300');
    await expect.poll(() => filterOf(page)).toBe('brightness(3) contrast(1)');
    // 막대에 초점이 있어도 넘기는 키가 바로 듣는다
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(first);
    expect(await filterOf(page)).toBe('none');
    await expect(page.getByRole('slider', { name: '밝기' })).toHaveValue('100');
    await page.keyboard.press('[');
    await expect(heading).toHaveText(first);
    expect(await filterOf(page)).toBe('none');
    await expect(page.getByText(/보기 조정 중/)).toHaveCount(0);
  });

  test('막대를 쓴 바로 뒤에 F를 누르면 불합격으로 확정된다', async ({ page }) => {
    await openReview(page);
    await page.getByRole('button', { name: '밝기·대비' }).click();
    const slider = page.getByRole('slider', { name: '대비' });
    await slider.focus();
    await page.keyboard.press('ArrowRight');
    await expect(slider).toHaveValue('105');
    await expect(slider).toBeFocused();
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText('불합격으로 확정');
  });

  test('확대한 뒤 넘겨도 다음 사진은 맞춤으로 열리고, L이 마지막 배율과 자리로 되돌린다', async ({
    page,
  }) => {
    const heading = await openReview(page);
    const fit = await zoomOf(page);
    for (let i = 0; i < 3; i++) await page.keyboard.press('+');
    await viewport(page).focus();
    for (let i = 0; i < 4; i++) await page.keyboard.press('ArrowRight');
    const used = await zoomOf(page);
    expect(used).toBeGreaterThan(fit * 1.3);
    const place = await rect(page, '.zs-content');
    const first = await heading.innerText();
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(first);
    await expect.poll(() => zoomOf(page)).toBeCloseTo(fit, 3);
    await expect(page.locator('.zs-nav')).toHaveCount(0);
    await page.keyboard.press('l');
    await expect.poll(() => zoomOf(page)).toBeCloseTo(used, 3);
    const back = await rect(page, '.zs-content');
    expect(Math.abs(back.left - place.left)).toBeLessThanOrEqual(1);
    expect(Math.abs(back.top - place.top)).toBeLessThanOrEqual(1);
  });

  for (const size of [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ])
    test(`${size.width}×${size.height}: 짧은 알림도 가장 넓은 알림도 사진과 확정 단추를 덮지 않는다`, async ({
      page,
    }) => {
      await openReview(page, size);
      await confirmKey(page, 'f');
      await expect(page.locator('.review-last')).toContainText('확정해 서버에 기록했습니다.');
      await page.keyboard.press('z');
      const toast = page.locator('.toast').first();
      await expect(toast).toBeVisible();
      const check = async () => {
        const [note, photo, buttons] = await Promise.all([
          rect(page, '.toast'),
          rect(page, '.zs-viewport'),
          rect(page, '.decide-buttons'),
        ]);
        const where = JSON.stringify({ note, photo, buttons });
        test.info().annotations.push({ type: 'boxes', description: where });
        expect(overlap(note, photo), where).toBe(0);
        expect(overlap(note, buttons), where).toBe(0);
        expect(note.left, where).toBeGreaterThanOrEqual(0);
        expect(note.top, where).toBeGreaterThanOrEqual(0);
        expect(note.right, where).toBeLessThanOrEqual(size.width);
        expect(note.bottom, where).toBeLessThanOrEqual(size.height);
      };
      await check();
      // 충돌 안내(사진 번호와 까닭)만큼 긴 글로 바꾼다: 알림은 크기가 바뀌면 자리를 다시 고른다
      await toast.evaluate((e) => {
        e.firstChild!.textContent =
          'No. 1234 · 다른 사람이 먼저 확정했거나 되돌려 이 판정은 기록하지 않았습니다. 지금 서버에 있는 판정과 확정한 사람, 시각을 확인한 뒤 필요하면 다시 확정하십시오.';
      });
      await page.waitForTimeout(100);
      await check();
    });
});

test.describe('사진 칸이 내주는 함수와 값', () => {
  test('밝기는 넘긴 사진과 돌아온 사진에 남지 않고, 조정한 동안에는 값이 그렇다고 말한다', async ({
    page,
  }) => {
    await openBench(page);
    await page.getByRole('button', { name: '밝기·대비' }).click();
    await page.getByRole('slider', { name: '밝기' }).fill('300');
    expect(await values(page)).toMatchObject({
      adjusted: true,
      adjust: { brightness: 300, contrast: 100 },
    });
    for (const index of [1, 0]) {
      await open(page, index);
      expect(await filterOf(page)).toBe('none');
      expect((await values(page)).adjusted).toBe(false);
    }
  });

  test('막대를 마우스로 놓으면 글자 키와 방향키가 바로 화면에 닿고, 자판으로 쓰는 동안에는 방향키가 막대의 것이다', async ({
    page,
  }) => {
    await openBench(page);
    await page.getByRole('button', { name: '밝기·대비' }).click();
    const slider = page.getByRole('slider', { name: '밝기' });
    const keys = () => page.evaluate(() => window.bench.keys.splice(0));
    await slider.click({ position: { x: 100, y: 10 } });
    await expect(slider).not.toHaveValue('100');
    await expect(viewport(page)).toBeFocused();
    await page.keyboard.press('p');
    await page.keyboard.press('ArrowRight');
    expect(await keys()).toEqual(['p', 'ArrowRight']);
    await drawn(page, 'b');
    await slider.focus();
    await page.keyboard.press('ArrowRight');
    await expect(slider).toHaveValue('105');
    expect(await keys()).toEqual([]);
    await page.keyboard.press('f');
    expect(await keys()).toEqual(['f']);
    await expect(viewport(page)).toBeFocused();
  });

  test('모든 사진은 맞춤으로 열리고, 마지막 배율과 자리는 청할 때만 돌아온다', async ({ page }) => {
    await openBench(page);
    const fit = (await values(page)).fittedScaleBrowserPixels!;
    expect(await page.evaluate(() => window.bench.stage.backToLast())).toBe(false);
    await page.evaluate(() => window.bench.stage.goTo(0.8, { x: 3500, y: 900, w: 200, h: 200 }));
    await expect.poll(() => zoomOf(page)).toBeCloseTo(0.8, 3);
    const place = await rect(page, '.zs-content');
    await open(page, 1);
    expect(await zoomOf(page)).toBeCloseTo(fit, 3);
    expect(await values(page)).toMatchObject({ enlarged: false, partNeverSeenAtThisScale: false });
    expect(await page.evaluate(() => window.bench.stage.backToLast())).toBe(true);
    await expect.poll(() => zoomOf(page)).toBeCloseTo(0.8, 3);
    expect(await rect(page, '.zs-content')).toEqual(place);
    // 돌아온 사진도 맞춤으로 열린다
    await open(page, 0);
    expect(await zoomOf(page)).toBeCloseTo(fit, 3);
  });

  test('G는 화면이 준 배율과 자리로 간다', async ({ page }) => {
    await openBench(page);
    await page.keyboard.press('g');
    await expect.poll(() => zoomOf(page)).toBeCloseTo(1.5, 3);
    const [box, content] = [await rect(page, '.zs-viewport'), await rect(page, '.zs-content')];
    // 표시한 자리(4030, 3020)가 가운데에 있다
    expect((box.left + box.right) / 2 - content.left).toBeCloseTo(4030 * 1.5, 0);
    expect((box.top + box.bottom) / 2 - content.top).toBeCloseTo(3020 * 1.5, 0);
  });

  test('한 모서리만 보면 그만큼만 본 것이고, 전체 사진 그림은 그 모서리에서 비킨다', async ({
    page,
  }) => {
    await openBench(page);
    await page.evaluate(() => window.bench.stage.goTo(0.5));
    const nav = page.locator('.zs-nav');
    await expect(nav).toHaveAttribute('data-corner', 'bottom-right');
    await page.evaluate(() => window.bench.stage.fit());
    await page.evaluate(() => window.bench.stage.goTo(0.5, { x: 4990, y: 3990, w: 10, h: 10 }));
    await expect(nav).toBeVisible();
    await expect(nav).not.toHaveAttribute('data-corner', 'bottom-right');
    const [box, small, content] = [
      await rect(page, '.zs-viewport'),
      await rect(page, '.zs-nav'),
      await rect(page, '.zs-content'),
    ];
    // 사진의 오른쪽 아래 끝이 보이고 그림이 그 위에 없다
    expect(content.right).toBeCloseTo(box.right, 0);
    const end = { ...box, left: box.right - 180, top: box.bottom - 140 };
    expect(overlap(small, end)).toBe(0);
    // 보이는 넓이에서 그림에 가린 넓이를 뺀 비율. 가장자리에 걸친 칸은 세지 않으므로 조금 작다.
    const area = (r: Rect) => (r.right - r.left) * (r.bottom - r.top);
    const share = (area(box) - area(small)) / 0.25 / (5000 * 4000);
    await expect
      .poll(async () => (await values(page)).shareSeenAtThisScale)
      .toBeGreaterThan(share * 0.93);
    await page.waitForTimeout(700);
    const seen = await values(page, 0.5);
    expect(seen.shareSeenAtThisScale).toBeLessThanOrEqual(share);
    expect(seen.shareSeenAtAskedScale?.share).toBe(seen.shareSeenAtThisScale);
    expect(seen.partNeverSeenAtThisScale).toBe(true);
    // 본 자리가 그림에 옅게 칠해진다
    const painted = await nav.locator('canvas').evaluate((c: HTMLCanvasElement) => {
      const at = (x: number, y: number) => c.getContext('2d')!.getImageData(x, y, 1, 1).data[3];
      return { seen: at(c.width - 2, c.height - 2), unseen: at(2, 2) };
    });
    expect(painted).toEqual({ seen: 255, unseen: 0 });
  });

  test('N으로 사진 전체를 훑으면 그 크기로 100%를 본 것이고 맞춤으로 끝난다', async ({ page }) => {
    test.setTimeout(90_000);
    await openBench(page);
    expect(await page.evaluate(() => window.bench.stage.nextPart())).toBe('none');
    await page.evaluate(() => window.bench.stage.goTo(0.5));
    let parts = 0;
    for (;;) {
      await page.keyboard.press('n');
      const v = await values(page);
      if (!v.enlarged) break;
      parts += 1;
      expect(parts).toBeLessThan(40);
      expect(v.scaleBrowserPixels).toBeCloseTo(0.5, 6);
      const before = v.shareSeenAtThisScale;
      await expect
        .poll(async () => (await values(page)).shareSeenAtThisScale, { intervals: [100] })
        .toBeGreaterThan(before);
      await page.waitForTimeout(450);
    }
    expect(parts).toBeGreaterThan(8);
    const end = await values(page, 0.5);
    expect(end).toMatchObject({
      enlarged: false,
      partNeverSeenAtThisScale: false,
      shareSeenAtAskedScale: { scale: 0.5, share: 1 },
    });
    expect(end.scaleBrowserPixels).toBeCloseTo(end.fittedScaleBrowserPixels!, 6);
    expect(end.largestScaleBrowserPixels).toBeCloseTo(0.5, 6);
  });

  test('탭이 가려졌거나 다른 창이 위에 열린 동안에는 본 것이 늘지 않는다', async ({ page }) => {
    await openBench(page);
    const tab = (state: 'hidden' | 'visible') =>
      page.evaluate((s) => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => s });
        document.dispatchEvent(new Event('visibilitychange'));
      }, state);
    const share = async () => (await values(page, 0.5)).shareSeenAtAskedScale!.share;
    await tab('hidden');
    await page.evaluate(() => window.bench.stage.goTo(0.5));
    await page.waitForTimeout(1_200);
    expect(await share()).toBe(0);
    await page.evaluate(() => window.bench.dialog(true));
    await tab('visible');
    await page.waitForTimeout(1_200);
    expect(await share()).toBe(0);
    await page.evaluate(() => window.bench.dialog(false));
    await expect.poll(share).toBeGreaterThan(0.05);
  });

  test('원본 크기를 받지 못하면 100%라고 말하지 않고 원본을 보지 못했다고 말한다', async ({
    page,
  }) => {
    await openBench(page);
    const bar = page.getByRole('toolbar', { name: '사진 보기 도구' });
    const height = (await rect(page, '.zs-toolbar')).bottom - (await rect(page, '.zs-toolbar')).top;
    await page.evaluate(() => window.bench.mode('no-size'));
    await expect(bar.getByText('미리 보기입니다. 원본은 보지 못했습니다.')).toBeVisible();
    // 이 문장이 나와도 막대가 높아지지 않아 사진이 내려앉지 않는다
    const said = await rect(page, '.zs-toolbar');
    expect(said.bottom - said.top).toBeCloseTo(height, 0);
    await expect(bar.locator('.zs-zoom')).toHaveText('맞춤');
    await expect(bar).not.toContainText('100%');
    await page.keyboard.press('Shift+0');
    await expect.poll(() => zoomOf(page)).toBeCloseTo(1, 3);
    await expect(bar.locator('.zs-zoom')).toHaveText(/^맞춤의 \d+\.\d배$/);
    await expect(bar).not.toContainText('%');
    expect(await values(page, 1)).toMatchObject({
      originalNotSeen: 'size-unknown',
      scaleBrowserPixels: null,
      fittedScaleBrowserPixels: null,
      shareSeenAtAskedScale: null,
      enlarged: true,
    });
  });

  test('조각을 모두 받지 못하면 원본을 보지 못했다는 값과 문장이 함께 나온다', async ({ page }) => {
    await openBench(page, undefined, { tiles: 'fail' });
    expect((await values(page)).originalNotSeen).toBeNull();
    await page.keyboard.press('Shift+0');
    await expect(
      page.getByText('원본 해상도를 불러오지 못해 줄인 사진으로 보입니다.'),
    ).toBeVisible();
    expect((await values(page)).originalNotSeen).toBe('not-loaded');
    // 맞춤으로 돌아와도 이 사진의 원본은 보지 못한 채다. 다음 사진은 새로 센다.
    await page.keyboard.press('0');
    expect((await values(page)).originalNotSeen).toBe('not-loaded');
    await open(page, 1);
    expect((await values(page)).originalNotSeen).toBeNull();
    // 화면에 알린 마지막 값도 같다
    await expect
      .poll(() => page.evaluate(() => window.bench.told.at(-1)?.originalNotSeen))
      .toBeNull();
  });

  test('새 사진이 그려질 때까지 앞 사진이 남고, 그동안은 본 것으로 세지 않는다', async ({
    page,
  }) => {
    await openBench(page, undefined, { delay: { b: 900 } });
    await page.evaluate(() => window.bench.open(1));
    const held = page.locator('.zs-held');
    await expect(held).toBeVisible();
    await expect(held).toHaveAttribute('src', /\/a\/base/);
    await page.waitForTimeout(600);
    await expect(held).toBeVisible();
    expect((await values(page)).shareSeenAtThisScale).toBe(0);
    // 앞 사진이 사라진 때에는 새 사진이 이미 그려져 있다
    await expect(held).toHaveCount(0);
    expect(
      await page
        .locator('.zs-photo[src*="/b/base"]')
        .evaluate((e: HTMLImageElement) => e.complete && e.naturalWidth > 0),
    ).toBe(true);
    await expect.poll(async () => (await values(page)).shareSeenAtThisScale).toBe(1);
  });

  for (const size of [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ])
    test(`${size.width}×${size.height}: 넓은 알림도 사진을 덮지 않고, 조절 단추는 24픽셀 이상이다`, async ({
      page,
    }) => {
      await openBench(page, size);
      for (const text of ['되돌렸습니다.', '사진 번호와 까닭을 말하는 긴 안내입니다. '.repeat(8)]) {
        await page.evaluate((t) => window.bench.toast(t), text);
        await expect(page.locator('.toast')).toContainText(text.trim());
        const note = await rect(page, '.toast');
        expect(overlap(note, await rect(page, '.zs-viewport'))).toBe(0);
        expect(overlap(note, await rect(page, '.decide-buttons'))).toBe(0);
      }
      await page.getByRole('button', { name: '밝기·대비' }).click();
      await page.getByRole('slider', { name: '밝기' }).fill('150');
      await page.keyboard.press('Shift+0');
      await expect(page.locator('.zs-nav')).toBeVisible();
      const small = await page.locator('.zs button, .zs input, .zs-nav').evaluateAll((all) =>
        all
          .map((e) => ({ name: e.textContent || e.className, r: e.getBoundingClientRect() }))
          .filter(({ r }) => r.width < 24 || r.height < 24)
          .map(({ name, r }) => `${name} ${r.width}×${r.height}`),
      );
      expect(small).toEqual([]);
    });
});

test.describe('편집기의 전체 사진 그림', () => {
  test.use({ viewport: { width: 1366, height: 768 } });
  // 모든 배율에서 네 모서리를 끝까지 끈다
  test.beforeEach(() => test.setTimeout(120_000));

  test('박스 편집기: 모든 배율에서 사진의 네 모서리가 그림 밖으로 나온다', async ({ page }) => {
    await page.goto('/p/recent-bracket/data?fake=fast');
    await expect.poll(() => zoomOf(page)).toBeGreaterThan(0);
    const scales = await cornersAtEveryScale(page);
    expect(scales).toContain(1);
    expect(scales.at(-1)).toBe(32);
  });

  test('영역 편집기: 모든 배율에서 사진의 네 모서리가 그림 밖으로 나온다', async ({ page }) => {
    await page.goto('/?fake=fast');
    await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
    await page
      .locator('#main')
      .getByRole('button', { name: '프로젝트 만들기', exact: true })
      .click();
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await expect(page.getByRole('application', { name: /마스크 편집 영역/ })).toHaveAttribute(
      'aria-busy',
      'false',
      { timeout: 15_000 },
    );
    await expect.poll(() => zoomOf(page)).toBeGreaterThan(0);
    const scales = await cornersAtEveryScale(page);
    // 견본 사진이 작아 맞춤이 이미 100%보다 크다
    expect(scales.length).toBeGreaterThan(5);
    expect(scales.at(-1)).toBe(32);
  });
});
