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
  /** 원본(조각과 원본 사진)을 주는가. 시험하는 동안 바꿀 수 있다. one은 한 조각만 주지 않는다. */
  tiles?: 'ok' | 'fail' | 'one';
  /** 이 조각만 주지 않는다 (예: 0-1-1) */
  lost?: string;
  /** 원본을 이 약속이 풀린 뒤에 준다 */
  hold?: Promise<void>;
  /** 청한 원본의 이름 */
  asked?: string[];
  /** 한꺼번에 기다린 원본의 가장 큰 수 */
  most?: number;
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
  let waiting = 0;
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
    const name = /(?:tile-)?([\w-]+)\.svg/.exec(url.pathname)![1]!;
    (net.asked ??= []).push(name);
    waiting += 1;
    net.most = Math.max(net.most ?? 0, waiting);
    if (net.hold) await net.hold;
    // 함께 청한 것이 모두 세어지도록 조금 기다렸다 준다
    else await new Promise((done) => setTimeout(done, 30));
    waiting -= 1;
    const lost =
      net.tiles === 'fail' || (net.tiles === 'one' && name === '0-1-1') || net.lost === name;
    if (lost) return route.fulfill({ status: 503, body: '' });
    if (url.pathname.endsWith('full.svg')) return svg(2600, 2000);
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
  await drawn(page, 'abcde'[index]!);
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

/** 견본 검사가 끝났을 때 결과 목록에 놓이는 사진 번호: 처리하지 못한 두 장, 재검 대기, 불합격 */
const FULL_LIST = [13, 26, 10, 20, 30, 25, 15, 5, 7, 14, 21, 28, 35].map((n) => `No. ${n}`);

/**
 * 실제 한 장씩 확인을 열고 확정할 수 있는 사진(No. 10)까지 간다.
 * 검사가 끝나고 그 목록을 다 읽은 뒤에 '확인 시작'을 누른다. 확인은 누른 순간 화면이 들고 있는 목록으로 열리는데,
 * 화면을 고치기 전(S390)에는 검사가 끝난 직후 옛 목록으로도 단추가 켜져 No. 5에서 열리고 F가 목록 맨 앞(No. 13)으로 갈 수 있다.
 * 이것은 화면의 잘못이며 S390에서 고친다. 그 시험은 S390에 있고, 여기서는 사진 칸만 본다.
 */
async function openReview(page: Page, size = { width: 1366, height: 768 }) {
  await page.setViewportSize(size);
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: '검사를 마쳤지만 확인할 사진이 남아 있습니다' }),
  ).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.locator('.run-table tbody tr > :first-child')).toHaveText(FULL_LIST);
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  const heading = page.getByLabel('한 장씩 확인').getByRole('heading');
  await expect(heading).toBeVisible();
  for (let i = 0; i < 6 && !(await reject.isVisible()); i++) {
    const before = await heading.innerText();
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(before);
  }
  await expect(heading).toContainText(/No\. 10$/);
  await expect(reject).toBeEnabled();
  return heading;
}

/** 영역 편집기를 견본 사진으로 연다 */
async function openMaskEditor(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await expect(page.getByRole('application', { name: /마스크 편집 영역/ })).toHaveAttribute(
    'aria-busy',
    'false',
    { timeout: 15_000 },
  );
}

/** 한 장을 불합격으로 먼저 확정하고, 오늘에서 그 사진의 두 사람 확인을 맡는다 */
async function openSecondCheck(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 20_000 });
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
  await confirmKey(page, 'f');
  await expect(page.locator('.review-last')).toContainText('기록했습니다');
  await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
  const row = page.locator('.queue-row', { hasText: '두 사람 확인' }).first();
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.getByLabel('두 사람 확인 위치')).toBeVisible();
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
      const heading = await openReview(page, size);
      await confirmKey(page, 'f');
      await expect(page.locator('.review-last')).toContainText('확정해 서버에 기록했습니다.');
      // F는 다음 재검 대기 사진(No. 20)을 열고, Z는 판정만 되돌리고 그 사진에 머문다. 확정 단추가 있는 이 사진에서 잰다.
      await expect(heading).toContainText(/No\. 20$/);
      await expect(page.locator('.decide-buttons')).toBeVisible();
      await page.keyboard.press('z');
      // 충돌 안내(사진 번호와 까닭)만큼 긴 글: 알림은 크기가 바뀌면 자리를 다시 고른다
      const words =
        'No. 1234 · 다른 사람이 먼저 확정했거나 되돌려 이 판정은 기록하지 않았습니다. 지금 서버에 있는 판정과 확정한 사람, 시각을 확인한 뒤 필요하면 다시 확정하십시오.';
      // 알림은 3.2초 뒤에 사라진다. 재고, 글을 바꾸고, 다시 재는 일을 페이지 안에서 한 번에 한다.
      const measured = await page.evaluate(async (long) => {
        const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
        const boxes = () => {
          const [note, photo, buttons] = ['.toast', '.zs-viewport', '.decide-buttons'].map((s) => {
            const r = document.querySelector(s)!.getBoundingClientRect();
            return { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
          });
          return { note: note!, photo: photo!, buttons: buttons! };
        };
        for (let i = 0; i < 500 && !document.querySelector('.toast'); i++) await wait(20);
        await wait(100);
        const short = boxes();
        document.querySelector('.toast')!.firstChild!.textContent = long;
        await wait(100);
        return [short, boxes()];
      }, words);
      for (const { note, photo, buttons } of measured) {
        const where = JSON.stringify({ note, photo, buttons });
        test.info().annotations.push({ type: 'boxes', description: where });
        expect(overlap(note, photo), where).toBe(0);
        expect(overlap(note, buttons), where).toBe(0);
        expect(note.left, where).toBeGreaterThanOrEqual(0);
        expect(note.top, where).toBeGreaterThanOrEqual(0);
        expect(note.right, where).toBeLessThanOrEqual(size.width);
        expect(note.bottom, where).toBeLessThanOrEqual(size.height);
      }
      const [short, long] = measured.map(
        ({ note }) => (note.right - note.left) * (note.bottom - note.top),
      );
      expect(long).toBeGreaterThan(short!);
    });
});

test.describe('사진 칸이 내주는 함수와 값', () => {
  test('사람이 사진을 움직이는 모든 일은 움직인 번호를 바꾼다', async ({ page }) => {
    await openBench(page);
    const cdp = await page.context().newCDPSession(page);
    const box = (await viewport(page).boundingBox())!;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    const key = (name: string) => () => page.keyboard.press(name);
    const call = (run: () => unknown) => () => page.evaluate(run).then(() => undefined);
    const button = (name: string | RegExp) => () =>
      page.locator('.zs-toolbar').getByRole('button', { name }).click();
    const fitFirst = (run: () => Promise<void>) => async () => {
      await page.evaluate(() => window.bench.stage.fit());
      const from = await still();
      await run();
      return from;
    };
    /** 번호와 보기가 더 달라지지 않을 때의 번호 */
    const still = async () => {
      const read = () =>
        page.evaluate(() => ({
          moves: window.bench.stage.moves(),
          at: document.querySelector('.zs-content')!.getAttribute('style'),
        }));
      let now = await read();
      for (;;) {
        await page.waitForTimeout(120);
        const next = await read();
        if (next.moves === now.moves && next.at === now.at) return next;
        now = next;
      }
    };
    const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', apart = 0) =>
      cdp.send('Input.dispatchTouchEvent', {
        type,
        touchPoints: apart
          ? [
              { x: x - apart, y, id: 1 },
              { x: x + apart, y, id: 2 },
            ]
          : [],
      });
    const acts: [string, () => Promise<Awaited<ReturnType<typeof still>> | void>][] = [
      [
        '끌기',
        async () => {
          await page.mouse.move(x, y);
          await page.mouse.down();
          await page.mouse.move(x - 60, y - 40, { steps: 3 });
          await page.mouse.up();
        },
      ],
      [
        '두 손가락',
        async () => {
          await touch('touchStart', 60);
          await touch('touchMove', 110);
          await touch('touchEnd');
        },
      ],
      [
        '휠',
        async () => {
          await page.mouse.move(x, y);
          await page.mouse.wheel(0, -240);
        },
      ],
      [
        '가로 휠',
        async () => {
          await page.mouse.move(x, y);
          await page.mouse.wheel(120, 0);
        },
      ],
      ['두 번 누르기', () => page.mouse.dblclick(x, y)],
      [
        '전체 사진 그림 누르기',
        () => page.locator('.zs-nav').click({ position: { x: 12, y: 12 } }),
      ],
      [
        '방향키',
        async () => {
          await viewport(page).focus();
          await page.keyboard.press('ArrowRight');
        },
      ],
      ['+', key('+')],
      ['−', key('-')],
      ['0', key('0')],
      ['Shift+0', fitFirst(key('Shift+0'))],
      ['N', key('n')],
      ['L', fitFirst(key('l'))],
      ['G', key('g')],
      ['확대 단추', button('확대')],
      ['축소 단추', button('축소')],
      ['맞춤 단추', button('맞춤')],
      ['100% 단추', fitFirst(button('100%'))],
      ['goTo', call(() => window.bench.stage.goTo(2))],
      ['backToLast', fitFirst(call(() => window.bench.stage.backToLast()))],
      ['nextPart', call(() => window.bench.stage.nextPart())],
      ['fit', call(() => window.bench.stage.fit())],
    ];
    for (const [name, act] of acts) {
      await page.evaluate(() => window.bench.stage.goTo(1, { x: 2400, y: 1900, w: 200, h: 200 }));
      const start = await still();
      const before = (await act()) ?? start;
      const after = await still();
      expect(after.moves, name).toBeGreaterThan(before.moves);
      // 번호만 바뀐 것이 아니라 사진이 정말 움직였다
      expect(after.at, name).not.toBe(before.at);
    }
  });

  test('사진을 다시 놓는 일과 움직이지 않는 일은 움직인 번호를 그대로 둔다', async ({ page }) => {
    const size = { width: 1366, height: 768 };
    await openBench(page, size);
    const moves = () => page.evaluate(() => window.bench.stage.moves());
    const at = () => page.locator('.zs-content').getAttribute('style');
    const stays = async (name: string, run: () => Promise<unknown>, placed = true) => {
      const [before, place] = [await moves(), await at()];
      await run();
      if (placed) await expect.poll(at, name).not.toBe(place);
      await page.waitForTimeout(300);
      if (!placed) expect(await at(), name).toBe(place);
      expect(await moves(), name).toBe(before);
    };
    const bar = (display: string) => () =>
      page.locator('.zs-toolbar').evaluate((e: HTMLElement, d) => (e.style.display = d), display);
    for (const enlarged of [false, true]) {
      const how = enlarged ? '100%' : '맞춤';
      if (enlarged) await page.evaluate(() => window.bench.stage.goTo(1));
      await stays(`${how}: 창이 작아진다`, () =>
        page.setViewportSize({ width: 1300, height: 700 }),
      );
      await stays(`${how}: 창이 커진다`, () => page.setViewportSize(size));
      await stays(`${how}: 도구 막대가 없어진다`, bar('none'));
      await stays(`${how}: 도구 막대가 돌아온다`, bar(''));
      await stays(
        `${how}: 표시를 켠다`,
        () => page.evaluate(() => window.bench.marks(true)),
        false,
      );
      await stays(
        `${how}: 표시를 끈다`,
        () => page.evaluate(() => window.bench.marks(false)),
        false,
      );
    }
    // 사진의 끝에서 더 밀어도 움직이지 않는다
    await page.evaluate(() => window.bench.stage.goTo(1, { x: 0, y: 0, w: 1, h: 1 }));
    const box = (await viewport(page).boundingBox())!;
    await stays(
      '끝에서 더 끌기',
      async () => {
        await page.mouse.move(box.x + 100, box.y + 100);
        await page.mouse.down();
        await page.mouse.move(box.x + 160, box.y + 140, { steps: 3 });
        await page.mouse.up();
      },
      false,
    );
    // 원본 크기를 늦게 알게 되면 배율의 뜻이 바뀌어도 보이던 자리에 다시 놓일 뿐이다
    await page.evaluate(() => window.bench.mode('no-size'));
    await page.waitForTimeout(300);
    await page.keyboard.press('+');
    await page.waitForTimeout(300);
    const [before, zoom] = [await moves(), await zoomOf(page)];
    await page.evaluate(() => window.bench.mode('full'));
    await expect.poll(() => zoomOf(page)).not.toBe(zoom);
    await page.waitForTimeout(300);
    expect(await moves()).toBe(before);
  });

  test('기다리는 사이에 사진 보기가 없어지거나 새로 열리면 합격을 다시 묻는다', async ({
    page,
  }) => {
    await openBench(page);
    const waiting = page.locator('.review');
    const pass = () => page.evaluate(() => window.bench.pass());
    const mount = async (on: boolean) => {
      await page.evaluate((m) => window.bench.mount(m), on);
      await expect(viewport(page)).toHaveCount(on ? 1 : 0);
      if (on) await drawn(page, 'a');
    };
    // 아무 일도 없으면 두 번째 누름에 기록한다
    expect(await pass()).toBe('asked');
    await page.waitForTimeout(500);
    await expect(waiting).toHaveAttribute('data-waiting', 'true');
    expect(await pass()).toBe('recorded');

    // 움직인 뒤 바로 새로 열려도, 움직이지 않고 새로 열려도 처음 누른 것이 된다
    for (const move of [true, false]) {
      await mount(false);
      await mount(true);
      const seen = await page.evaluate(async (moves) => {
        const frames = async () => {
          for (let i = 0; i < 2; i++) await new Promise(requestAnimationFrame);
        };
        const { bench } = window;
        const said = [bench.pass()];
        const numbers = [bench.stage.moves()];
        await frames();
        if (moves) bench.stage.goTo(1);
        numbers.push(bench.stage.moves());
        bench.mount(false);
        await frames();
        bench.mount(true);
        await frames();
        numbers.push(bench.stage.moves());
        said.push(bench.pass());
        return { said, numbers };
      }, move);
      expect(seen.said).toEqual(['asked', 'asked']);
      expect(seen.numbers.slice(0, 2)).not.toContain(seen.numbers[2]);
      await mount(false);
      // 보기가 없는 동안에도 기다림은 끝난다
      await expect(waiting).toHaveAttribute('data-waiting', 'false');
    }
  });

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
    await expect(page.getByText('원본을 받지 못해 줄인 사진으로 보입니다.')).toBeVisible();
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

/** 100%에서 N으로 사진 전체를 훑고 맞춤으로 끝낸다. 자리마다 세는 시간보다 오래 머문다. */
async function walk(page: Page) {
  await page.evaluate(() => window.bench.stage.goTo(1));
  for (let parts = 0; ; parts++) {
    expect(parts).toBeLessThan(40);
    const next = await page.evaluate(() => window.bench.stage.nextPart());
    if (next === 'fitted') return expect(parts).toBeGreaterThan(5);
    await page.waitForTimeout(750);
  }
}

test('911~1920픽셀의 모든 폭에서 원본을 받는 동안에도 도구 막대의 줄 수와 사진 칸이 그대로다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  let give = () => {};
  const net: Net = {};
  await openBench(page, undefined, net);
  await page.evaluate(() => window.bench.bar(true));
  const height = async () => (await viewport(page).boundingBox())!.height;
  // 받는 중인 막대를 폭마다 받기 전의 막대와 견준다: 조각을 붙잡아 둔 채 창을 바꾼다
  const widths = Array.from({ length: 1920 - 911 + 1 }, (_, i) => 911 + i).filter(
    (w) => w % 7 === 0 || [911, 1093, 1140, 1366, 1920].includes(w),
  );
  const heights = async (busy: number) => {
    const seen: number[] = [];
    for (const width of widths) {
      await page.setViewportSize({ width, height: 768 });
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      );
      seen.push(Math.round((await height()) * 100) / 100);
      expect(await page.locator('.zs-original').count(), `${width}`).toBe(busy);
    }
    return seen;
  };
  const rest = await heights(0);
  await page.setViewportSize({ width: 911, height: 768 });
  net.hold = new Promise((done) => (give = done));
  await page.evaluate(() => window.bench.stage.goTo(1));
  await expect(page.getByText('원본 해상도를 불러오는 중…')).toBeVisible();
  const loading = await heights(1);
  give();
  await expect(page.getByText('원본 해상도를 불러오는 중…')).toHaveCount(0);
  const differ = widths.filter((_, i) => rest[i] !== loading[i]);
  expect(differ).toEqual([]);
});

test.describe('받지 못한 원본은 본 것이 아니다', () => {
  test.use({ viewport: { width: 1366, height: 768 } });
  const FAILED = '원본을 받지 못해 줄인 사진으로 보입니다.';
  const LOADING = '원본 해상도를 불러오는 중…';
  const at100 = async (page: Page) => {
    const v = await values(page, 1);
    return { share: v.shareSeenAtAskedScale!.share, original: v.originalNotSeen };
  };
  const notSeen = { share: 0, original: 'not-loaded' };
  const again = (page: Page) => page.getByRole('button', { name: '다시 받기' });

  for (const way of ['tiles', 'detail'] as const) {
    const name = way === 'tiles' ? '조각' : '원본 사진';

    test(`${name}: 하나도 받지 못하면 100%로 다 훑어도 본 것이 0이고, 표시를 바꾸거나 맞춤에 다녀와도 그대로다`, async ({
      page,
    }) => {
      test.setTimeout(120_000);
      await openBench(page, undefined, { tiles: 'fail' });
      await page.evaluate((w) => window.bench.way(w), way);
      await open(page, 3);
      await walk(page);
      expect(await at100(page)).toEqual(notSeen);
      // 표시를 켜고 끄면 바탕의 주소와 tiles 객체가 바뀐다 (한 장씩 확인의 O)
      for (const on of [true, false]) {
        await page.evaluate((o) => window.bench.marks(o), on);
        await expect(page.locator('.zs-held')).toHaveCount(0);
        await page.waitForTimeout(600);
        expect(await at100(page)).toEqual(notSeen);
      }
      await page.evaluate(() => window.bench.stage.goTo(1));
      await page.waitForTimeout(900);
      expect(await at100(page)).toEqual(notSeen);
      // 받지 못한 것으로 끝났으면 받는 중이라고 하지 않고, 깨진 그림 대신 줄인 사진이 보인다
      await expect(page.getByText(FAILED)).toBeVisible();
      await expect(page.getByText(LOADING)).toHaveCount(0);
      await expect(page.locator('.zs-tile, .zs-detail')).toHaveCount(0);
      // 다른 사진은 새로 센다
      await open(page, 2);
      expect((await values(page)).originalNotSeen).toBeNull();
      await expect(again(page)).toHaveCount(0);
    });

    test(`${name}: 다시 받기가 성공한 뒤에만 본 것이 늘고 값과 안내가 풀린다`, async ({ page }) => {
      const net: Net = { tiles: 'fail' };
      await openBench(page, undefined, net);
      await page.evaluate((w) => window.bench.way(w), way);
      await open(page, 3);
      const retry = () => page.evaluate(() => window.bench.stage.retryOriginal());
      expect(await retry()).toBe(false);
      const top = (await rect(page, '.zs-viewport')).top;
      await page.evaluate(() => window.bench.stage.goTo(1));
      await expect(page.getByText(FAILED)).toBeVisible();
      // 안내와 단추가 나와도 막대가 높아지지 않아 사진이 내려앉지 않고, 문장이 잘리지 않는다
      await expect(again(page)).toBeVisible();
      expect((await rect(page, '.zs-viewport')).top).toBeCloseTo(top, 0);
      expect(
        await page.locator('.zs-original').evaluate((e) => e.scrollWidth - e.clientWidth),
      ).toBeLessThanOrEqual(1);
      // 또 받지 못하면 그대로다
      expect(await retry()).toBe(true);
      await page.waitForTimeout(900);
      expect(await at100(page)).toEqual(notSeen);
      await expect(page.getByText(FAILED)).toBeVisible();
      // 맞춤에서도 받지 못한 부분을 다시 청하고, 오지 않으면 그대로다
      await page.keyboard.press('0');
      await expect(again(page)).toBeEnabled();
      const asked = () => net.asked!.length;
      const first = asked();
      let release!: () => void;
      net.hold = new Promise((done) => (release = done));
      expect(await retry()).toBe(true);
      await expect.poll(asked).toBeGreaterThan(first);
      // 조각을 보이지 않게 받고 있으면 맞춤이 자리를 잡은 것이다. 그 전에 돌아가면 떠난 적이 없는 것이 된다.
      if (way === 'tiles')
        await expect(page.locator('img[src*="/tile-"]:not(.zs-tile)')).toHaveCount(4);
      release();
      net.hold = undefined;
      await expect(again(page)).toBeEnabled();
      expect((await values(page)).originalNotSeen).toBe('not-loaded');
      const before = asked();
      await page.evaluate(() => window.bench.stage.goTo(1));
      // 이 자리로 돌아오면 조각은 스스로 한 번 더 청한다. 그 요청이 나가고 답까지 온 뒤에 서버를 고친다.
      if (way === 'tiles') await expect.poll(asked).toBeGreaterThan(before);
      await expect(again(page)).toBeEnabled();
      expect(await at100(page)).toEqual(notSeen);

      net.tiles = 'ok';
      await page.waitForTimeout(700);
      expect(await at100(page)).toEqual(notSeen);
      await again(page).click();
      await expect(again(page)).toHaveCount(0);
      await expect(page.getByText(FAILED)).toHaveCount(0);
      await expect(viewport(page)).toBeFocused();
      await expect.poll(async () => (await at100(page)).share).toBeGreaterThan(0.05);
      expect((await at100(page)).original).toBeNull();
    });
  }

  test('조각 하나만 받지 못해도 그 보기에서는 아무것도 세지 않고, 그 자리에는 줄인 사진이 보인다', async ({
    page,
  }) => {
    const net: Net = { tiles: 'one' };
    await openBench(page, undefined, net);
    await open(page, 3);
    await page.evaluate(() => window.bench.stage.goTo(1));
    await expect(page.getByText(FAILED)).toBeVisible();
    await expect.poll(() => page.locator('.zs-tile.ready').count()).toBeGreaterThan(1);
    await page.waitForTimeout(900);
    expect(await at100(page)).toEqual(notSeen);
    await expect(page.locator('.zs-tile:not(.ready)')).toHaveCount(0);
    await expect(page.getByText(LOADING)).toHaveCount(0);
    // 다 있는 자리로 옮기면 그곳은 세지만, 이 사진에 받지 못한 부분이 있었다는 값은 남는다
    await page.evaluate(() => window.bench.stage.goTo(1, { x: 0, y: 0, w: 10, h: 10 }));
    await expect.poll(async () => (await at100(page)).share).toBeGreaterThan(0.03);
    expect((await at100(page)).original).toBe('not-loaded');
    await expect(page.getByText('이 사진의 원본 일부를 받지 못했습니다.')).toBeVisible();
    await page.evaluate(() => window.bench.stage.goTo(1));
    net.tiles = 'ok';
    await expect(page.getByText(FAILED)).toBeVisible();
    await again(page).click();
    await expect.poll(async () => (await at100(page)).original).toBeNull();
  });

  /** 받지 못한 조각이 보이는 가운데와, 원본이 다 오는 왼쪽 위 */
  const toMissing = (page: Page) => page.evaluate(() => window.bench.stage.goTo(1));
  const toWhole = (page: Page) =>
    page.evaluate(() => window.bench.stage.goTo(1, { x: 0, y: 0, w: 10, h: 10 }));
  const PART = '이 사진의 원본 일부를 받지 못했습니다.';

  test('다 있는 자리에서 다시 받기를 눌러도 받지 못한 그 조각을 청하고, 그것이 와야 값과 안내가 풀린다', async ({
    page,
  }) => {
    const net: Net = { tiles: 'one', asked: [] };
    await openBench(page, undefined, net);
    await open(page, 3);
    await toMissing(page);
    await expect(page.getByText(FAILED)).toBeVisible();
    await toWhole(page);
    await expect(page.getByText(PART)).toBeVisible();
    await expect.poll(async () => (await at100(page)).share).toBeGreaterThan(0.03);
    const share = (await at100(page)).share;
    net.asked = [];
    await again(page).click();
    await expect.poll(() => net.asked).toEqual(['0-1-1']);
    await expect(again(page)).toBeEnabled();
    expect((await at100(page)).original).toBe('not-loaded');
    await expect(page.getByText(PART)).toBeVisible();
    // 맞춤에서 청해도 같다. 보이지 않게 온 조각은 본 것이 아니다
    await page.keyboard.press('0');
    net.tiles = 'ok';
    net.asked = [];
    expect(await page.evaluate(() => window.bench.stage.retryOriginal())).toBe(true);
    await expect.poll(async () => (await at100(page)).original).toBeNull();
    expect(net.asked).toEqual(['0-1-1']);
    await expect(again(page)).toHaveCount(0);
    expect((await at100(page)).share).toBeCloseTo(share, 6);
    expect(await page.evaluate(() => window.bench.stage.retryOriginal())).toBe(false);
  });

  test('다시 받는 사이에 다 있는 자리로 옮겨도 그 조각이 올 때까지 값과 안내가 남는다', async ({
    page,
  }) => {
    const net: Net = { tiles: 'one' };
    await openBench(page, undefined, net);
    await open(page, 3);
    // 왼쪽 위는 먼저 받아 두어, 옮긴 자리에는 기다릴 것이 없다
    await toWhole(page);
    await expect.poll(async () => (await at100(page)).share).toBeGreaterThan(0.03);
    await toMissing(page);
    await expect(page.getByText(FAILED)).toBeVisible();
    for (const comes of [false, true]) {
      let release!: () => void;
      net.hold = new Promise((done) => (release = done));
      await again(page).click();
      await toWhole(page);
      await page.waitForTimeout(900);
      expect((await at100(page)).original).toBe('not-loaded');
      await expect(again(page)).toBeDisabled();
      if (comes) net.tiles = 'ok';
      release();
      net.hold = undefined;
      if (!comes) {
        await expect(again(page)).toBeEnabled();
        await expect(page.getByText(PART)).toBeVisible();
        expect((await at100(page)).original).toBe('not-loaded');
        await toMissing(page);
        await expect(page.getByText(FAILED)).toBeVisible();
        await expect(again(page)).toBeEnabled();
      }
    }
    await expect.poll(async () => (await at100(page)).original).toBeNull();
    await expect(again(page)).toHaveCount(0);
  });

  test('조각이 64개 넘게 보여도 가운데부터 몇 개씩 모두 받고, 끝 조각 하나가 없으면 세지 않는다', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const net: Net = {};
    await openBench(page, { width: 1920, height: 1080 }, net);
    await open(page, 4);
    const seen = async () => (await values(page, 0.501)).shareSeenAtAskedScale!.share;
    const show = () => page.evaluate(() => window.bench.stage.goTo(0.501));
    await show();
    const [box, content] = [await rect(page, '.zs-viewport'), await rect(page, '.zs-content')];
    const at = (px: number) => Math.floor(px / 0.501 / 256);
    const [c0, r0] = [at(box.left - content.left), at(box.top - content.top)];
    const [c1, r1] = [at(box.right - content.left), at(box.bottom - content.top)];
    const count = (c1 - c0 + 1) * (r1 - r0 + 1);
    expect(count).toBeGreaterThan(64);
    await expect(page.locator('.zs-tile.ready')).toHaveCount(count, { timeout: 30_000 });
    expect(net.most).toBeLessThanOrEqual(12);
    await expect.poll(seen).toBeGreaterThan(0.2);
    expect((await values(page)).originalNotSeen).toBeNull();

    // 가운데에서 가장 먼 조각 하나가 오지 않는다. 다른 사진에 다녀오면 새로 세고, 표시를 켜면 주소가 바뀌어
    // 브라우저가 가진 조각을 쓰지 않고 다시 받는다.
    net.lost = `0-${c0}-${r0}`;
    await open(page, 0);
    await page.evaluate(() => window.bench.marks(true));
    await open(page, 4);
    await show();
    await expect(page.locator('.zs-tile.ready')).toHaveCount(count - 1, { timeout: 30_000 });
    await page.waitForTimeout(900);
    expect(await seen()).toBe(0);
    expect((await values(page)).originalNotSeen).toBe('not-loaded');
  });
});

test.describe('드러난 부분만 본 것이다', () => {
  test.use({ viewport: { width: 1366, height: 768 } });
  const HALF = 0.5;
  const share = async (page: Page) => (await values(page, HALF)).shareSeenAtAskedScale!.share;
  /** 창 안에 드러난 보기 칸이 사진 전체에서 차지하는 비율 */
  const visibleShare = (box: Rect, bottom: number) =>
    ((box.right - box.left) * (bottom - box.top)) / HALF ** 2 / (5000 * 4000);

  test('스크롤 없이 창 아래로 밀려난 부분은 세지 않는다', async ({ page }) => {
    await openBench(page);
    await page.evaluate((s) => window.bench.stage.goTo(s), HALF);
    // 세는 도중에 위의 내용이 늘어 사진 칸이 밀려난다
    await page.waitForTimeout(150);
    await page.evaluate(() => {
      document.querySelector<HTMLElement>('.review')!.style.paddingTop = '500px';
    });
    await page.waitForTimeout(1_500);
    const box = await rect(page, '.zs-viewport');
    expect(box.bottom).toBeGreaterThan(768 + 300);
    expect(await page.evaluate(() => scrollY)).toBe(0);
    expect(await share(page)).toBeGreaterThan(visibleShare(box, 768) * 0.8);
    expect(await share(page)).toBeLessThanOrEqual(visibleShare(box, 768));
    // 다시 드러나면 센다
    await page.evaluate(() => {
      document.querySelector<HTMLElement>('.review')!.style.paddingTop = '120px';
    });
    await expect.poll(() => share(page)).toBeGreaterThan(visibleShare(box, 768) * 1.5);
  });

  test('안쪽에서 스크롤되는 칸에 잘린 부분은 세지 않는다', async ({ page }) => {
    await openBench(page);
    await page.evaluate(() => {
      const review = document.querySelector<HTMLElement>('.review')!;
      review.style.height = '420px';
      review.style.overflow = 'auto';
    });
    await page.evaluate((s) => window.bench.stage.goTo(s), HALF);
    await page.waitForTimeout(1_200);
    const [box, frame] = [await rect(page, '.zs-viewport'), await rect(page, '.review')];
    expect(await share(page)).toBeGreaterThan(0);
    expect(await share(page)).toBeLessThanOrEqual(visibleShare(box, frame.bottom));
  });

  for (const mark of ['data-over-photo', 'data-assistant-panel'])
    test(`${mark}: 사진 위에 뜬 것에 가린 절반은 세지 않고, 치우면 센다`, async ({ page }) => {
      await openBench(page);
      const box = await rect(page, '.zs-viewport');
      await page.evaluate(
        ([name, left]) => {
          const over = document.createElement('div');
          over.id = 'over';
          over.setAttribute(name as string, '');
          over.style.cssText = `position:fixed;top:0;bottom:0;right:0;left:${left}px;background:#444`;
          document.body.append(over);
        },
        [mark, (box.left + box.right) / 2],
      );
      await page.evaluate((s) => window.bench.stage.goTo(s), HALF);
      await page.waitForTimeout(1_200);
      const all = visibleShare(box, box.bottom);
      expect(await share(page)).toBeGreaterThan(all * 0.4);
      expect(await share(page)).toBeLessThanOrEqual(all / 2);
      await page.evaluate(() => document.getElementById('over')!.remove());
      await expect.poll(() => share(page)).toBeGreaterThan(all * 0.75);
    });
});

/** 표시하지 않은 것, 페이지를 두 손가락으로 키운 것, 브라우저 확대 */
test.describe('맞춤으로 본 사진에서 가려진 만큼 빠진다', () => {
  test.use({ viewport: { width: 1366, height: 768 } });
  const share = async (page: Page) => (await values(page)).shareSeenAtThisScale;
  const size = (r: Rect) => (r.right - r.left) * (r.bottom - r.top);

  /** 덮은 것이 있는 채로 새 사진을 맞춤으로 연다. 덮은 넓이만큼 빠지고, 치우면 다 본 것이 된다. */
  async function covered(page: Page, over: () => Promise<Rect[]>, clear: () => Promise<unknown>) {
    await open(page, 2);
    await page.waitForTimeout(1_500);
    const photo = await rect(page, '.zs-content');
    const hidden = (await over()).reduce((sum, r) => sum + overlap(r, photo), 0) / size(photo);
    expect(hidden).toBeGreaterThan(0.002);
    expect(await share(page)).toBeLessThanOrEqual(1 - hidden);
    expect(await share(page)).toBeGreaterThan(1 - hidden - 0.06);
    await clear();
    await expect.poll(() => share(page)).toBe(1);
  }

  test('열린 메뉴', async ({ page }) => {
    await openBench(page);
    await page.getByRole('button', { name: '시험 메뉴' }).click();
    await covered(
      page,
      async () => [await rect(page, '[role="menu"]')],
      () => page.keyboard.press('Escape'),
    );
  });

  // 표시가 없는 것은 점을 찍어 찾는다. 가운데에 뜬 작은 것, 표시된 것 밖으로 늘어진 것, 위에서 들어온 얇은 띠.
  const strays = {
    '표시하지 않은 작은 상자':
      '<div style="position:fixed;left:430px;top:400px;width:120px;height:44px;background:#444"></div>',
    '표시한 것 밖으로 늘어진 부분':
      '<div data-over-photo style="position:fixed;left:400px;top:300px;width:10px;height:10px"><div style="width:300px;height:200px;background:#444"></div></div>',
    '위에서 들어온 6픽셀 띠':
      '<div style="position:fixed;left:0;right:0;top:0;height:0"><b style="position:absolute;left:0;right:0;top:0;background:#444"></b></div>',
  };
  for (const [name, html] of Object.entries(strays))
    test(name, async ({ page }) => {
      await openBench(page);
      const top = (await rect(page, '.zs-viewport')).top;
      await page.evaluate(
        ([code, height]) => {
          const over = document.createElement('div');
          over.id = 'over';
          over.innerHTML = code as string;
          const strip = over.querySelector('b');
          if (strip) strip.style.height = `${height}px`;
          document.body.append(over);
        },
        [html, top + 6],
      );
      await covered(
        page,
        async () => [await rect(page, '#over > div > *, #over > div:empty')],
        () => page.evaluate(() => document.getElementById('over')!.remove()),
      );
    });

  // 찾기까지 몇 번 세는 크기다. 점을 옮기는 차례가 어디에 있든 셋 가운데 하나는 두 번 넘게 지나친 뒤에 찾는다.
  // 찾기 전에 그 아래가 얻은 시간은 찾은 때에 되돌리므로 모이지 않는다.
  test('같은 자리에서 0.5초마다 새것으로 바뀌는 작은 상자들 아래는 본 것이 되지 않는다', async ({
    page,
  }) => {
    await openBench(page);
    const stage = await rect(page, '.zs-viewport');
    await page.evaluate(
      ([left, top]) => {
        const over = document.createElement('div');
        over.id = 'over';
        document.body.append(over);
        const renew = () => {
          const boxes = [
            [440, 282],
            [560, 234],
            [686, 180],
          ].map(([x, y]) => {
            const box = document.createElement('div');
            box.style.cssText = `position:fixed;left:${left + x!}px;top:${top + y!}px;width:64px;height:64px;background:#444`;
            return box;
          });
          over.replaceChildren(...boxes);
        };
        renew();
        window.setInterval(renew, 500);
      },
      [stage.left, stage.top] as const,
    );
    await open(page, 2);
    await page.waitForTimeout(5_500);
    const photo = await rect(page, '.zs-content');
    const box = await rect(page, '#over > div');
    expect(overlap(box, photo)).toBeCloseTo(size(box), 3);
    const hidden = (3 * size(box)) / size(photo);
    expect(await share(page)).toBeLessThanOrEqual(1 - hidden);
    expect(await share(page)).toBeGreaterThan(1 - hidden - 0.03);
    await page.evaluate(() => document.getElementById('over')!.remove());
    await expect.poll(() => share(page)).toBe(1);
  });

  // 찾은 것의 상자에 가려진 곳이 들지 않는 것들. 점의 둘레를 빼므로 가린 것보다 점 사이의 거리의 반만큼 넓게 빠진다.
  const boxless = {
    '작은 것이 ::after로 그린 것':
      '<style>#over i{position:fixed;left:430px;top:300px;width:4px;height:4px}#over i::after{content:"";position:absolute;left:0;top:0;width:300px;height:160px;background:#444}</style><i></i>',
    '상자 밖으로 흐른 글':
      '<p style="position:fixed;left:430px;top:300px;width:300px;height:4px;margin:0;font:40px/40px monospace;word-break:break-all;background:#444">MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM</p>',
    '크기 없는 자리에 단 shadow root':
      '<template><div style="position:absolute;width:300px;height:160px;background:#444"></div></template><span style="position:fixed;left:430px;top:300px;width:0;height:0"></span>',
  };
  for (const [name, html] of Object.entries(boxless))
    test(name, async ({ page }) => {
      await openBench(page);
      const cover = await page.evaluate((code) => {
        const over = document.createElement('div');
        over.id = 'over';
        over.innerHTML = code;
        const host = over.querySelector('span');
        host
          ?.attachShadow({ mode: 'open' })
          .append(over.querySelector('template')!.content.cloneNode(true));
        document.body.append(over);
        const text = over.querySelector('p');
        const range = document.createRange();
        if (text) range.selectNodeContents(text);
        const r = text ? range.getBoundingClientRect() : new DOMRect(430, 300, 300, 160);
        return { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
      }, html);
      expect(size(cover)).toBeGreaterThan(280 * 150);
      await open(page, 2);
      await page.waitForTimeout(1_500);
      const photo = await rect(page, '.zs-content');
      const part = (grow: number) =>
        overlap(photo, {
          left: cover.left - grow,
          top: cover.top - grow,
          right: cover.right + grow,
          bottom: cover.bottom + grow,
        }) / size(photo);
      expect(part(0)).toBeGreaterThan(0.07);
      expect(await share(page)).toBeLessThanOrEqual(1 - part(0));
      expect(await share(page)).toBeGreaterThan(1 - part(64) - 0.02);
      await page.evaluate(() => document.getElementById('over')!.remove());
      await expect.poll(() => share(page)).toBe(1);
    });

  // 사진 전체를 보았는지는 이 비율이 1인지로 안다. 점이 어디에서 시작하는지는 사진을 여는 때마다 다르다.
  for (const frame of [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ])
    test(`상자 밖으로 흐른 글이 덮은 동안에는 언제 열어도 전체를 본 것이 아니다 (${frame.width})`, async ({
      page,
    }) => {
      await openBench(page, frame);
      const cover = await page.evaluate((code) => {
        const over = document.createElement('div');
        over.id = 'over';
        over.innerHTML = code;
        document.body.append(over);
        const range = document.createRange();
        range.selectNodeContents(over.querySelector('p')!);
        const r = range.getBoundingClientRect();
        return { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
      }, boxless['상자 밖으로 흐른 글']);
      for (let n = 0; n < 6; n++) {
        await open(page, n % 2 ? 1 : 2);
        await page.waitForTimeout(1_500 + n * 70);
        const photo = await rect(page, '.zs-content');
        const hidden = overlap(photo, cover) / size(photo);
        expect(hidden).toBeGreaterThan(0.03);
        expect(await share(page)).toBeLessThanOrEqual(1 - hidden);
      }
      await page.evaluate(() => document.getElementById('over')!.remove());
      await expect.poll(() => share(page)).toBe(1);
    });

  test('두 손가락으로 페이지를 키우면 화면에 남은 부분만 센다', async ({ page }) => {
    await openBench(page);
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 2 });
    const shown = await page.evaluate(() => {
      const v = window.visualViewport!;
      return { scale: v.scale, left: v.offsetLeft, top: v.offsetTop, w: v.width, h: v.height };
    });
    expect(shown.scale).toBe(2);
    await open(page, 2);
    await page.waitForTimeout(1_200);
    const photo = await rect(page, '.zs-content');
    const inside =
      overlap(photo, {
        left: shown.left,
        top: shown.top,
        right: shown.left + shown.w,
        bottom: shown.top + shown.h,
      }) / size(photo);
    expect(inside).toBeLessThan(0.5);
    expect(await share(page)).toBeGreaterThan(inside * 0.85);
    expect(await share(page)).toBeLessThanOrEqual(inside);
    await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 });
    await expect.poll(() => share(page)).toBe(1);
  });
});

for (const ratio of [0.5, 1, 1.5])
  test.describe(`장치 픽셀 비 ${ratio}`, () => {
    test.use({ deviceScaleFactor: ratio });

    test('브라우저를 100%보다 작게 보면 본 배율을 그만큼 낮추고, 크게 보아도 더 쳐주지 않는다', async ({
      page,
    }) => {
      const counted = Math.min(1, ratio);
      await openBench(page);
      expect(await page.evaluate(() => devicePixelRatio)).toBe(ratio);
      await page.evaluate((scale) => window.bench.stage.goTo(scale), counted);
      await expect.poll(() => zoomOf(page)).toBeCloseTo(1, 3);
      await expect
        .poll(async () => (await values(page, counted)).shareSeenAtAskedScale!.share)
        .toBeGreaterThan(0.015);
      const at1 = await values(page, 1);
      expect(at1.devicePixelRatio).toBe(ratio);
      expect(at1.scaleBrowserPixels).toBeCloseTo(counted, 6);
      expect(at1.largestScaleBrowserPixels).toBeCloseTo(counted, 6);
      if (ratio < 1) expect(at1.shareSeenAtAskedScale!.share).toBe(0);
      else expect(at1.shareSeenAtAskedScale!.share).toBe(at1.shareSeenAtThisScale);
      expect((await values(page, 1.1)).shareSeenAtAskedScale!.share).toBe(0);
      // 필요한 배율로 가면 그 배율로 센다
      await page.evaluate(() => window.bench.stage.goTo(1));
      await expect.poll(() => zoomOf(page)).toBeCloseTo(1 / counted, 3);
      expect((await values(page)).scaleBrowserPixels).toBeCloseTo(1, 6);
      await expect
        .poll(async () => (await values(page, 1)).shareSeenAtAskedScale!.share)
        .toBeGreaterThan(0.005);
    });

    test('도구 막대의 배율은 본 것으로 치는 배율이고, 100% 단추와 Shift+0은 goTo(1)과 같은 보기로 간다', async ({
      page,
    }) => {
      const one = 1 / Math.min(1, ratio);
      await openBench(page);
      const label = page.locator('.zs-zoom');
      const button = page.getByRole('button', { name: '100%', exact: true });
      const place = () => rect(page, '.zs-content');
      const fit = () => page.evaluate(() => window.bench.stage.fit());
      const fitted = (await values(page)).scaleBrowserPixels!;
      expect(await label.innerText()).toBe(`${Math.floor(fitted * 100)}%`);
      await expect(button).toHaveAttribute(
        'title',
        `원본 픽셀 하나를 ${ratio < 1 ? '모니터' : '브라우저'} 픽셀 하나로 보기 (Shift+0)`,
      );
      await page.evaluate(() => window.bench.stage.goTo(1));
      await expect(label).toHaveText('100%');
      await expect(label).toHaveAttribute('aria-label', '배율 100%');
      await expect(button).toHaveAttribute('aria-pressed', 'true');
      const wanted = await place();
      expect(await zoomOf(page)).toBeCloseTo(one, 3);
      for (const go of [() => button.click(), () => page.keyboard.press('Shift+0')]) {
        await fit();
        await expect(button).toHaveAttribute('aria-pressed', 'false');
        await go();
        await expect(label).toHaveText('100%');
        expect(await place()).toEqual(wanted);
      }
      // 두 번 누르기도 같은 100%와 맞춤을 오간다
      await fit();
      await viewport(page).dblclick();
      await expect(label).toHaveText('100%');
      await viewport(page).dblclick();
      await expect.poll(async () => (await values(page)).scaleBrowserPixels).toBeCloseTo(fitted, 6);
      // 도구 막대가 150%라고 할 때까지 누른 사람은 1.5배로 본 것이다
      await button.click();
      await page.getByRole('button', { name: '확대', exact: true }).click();
      await expect(label).toHaveText('150%');
      expect((await values(page)).scaleBrowserPixels).toBeCloseTo(1.5, 6);
      await expect
        .poll(async () => (await values(page, 1.5)).shareSeenAtAskedScale!.share)
        .toBeGreaterThan(0.002);
      await page.keyboard.press('-');
      await page.keyboard.press('-');
      await expect(label).toHaveText('66%');
      // 휠은 어느 배율에나 멈춘다: 100%에 조금 못 미친 배율을 100%라고 하지 않는다
      await page.evaluate(() => window.bench.stage.goTo(0.996));
      await expect(label).toHaveText('99%');
      await page.evaluate(() => window.bench.stage.goTo(4 / 3));
      await expect(label).toHaveText('133%');
    });
  });

// 1061픽셀보다 좁으면 사진 칸을 창 안에 두는 배치가 끝나 페이지가 스크롤되고, 사진이 머리와 탭 아래로 들어간다
for (const [over, other] of [
  ['header.top', '.op-tabs'],
  ['.op-tabs', 'header.top'],
] as const)
  test(`${over}: 스크롤해도 위에 남는 이것 아래로 들어간 부분은 세지 않는다`, async ({ page }) => {
    const heading = await openReview(page, { width: 1000, height: 700 });
    // 하나씩 본다: 다른 하나는 치운다
    await page.locator(other).evaluate((e) => (e.style.visibility = 'hidden'));
    const seen = async () =>
      Number(await page.locator('.review .zs').getAttribute('data-share-seen'));
    await expect.poll(seen).toBeGreaterThan(0);
    const before = await heading.innerText();
    await viewport(page).focus();
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(before);
    // 사진의 위쪽 60픽셀이 이것 아래에 오게 한다. 새 사진은 이제부터 센다.
    const slide = () =>
      page.evaluate((selector) => {
        const [bar, photo] = [selector, '.zs-content'].map((s) =>
          document.querySelector(s)!.getBoundingClientRect(),
        );
        scrollBy(0, photo!.top - (bar!.bottom - 60));
      }, over);
    await slide();
    await page.keyboard.press('[');
    await expect(heading).toHaveText(before);
    await slide();
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(before);
    await slide();
    await page.waitForTimeout(1_500);
    const [bar, photo] = [await rect(page, over), await rect(page, '.zs-content')];
    const height = photo.bottom - photo.top;
    const hidden = (bar.bottom - Math.max(photo.top, bar.top)) / height;
    expect(hidden).toBeGreaterThan(0.05);
    const below = Math.max(0, photo.bottom - 700) / height;
    // 가장자리 반올림의 여유(반 픽셀)가 위아래에 있다
    expect(await seen()).toBeLessThanOrEqual(1 - hidden - below + 1 / height);
    expect(await seen()).toBeGreaterThan(1 - hidden - below - 0.06);
  });

test('좁은 창에서 도우미가 막과 함께 사진 위에 떠 있는 동안에는 본 것으로 세지 않는다', async ({
  page,
}) => {
  // 1366 화면을 125%로 볼 때의 창
  const heading = await openReview(page, { width: 1092, height: 614 });
  const seen = () => page.locator('.zs').getAttribute('data-share-seen');
  await expect.poll(async () => Number(await seen())).toBeGreaterThan(0);
  await page.locator('.assistant-toggle').click();
  await expect(page.locator('.ap-scrim')).toBeVisible();
  const before = await heading.innerText();
  await viewport(page).focus();
  await page.keyboard.press(']');
  await expect(heading).not.toHaveText(before);
  await page.waitForTimeout(1_500);
  expect(await seen()).toBe('0.0000');
  await page.locator('.assistant-toggle').click();
  await expect(page.locator('.ap-scrim')).toHaveCount(0);
  await expect.poll(async () => Number(await seen())).toBeGreaterThan(0);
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
    await openMaskEditor(page);
    await expect.poll(() => zoomOf(page)).toBeGreaterThan(0);
    const scales = await cornersAtEveryScale(page);
    // 견본 사진이 작아 맞춤이 이미 100%보다 크다
    expect(scales.length).toBeGreaterThan(5);
    expect(scales.at(-1)).toBe(32);
  });
});

test.describe('받지 못한 원본의 안내는 어느 화면에서도 잘리지 않는다', () => {
  const reach: Record<string, (page: Page) => Promise<unknown>> = {
    '첫 확인': (page) => openReview(page),
    '두 사람 확인': openSecondCheck,
    '박스 편집기': (page) => page.goto('/p/recent-bracket/data?fake=fast'),
    '영역 편집기': openMaskEditor,
  };
  for (const [name, go] of Object.entries(reach))
    test(name, async ({ page }) => {
      // 견본 사진은 원본을 받지 못하는 일이 없으므로, 실제 부품이 그린 안내와 단추를 이 화면의 도구 막대에 옮겨 놓는다
      const net: Net = { tiles: 'one' };
      await openBench(page, undefined, net);
      await open(page, 3);
      const markup = () =>
        page.evaluate(() => {
          const said = document.querySelector('.zs-original')!;
          return said.outerHTML + said.nextElementSibling!.outerHTML;
        });
      await page.evaluate(() => window.bench.stage.goTo(1));
      await expect(page.locator('.zs-original')).toContainText('원본 미수신');
      const said = [await markup()];
      await page.evaluate(() => window.bench.stage.goTo(1, { x: 0, y: 0, w: 10, h: 10 }));
      await expect(page.locator('.zs-original')).toContainText('원본 일부 미수신');
      said.push(await markup());

      await page.setViewportSize({ width: 1366, height: 768 });
      await go(page);
      await expect.poll(() => zoomOf(page)).toBeGreaterThan(0);
      for (const [width, height] of [
        [1092, 614],
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(300);
        for (const html of said) {
          const found = await page.locator('.zs-toolbar').evaluate((bar, code) => {
            const top = () => document.querySelector('.zs-viewport')!.getBoundingClientRect().top;
            const before = top();
            bar.querySelector('.zs-coord')!.insertAdjacentHTML('beforebegin', code);
            const text = bar.querySelector<HTMLElement>('.zs-original')!;
            const button = text.nextElementSibling as HTMLElement;
            const [edge, last] = [bar.getBoundingClientRect(), button.getBoundingClientRect()];
            const out = {
              cut: text.scrollWidth - text.clientWidth,
              inside: last.right <= edge.right && last.bottom <= edge.bottom,
              moved: Math.round(top() - before),
            };
            text.remove();
            button.remove();
            return out;
          }, html);
          expect(found, `${width}`).toEqual({ cut: 0, inside: true, moved: 0 });
        }
      }
    });
});

test('원본 조각이 오는 동안만 받는 중으로 기록한다', async ({ page }) => {
  let release!: () => void;
  const hold = new Promise<void>((done) => (release = done));
  await openBench(page, undefined, { hold });
  await page.evaluate(() => window.bench.stage.goTo(1));
  await expect(page.locator('.zs-tile').first()).toBeAttached();
  expect((await values(page)).originalNotSeen).toBe('loading');
  release();
  await expect.poll(async () => (await values(page)).originalNotSeen).toBeNull();
});
