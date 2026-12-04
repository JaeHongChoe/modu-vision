// 실제 데이터로 세 여정을 걷고 무거운 경우를 잰다. 개발 서버 전용 (scripts/audit/serve.sh start 뒤).
//   node scripts/audit/walk.ts <단계...>
// 단계: upload bin move train result kinds detection shots
// 환경: AUDIT_WEB(기본 http://127.0.0.1:15174), AUDIT_DATA(사진 폴더 뿌리), AUDIT_DIR(결과: measure-*.json, shots/)
// 결과 사진은 실제 고객 데이터가 담기므로 서버의 AUDIT_DIR 밖으로 옮기지 않는다.
import { chromium, type Browser, type Page } from '@playwright/test';
import { mkdirSync, readFileSync, writeFileSync, existsSync, readdirSync, linkSync } from 'node:fs';
import { join } from 'node:path';
import { chooseTask } from '../../e2e/home';

const WEB = process.env.AUDIT_WEB ?? 'http://127.0.0.1:15174';
const DATA = process.env.AUDIT_DATA ?? `${process.env.MV_DATA}/datasets/private-a`;
const DIR = process.env.AUDIT_DIR ?? `${process.env.TMPDIR}/audit`;
const TAG = process.env.AUDIT_TAG ?? 'before';
const SHOTS = join(DIR, `shots-${TAG}`);
mkdirSync(SHOTS, { recursive: true });
const STATE = join(DIR, 'state.json');
const state: Record<string, string> = existsSync(STATE)
  ? JSON.parse(readFileSync(STATE, 'utf8'))
  : {};
const save = () => writeFileSync(STATE, JSON.stringify(state, null, 2));
const out: Record<string, unknown> = {};
const now = () => performance.now();
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** AUDIT_MASK=1: 사진을 감춘 채 찍는다 (화면 배치만 보이고 고객 사진은 담기지 않는다). */
const MASK = process.env.AUDIT_MASK === '1';
async function context(browser: Browser, opts: Parameters<Browser['newContext']>[0] = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, ...opts });
  if (MASK)
    await ctx.addInitScript(() => {
      const css = 'img{opacity:0 !important}';
      const add = () => {
        const st = document.createElement('style');
        st.textContent = css;
        document.head.appendChild(st);
      };
      if (document.head) add();
      else document.addEventListener('DOMContentLoaded', add);
    });
  return ctx;
}

const VIEWPORTS = [
  { name: '1440', width: 1440, height: 900 },
  { name: '1280', width: 1280, height: 720 },
  { name: '1024', width: 1024, height: 768 },
  { name: '820', width: 820, height: 1180 },
  { name: '390', width: 390, height: 844 },
] as const;

async function shotAll(
  browser: Browser,
  name: string,
  path: string,
  prep?: (p: Page) => Promise<void>,
) {
  for (const vp of VIEWPORTS)
    for (const scheme of ['light', 'dark'] as const) {
      const ctx = await context(browser, {
        viewport: vp,
        colorScheme: scheme,
        deviceScaleFactor: 1,
      });
      const p = await ctx.newPage();
      await p.goto(`${WEB}${path}`);
      await p.getByRole('heading', { level: 1 }).first().waitFor({ timeout: 60_000 });
      await sleep(1200);
      if (prep) await prep(p);
      await p.screenshot({
        path: join(SHOTS, `${name}-${vp.name}-${scheme}.png`),
        fullPage: vp.name !== '1440' ? false : true,
      });
      if (vp.name === '390')
        await p.screenshot({
          path: join(SHOTS, `${name}-${vp.name}-${scheme}-full.png`),
          fullPage: true,
        });
      await ctx.close();
    }
}

/** 긴 작업(>50ms)과 프레임 간격을 기록하는 관찰자 */
async function instrument(p: Page) {
  await p.addInitScript(() => {
    const w = window as unknown as { __long: number[] };
    w.__long = [];
    try {
      new PerformanceObserver((l) =>
        l.getEntries().forEach((e) => w.__long.push(e.duration)),
      ).observe({
        type: 'longtask',
        buffered: true,
      });
    } catch {
      /* 지원 안 함 */
    }
  });
}
const longTasks = (p: Page) =>
  p.evaluate(() => {
    const w = window as unknown as { __long: number[] };
    const l = w.__long.splice(0);
    return {
      count: l.length,
      totalMs: Math.round(l.reduce((a, b) => a + b, 0)),
      maxMs: Math.round(Math.max(0, ...l)),
    };
  });

/** 페이지를 일정 속도로 끝까지 굴리며 프레임 간격을 잰다. */
async function scrollFrames(p: Page, selector?: string) {
  return p.evaluate(async (sel) => {
    const el = sel ? (document.querySelector(sel) as HTMLElement) : document.scrollingElement!;
    const max = el.scrollHeight - el.clientHeight;
    el.scrollTop = 0;
    const gaps: number[] = [];
    let last = performance.now();
    await new Promise<void>((done) => {
      const step = (t: number) => {
        gaps.push(t - last);
        last = t;
        el.scrollTop += 40;
        if (el.scrollTop >= max - 1 || gaps.length > 2000) done();
        else requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
    gaps.shift();
    gaps.sort((a, b) => a - b);
    const q = (x: number) =>
      Math.round(gaps[Math.min(gaps.length - 1, Math.floor(gaps.length * x))] ?? 0);
    return {
      frames: gaps.length,
      scrollPx: max,
      p50: q(0.5),
      p95: q(0.95),
      max: Math.round(gaps.at(-1) ?? 0),
      over50: gaps.filter((g) => g > 50).length,
    };
  }, selector);
}

/** 칸마다 '모두 보기'를 누른다. 실제 백엔드에서는 서버에서 이어 받으므로 하나씩 끝나기를 기다린다. */
async function expandAll(p: Page) {
  const more = p.locator('.bin-more .btn.ghost');
  for (let n = await more.count(); n > 0; n = await more.count()) {
    await more.first().click();
    await p.waitForFunction(
      (before) => document.querySelectorAll('.bin-more .btn.ghost').length < before,
      n,
      { timeout: 120_000 },
    );
  }
}

async function createProject(p: Page, task: string, name: string) {
  await p.goto(WEB);
  await chooseTask(p, task);
  await p.getByLabel('프로젝트 이름').fill(name);
  await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await p.waitForURL(/\/p\/[^/]+\/data$/);
  return /\/p\/([^/]+)\//.exec(p.url())![1]!;
}

async function pickFolder(p: Page, dir: string, button = /폴더 선택|사진 더 넣기|폴더 고르기/) {
  const chooser = p.waitForEvent('filechooser');
  await p.locator('#main').getByRole('button', { name: button }).first().click();
  await (await chooser).setFiles(dir);
}

const phases: Record<string, (b: Browser) => Promise<void>> = {
  async upload(browser) {
    const ctx = await context(browser);
    const p = await ctx.newPage();
    await instrument(p);
    const id = await createProject(p, '양품/불량 분류', `세라믹 양품불량 ${TAG}`);
    state.goodbad = id;
    save();
    const progress: string[] = [];
    const t0 = now();
    await pickFolder(p, join(DATA, 'classification'));
    const tPicked = now();
    // 진행 문구를 0.25초마다 기록한다.
    let done = false;
    const poll = (async () => {
      while (!done) {
        const t = await p
          .locator('#main')
          .innerText()
          .catch(() => '');
        const m = /업로드[^\n]*\n?[^\n]*\d+ \/ (\d+|\?)장[^\n]*|\d+ \/ (\d+|\?)장[^\n]*/.exec(t);
        if (m && progress.at(-1) !== m[0]) progress.push(`${Math.round(now() - t0)}ms ${m[0]}`);
        await sleep(250);
      }
    })();
    await p.locator('[id^="bin-"]').first().waitFor({ timeout: 600_000 });
    const tBins = now();
    done = true;
    await poll;
    await p.screenshot({ path: join(SHOTS, 'upload-done-1440.png') });
    out.upload = {
      files: 438,
      pickToChooserMs: Math.round(tPicked - t0),
      pickToBinsVisibleMs: Math.round(tBins - t0),
      progressSamples: progress.filter((_, i) => i % 8 === 0).slice(0, 40),
      longTasks: await longTasks(p),
    };
    await ctx.close();
  },

  async bin(browser) {
    const res: Record<string, unknown> = {};
    // run1·2: 그대로, run3: CPU 4배 느리게 (현장 사무용 PC에 가깝게)
    for (const run of [1, 2, 3]) {
      const ctx = await context(browser);
      const p = await ctx.newPage();
      await instrument(p);
      if (run === 3) {
        const cdp = await ctx.newCDPSession(p);
        await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
      }
      const t0 = now();
      await p.goto(`${WEB}/p/${state.goodbad}/data`);
      await p.locator('[id^="bin-"] .thumb').first().waitFor({ timeout: 120_000 });
      const tFirst = now();
      // 펼치기 단추가 있으면 누른다 (406장 모두 보이게)
      const more = p.locator('.thumb.more, .bin-more .btn.ghost');
      let tExpand = 0;
      if (await more.count()) {
        const te = now();
        await expandAll(p);
        await p.waitForFunction(
          () => document.querySelectorAll('[id^="bin-"] .thumb').length > 300,
        );
        tExpand = now() - te;
      }
      const thumbs = await p.locator('[id^="bin-"] .thumb').count();
      // 섬네일 이미지가 모두 받아질 때까지
      const tImg0 = now();
      await p.waitForFunction(
        () =>
          // 화면에 보이는 섬네일만 (지연 로딩이면 화면 밖 사진은 아직 받지 않는 것이 정상)
          [...document.querySelectorAll('[id^="bin-"] .thumb img')].every((i) => {
            const r = i.getBoundingClientRect();
            return r.bottom <= 0 || r.top >= innerHeight || (i as HTMLImageElement).complete;
          }),
        undefined,
        { timeout: 180_000 },
      );
      const tImgs = now() - tImg0;
      // 상호작용: 사진 하나 누른 뒤 선택 표시까지
      const tc = now();
      await p.locator('[id^="bin-"] .thumb').nth(5).click();
      await p.locator('.selbar').waitFor();
      const tClick = now() - tc;
      await p.keyboard.press('Escape');
      const lt = await longTasks(p);
      const frames = await scrollFrames(p);
      const domNodes = await p.evaluate(() => document.getElementsByTagName('*').length);
      const heap = await p.evaluate(
        () =>
          (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory
            ?.usedJSHeapSize ?? 0,
      );
      const thumbnailRequests = await p.evaluate(
        () =>
          performance.getEntriesByType('resource').filter((e) => e.name.includes('/thumbnail'))
            .length,
      );
      res[`run${run}`] = {
        thumbnailRequests,
        navToFirstThumbMs: Math.round(tFirst - t0),
        expandAllMs: Math.round(tExpand),
        thumbsInDom: thumbs,
        imagesCompleteAfterMs: Math.round(tImgs),
        clickToSelectedMs: Math.round(tClick),
        longTasks: lt,
        scroll: frames,
        domNodes,
        heapMB: Math.round(heap / 1e6),
      };
      if (run === 1)
        await p.screenshot({ path: join(SHOTS, 'bin-expanded-1440.png'), fullPage: false });
      await ctx.close();
    }
    out.bin = res;
  },

  /** CPU 4배 느리게, 406장을 모두 펼친 칸에서 사진 10장을 차례로 누를 때 선택 표시까지 걸린 시간 */
  async clicks(browser) {
    const ctx = await context(browser);
    const p = await ctx.newPage();
    await p.goto(`${WEB}/p/${state.goodbad}/data`);
    await p.locator('[id^="bin-"] .thumb').first().waitFor({ timeout: 120_000 });
    await expandAll(p);
    await sleep(1500);
    const cdp = await ctx.newCDPSession(p);
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await instrument(p);
    const times: number[] = [];
    const thumbs = p.locator('[id^="bin-"] button.thumb');
    for (let i = 0; i < 10; i++) {
      const t = await thumbs.nth(i * 3).evaluate(
        (el) =>
          new Promise<number>((done) => {
            const t0 = performance.now();
            (el as HTMLButtonElement).click();
            const check = () =>
              el.getAttribute('aria-pressed') === 'true'
                ? requestAnimationFrame(() => done(performance.now() - t0))
                : requestAnimationFrame(check);
            check();
          }),
      );
      times.push(Math.round(t));
    }
    times.sort((a, b) => a - b);
    out.clicks = { cpu4x: true, msSorted: times, median: times[5] };
    await ctx.close();
  },

  async move(browser) {
    const ctx = await context(browser);
    const p = await ctx.newPage();
    await instrument(p);
    await p.goto(`${WEB}/p/${state.goodbad}/data`);
    const okBin = p.locator('[id="bin-l:ok"]');
    await okBin.locator('.thumb').first().waitFor({ timeout: 120_000 });
    const res: Record<string, unknown> = {};
    // 30장 고르기: 누를 때마다 (shift 범위 선택이 있으면 그걸 쓴다)
    const tSel = now();
    for (let i = 0; i < 30; i++) await okBin.locator('button.thumb').nth(i).click();
    res.select30ByClickMs = Math.round(now() - tSel);
    const tMove = now();
    await p.locator('.selbar').getByRole('button', { name: /ng/ }).first().click();
    await p.locator('.selbar').waitFor({ state: 'detached', timeout: 300_000 });
    res.toastAfterMove = await p.locator('.toast').allInnerTexts();
    res.move30Ms = Math.round(now() - tMove);
    await p.screenshot({ path: join(SHOTS, 'after-move-1440.png') });
    // 되돌린다
    const ngBin = p.locator('[id="bin-l:ng"]');
    const ngMore = ngBin.locator('.thumb.more, .bin-more .btn.ghost');
    if (await ngMore.count()) await ngMore.first().click();
    const thumbs = ngBin.locator('button.thumb[aria-label]');
    const n = await thumbs.count();
    const tSel2 = now();
    await thumbs.nth(n - 30).click();
    await thumbs
      .nth(n - 1)
      .click({ modifiers: ['Shift'] })
      .catch(async () => {
        for (let i = n - 29; i < n; i++) await thumbs.nth(i).click();
      });
    res.select30Back = Math.round(now() - tSel2);
    const tBack = now();
    await p.locator('.selbar').getByRole('button', { name: /→ ok/ }).click();
    await p.locator('.selbar').waitFor({ state: 'detached', timeout: 300_000 });
    res.moveBack30Ms = Math.round(now() - tBack);
    res.longTasks = await longTasks(p);
    out.move = res;
    await ctx.close();
  },

  async train(browser) {
    const ctx = await context(browser);
    const p = await ctx.newPage();
    await p.goto(`${WEB}/p/${state.goodbad}/train`);
    await p.getByRole('heading', { level: 1 }).waitFor();
    await p.screenshot({ path: join(SHOTS, 'train-ready-1440.png'), fullPage: true });
    const t0 = now();
    await p.locator('#main').getByRole('button', { name: '학습 시작' }).click();
    await sleep(15000);
    await p.screenshot({ path: join(SHOTS, 'train-running-1440.png'), fullPage: true });
    await p.waitForURL(/\/result/, { timeout: 3_600_000 });
    out.train = { startToResultMs: Math.round(now() - t0) };
    await ctx.close();
  },

  async result(browser) {
    const ctx = await context(browser);
    const p = await ctx.newPage();
    const t0 = now();
    await p.goto(`${WEB}/p/${state.goodbad}/result`);
    await p.getByRole('heading', { level: 1 }).waitFor({ timeout: 120_000 });
    const tl = now() - t0;
    await sleep(1500);
    await p.screenshot({ path: join(SHOTS, 'result-1440.png'), fullPage: true });
    const ng = readdirSync(join(DATA, 'classification/ng')).find((f) => f.endsWith('.jpg'))!;
    const tj = now();
    const chooser = p.waitForEvent('filechooser').catch(() => null);
    const pickBtn = p.getByRole('button', { name: /사진 선택/ });
    if (await pickBtn.count()) {
      await pickBtn.click();
      await (await chooser)?.setFiles(join(DATA, 'classification/ng', ng));
    } else {
      const bytes = readFileSync(join(DATA, 'classification/ng', ng)).toString('base64');
      await p.locator('#testdrop').evaluate((el, b64) => {
        const file = new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], 'new.jpg', {
          type: 'image/jpeg',
        });
        const dt = new DataTransfer();
        dt.items.add(file);
        el.dispatchEvent(
          new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }),
        );
      }, bytes);
    }
    await p
      .locator('#testres .result, #testres [role="alert"]')
      .last()
      .waitFor({ timeout: 120_000 });
    await p.waitForFunction(
      () => !document.querySelector('#testres')?.textContent?.includes('판정 중'),
    );
    out.result = {
      loadMs: Math.round(tl),
      judgeMs: Math.round(now() - tj),
      judgeText: (await p.locator('#testres').innerText()).slice(0, 200),
      wrongGroups: await p
        .locator('.wrong-group')
        .evaluateAll((g) =>
          g.map((x) => `${x.getAttribute('aria-label')}: ${x.querySelectorAll('.wrong').length}`),
        ),
    };
    await p.screenshot({ path: join(SHOTS, 'result-judged-1440.png'), fullPage: true });
    await ctx.close();
  },

  async kinds(browser) {
    // 결함 종류(Crack/Bow)를 주로 가진 사진과 양품으로 종류 분류 폴더를 만든다 (서버 임시 폴더, 심볼릭 링크).
    const src = join(DATA, 'labelme/합친 레이어');
    const root = join(DIR, 'kinds-data', '세라믹_종류');
    if (!existsSync(root)) {
      for (const k of ['Crack', 'Bow', '양품']) mkdirSync(join(root, k), { recursive: true });
      for (const f of readdirSync(src).filter((x) => x.endsWith('.json'))) {
        const j = JSON.parse(readFileSync(join(src, f), 'utf8')) as {
          shapes: { label: string }[];
          imagePath: string;
        };
        const c = j.shapes.filter((s) => s.label === 'Crack').length;
        const b = j.shapes.filter((s) => s.label === 'Bow').length;
        const img = f.replace(/\.json$/, '.jpg');
        if (!existsSync(join(src, img))) continue;
        linkSync(join(src, img), join(root, c >= b ? 'Crack' : 'Bow', img));
      }
      for (const f of readdirSync(join(DATA, 'classification/ok')).slice(0, 60))
        linkSync(join(DATA, 'classification/ok', f), join(root, '양품', f));
    }
    const ctx = await context(browser);
    const p = await ctx.newPage();
    const id = await createProject(p, '종류 분류', `세라믹 종류 ${TAG}`);
    state.kinds = id;
    save();
    const t0 = now();
    await pickFolder(p, join(DIR, 'kinds-data', '세라믹_종류'));
    await p.locator('[id^="bin-"]').first().waitFor({ timeout: 600_000 });
    out.kinds = { uploadMs: Math.round(now() - t0) };
    await sleep(1500);
    await p.screenshot({ path: join(SHOTS, 'kinds-data-1440.png'), fullPage: true });
    await p.goto(`${WEB}/p/${id}/train`);
    await p.locator('#main').getByRole('button', { name: '학습 시작' }).click();
    const tt = now();
    await p.waitForURL(/\/result/, { timeout: 3_600_000 });
    (out.kinds as Record<string, number>).trainMs = Math.round(now() - tt);
    await p.getByRole('heading', { level: 1 }).waitFor();
    await sleep(1500);
    await p.screenshot({ path: join(SHOTS, 'kinds-result-1440.png'), fullPage: true });
    await ctx.close();
  },

  async detection(browser) {
    const src = join(DATA, 'labelme/합친 레이어');
    const folder = join(DIR, 'det-data', '세라믹_위치');
    const jsons = readdirSync(src)
      .filter((x) => x.endsWith('.json'))
      .slice(0, 24);
    if (!existsSync(folder)) {
      mkdirSync(folder, { recursive: true });
      for (const f of jsons)
        linkSync(
          join(src, f.replace(/\.json$/, '.jpg')),
          join(folder, f.replace(/\.json$/, '.jpg')),
        );
    }
    const ctx = await context(browser);
    const p = await ctx.newPage();
    await instrument(p);
    const id = await createProject(p, '불량 위치 검출', `세라믹 위치 ${TAG}`);
    state.detection = id;
    save();
    const t0 = now();
    const chooser = p.waitForEvent('filechooser');
    await p
      .locator('#main')
      .getByRole('button', { name: /사진 더 넣기|폴더 선택/ })
      .first()
      .click();
    await (await chooser).setFiles(readdirSync(folder).map((f) => join(folder, f)));
    await p.locator('.stage').waitFor({ timeout: 600_000 });
    const res: Record<string, unknown> = { uploadMs: Math.round(now() - t0) };
    await sleep(1000);
    await p.screenshot({ path: join(SHOTS, 'det-empty-1440.png'), fullPage: true });
    // 불량 종류 두 개
    for (const cls of ['Crack', 'Bow']) {
      const add = p.getByRole('button', { name: '불량 종류 추가' });
      if (!(await add.count())) break;
      await add.click();
      await p.getByLabel('불량 종류 이름').fill(cls);
      await p.getByLabel('불량 종류 이름').press('Enter');
      await sleep(800);
    }
    // 사진마다 LabelMe 다각형의 둘레 상자를 마우스로 그린다
    const drawn: number[] = [];
    for (let i = 0; i < 20; i++) {
      const name = await p.locator('.stage img').first().getAttribute('alt');
      const json = jsons.find((j) => name?.includes(j.replace(/\.json$/, '')));
      const st = await p.locator('.stage').boundingBox();
      const tPhoto = now();
      if (json && st) {
        const j = JSON.parse(readFileSync(join(src, json), 'utf8')) as {
          imageWidth: number;
          imageHeight: number;
          shapes: { label: string; points: number[][] }[];
        };
        for (const s of j.shapes.slice(0, 3)) {
          await p
            .getByRole('button', { name: s.label, exact: true })
            .first()
            .click()
            .catch(() => undefined);
          const xs = s.points.map((q) => q[0]!),
            ys = s.points.map((q) => q[1]!);
          const x0 = st.x + (Math.min(...xs) / j.imageWidth) * st.width,
            y0 = st.y + (Math.min(...ys) / j.imageHeight) * st.height;
          const x1 = st.x + (Math.max(...xs) / j.imageWidth) * st.width,
            y1 = st.y + (Math.max(...ys) / j.imageHeight) * st.height;
          if (x1 - x0 < 4 || y1 - y0 < 4) continue;
          await p.mouse.move(x0, y0);
          await p.mouse.down();
          await p.mouse.move(x1, y1, { steps: 4 });
          await p.mouse.up();
          await p.waitForFunction(() => !document.querySelector('.stage[aria-busy="true"]'));
          await sleep(300);
        }
      } else {
        await p.getByRole('button', { name: '불량 없음' }).click();
      }
      drawn.push(Math.round(now() - tPhoto));
      if (i === 3)
        await p.screenshot({ path: join(SHOTS, 'det-drawing-1440.png'), fullPage: true });
      await p.getByRole('button', { name: /다음 사진/ }).click();
      await sleep(300);
    }
    res.perPhotoMs = drawn;
    res.longTasks = await longTasks(p);
    out.detection = res;
    await p.screenshot({ path: join(SHOTS, 'det-20-1440.png'), fullPage: true });
    await p.goto(`${WEB}/p/${id}/train`);
    await p.getByRole('heading', { level: 1 }).waitFor();
    await p.screenshot({ path: join(SHOTS, 'det-train-1440.png'), fullPage: true });
    const startBtn = p.locator('#main').getByRole('button', { name: '학습 시작' });
    if (await startBtn.isEnabled()) {
      await startBtn.click();
      const tt = now();
      await p.waitForURL(/\/result/, { timeout: 3_600_000 });
      res.trainMs = Math.round(now() - tt);
      await p.getByRole('heading', { level: 1 }).waitFor({ timeout: 120_000 });
      await sleep(2000);
      await p.screenshot({ path: join(SHOTS, 'det-result-1440.png'), fullPage: true });
    }
    await ctx.close();
  },

  /** 양품 사진으로 이상 영역 찾기: 분류 폴더(ok/·ng/)를 통째로 올려 학습하고 결과 화면을 잰다. */
  async anomaly(browser) {
    const ctx = await context(browser);
    const p = await ctx.newPage();
    await instrument(p);
    const res: Record<string, unknown> = {};
    const id = await createProject(p, '양품 사진으로 이상 영역 찾기', `세라믹 이상 영역 ${TAG}`);
    state.anomaly = id;
    save();
    const t0 = now();
    await pickFolder(p, join(DATA, 'classification'));
    await p
      .locator('#bin-good .count')
      .filter({ hasText: /\d{3}장/ })
      .waitFor({ timeout: 600_000 });
    res.uploadMs = Math.round(now() - t0);
    res.bins = await p.locator('.summary').innerText();
    res.readiness = await p.locator('.footbar').innerText();
    await p.screenshot({ path: join(SHOTS, 'anomaly-data-1440.png'), fullPage: true });
    await p.getByRole('button', { name: /다음: 학습/ }).click();
    await p.getByRole('heading', { level: 1 }).waitFor();
    res.trainScreen = (await p.locator('.recap').innerText()).replace(/\s+/g, ' ');
    const tt = now();
    await p.locator('#main').getByRole('button', { name: '학습 시작' }).click();
    await p.waitForURL(/\/result/, { timeout: 3_600_000 });
    res.trainMs = Math.round(now() - tt);
    const tr = now();
    await p.getByRole('heading', { level: 1 }).waitFor({ timeout: 120_000 });
    await p.locator('.anomaly-review .ph-zoom img').first().waitFor({ timeout: 120_000 });
    res.resultFirstThumbMs = Math.round(now() - tr);
    res.headline = await p.getByRole('heading', { level: 1 }).innerText();
    res.facts = await p.locator('.facts li').allInnerTexts();
    res.advice = await p.locator('.advice').innerText();
    res.groups = await p
      .locator('.anomaly-review .wrong-group')
      .evaluateAll((g) =>
        g.map((x) => `${x.getAttribute('aria-label')}: ${x.querySelectorAll('.ph-zoom').length}`),
      );
    res.thumbnailRequests = await p.evaluate(
      () =>
        performance.getEntriesByType('resource').filter((e) => e.name.includes('/thumbnail'))
          .length,
    );
    // 놓친 불량(없으면 첫 사진)을 크게 보고 이상 영역이 겹쳐질 때까지
    const first = p.locator('.anomaly-review .ph-zoom').first();
    const tz = now();
    await first.click();
    const overlay = p.getByRole('dialog').getByRole('img', { name: '이상 영역 표시' });
    await overlay.waitFor({ timeout: 60_000 });
    await p.waitForFunction(
      () =>
        [...document.querySelectorAll('[role="dialog"] img')].every(
          (i) => (i as HTMLImageElement).complete && (i as HTMLImageElement).naturalWidth > 0,
        ),
      undefined,
      { timeout: 60_000 },
    );
    res.lightboxOverlayMs = Math.round(now() - tz);
    await p.screenshot({ path: join(SHOTS, 'anomaly-lightbox-1440.png') });
    await p.keyboard.press('Escape');
    // 기준 막대를 키보드로 움직여 미리 보기가 바뀌는 시간
    const slider = p.getByRole('slider', { name: '판정 기준' });
    const before = await p.locator('.threshold-preview').innerText();
    const ts = now();
    await slider.focus();
    for (let i = 0; i < 20; i++) await p.keyboard.press('ArrowLeft');
    await p
      .waitForFunction(
        (b) => document.querySelector('.threshold-preview')?.textContent !== b,
        before,
        { timeout: 10_000 },
      )
      .catch(() => undefined);
    res.sliderPreviewMs = Math.round(now() - ts);
    res.previewAfterSlider = await p.locator('.threshold-preview').innerText();
    // 새 사진 한 장 판정
    const ng = readdirSync(join(DATA, 'classification/ng')).find((f) => /\.(jpe?g|png)$/i.test(f))!;
    const tj = now();
    const chooser = p.waitForEvent('filechooser');
    await p.locator('#testdrop').getByRole('button', { name: '사진 선택' }).click();
    await (await chooser).setFiles(join(DATA, 'classification/ng', ng));
    await p
      .locator('.anomaly-judgment, #testres [role="alert"]')
      .first()
      .waitFor({ timeout: 120_000 });
    res.judgeMs = Math.round(now() - tj);
    res.judgeText = (await p.locator('#testres').innerText()).slice(0, 300);
    res.longTasks = await longTasks(p);
    await p.screenshot({ path: join(SHOTS, 'anomaly-result-1440.png'), fullPage: true });
    out.anomaly = res;
    await ctx.close();
  },

  async shots(browser) {
    await shotAll(browser, 's1-start', '/');
    if (state.anomaly) {
      await shotAll(browser, 's2-anomaly', `/p/${state.anomaly}/data`);
      await shotAll(browser, 's4-anomaly', `/p/${state.anomaly}/result`);
    }
    if (state.goodbad) {
      await shotAll(browser, 's2-goodbad', `/p/${state.goodbad}/data`);
      await shotAll(browser, 's3-goodbad', `/p/${state.goodbad}/train`);
      await shotAll(browser, 's4-goodbad', `/p/${state.goodbad}/result`);
    }
    if (state.kinds) await shotAll(browser, 's4-kinds', `/p/${state.kinds}/result`);
    if (state.detection) {
      await shotAll(browser, 's2-det', `/p/${state.detection}/data`);
      await shotAll(browser, 's4-det', `/p/${state.detection}/result`);
    }
    await shotAll(browser, 's0-404', '/nope/nothing');
  },
};

const browser = await chromium.launch();
try {
  for (const name of process.argv.slice(2)) {
    const t = now();
    console.log(`== ${name}`);
    await phases[name]!(browser);
    console.log(`   ${Math.round((now() - t) / 1000)}s`, JSON.stringify(out[name] ?? ''));
  }
} finally {
  await browser.close();
  const file = join(DIR, `measure-${TAG}.json`);
  const prev = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {};
  writeFileSync(file, JSON.stringify({ ...prev, ...out }, null, 2));
}
