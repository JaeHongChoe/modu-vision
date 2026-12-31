// 편집기 상호작용 측정과 캡처 (docs/reviews/ux-interaction-opus.md와 같은 방법: 가짜 어댑터 ?fake=fast, Playwright,
// 1280·820 폭 × 밝게·어둡게). 고치기 전 판과 뒤 판에 같은 스크립트를 돌려 숫자를 비교한다.
//
// 실행 (web/에서, npm run build 뒤):
//   node scripts/audit/editors.ts                       # 이 작업 트리의 dist를 띄워 잰다
//   EDITORS_ROOT=<다른 web 폴더> node scripts/audit/editors.ts   # 고치기 전 판 (그 폴더에서 build 해 둘 것)
//   EDITORS_SHOTS=docs/editors node scripts/audit/editors.ts    # 캡처도 남긴다
// 결과: EDITORS_OUT (기본 $TMPDIR/editors-metrics.json)
import { chromium, type Browser, type Page } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(process.env.EDITORS_ROOT ?? resolve(import.meta.dirname, '../..'));
const PORT = process.env.EDITORS_PORT ?? '4191';
const BASE = `http://127.0.0.1:${PORT}`;
const OUT =
  process.env.EDITORS_OUT ?? resolve(process.env.TMPDIR ?? '/tmp', 'editors-metrics.json');
const SHOTS = process.env.EDITORS_SHOTS ? resolve(process.env.EDITORS_SHOTS) : null;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

const preview = spawn(
  process.execPath,
  [
    resolve(root, 'node_modules/vite/bin/vite.js'),
    'preview',
    '--host',
    '127.0.0.1',
    '--port',
    PORT,
    '--strictPort',
  ],
  { cwd: root, stdio: 'ignore' },
);

async function ready() {
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(BASE)).ok) return;
    } catch {
      /* 아직 */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error('vite preview가 뜨지 않았습니다');
}

const metrics: Record<string, unknown> = {};
const stageOf = (p: Page) => p.getByRole('group', { name: /마우스로 드래그/ });
const positionOf = (p: Page) =>
  p.locator('.det-main .navrow .muted, .det .navrow .muted').first().innerText();
const settle = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** #main의 낱말·단추·입력 수, 높이, 가로 넘침 (검토와 같은 셈) */
async function census(p: Page) {
  return p.evaluate(() => {
    const main = document.querySelector('#main') as HTMLElement;
    const visible = (el: Element) => (el as HTMLElement).offsetParent !== null;
    return {
      words: (main.innerText.match(/\S+/g) ?? []).length,
      buttons: [...main.querySelectorAll('button')].filter(visible).length,
      inputs: [...main.querySelectorAll('input, select, textarea')].filter(visible).length,
      nodes: main.querySelectorAll('*').length,
      height: document.documentElement.scrollHeight,
      hscroll: document.documentElement.scrollWidth > window.innerWidth,
    };
  });
}

async function bracket(p: Page, flags = 'fast') {
  await p.goto(`${BASE}/p/recent-bracket/data?fake=${flags}`);
  await stageOf(p).waitFor();
  await settle(300);
}

async function shot(p: Page, name: string) {
  if (!SHOTS) return;
  await p.screenshot({ path: resolve(SHOTS, `${name}.png`), fullPage: true });
}

/** 박스 하나를 그려 고른 채로 둔다 (옛 판과 새 판 모두 `+ 박스 추가`가 있다) */
async function addBox(p: Page) {
  await p.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  const box = stageOf(p).locator('button.box:not(.proposal)').last();
  await box.waitFor();
  await settle(800);
  await box.focus();
  return box;
}

async function trainedLocation(p: Page) {
  await p.goto(`${BASE}/?fake=fast`);
  await p.locator('.recent-open').nth(2).click();
  await p.getByRole('heading', { level: 1 }).waitFor();
  await p.getByRole('button', { name: '다음: 학습' }).click();
  await p.getByRole('button', { name: '학습 시작', exact: true }).click();
  await p.waitForURL(/\/result$/, { timeout: 60_000 });
  await p.getByRole('button', { name: /사진과 이름표/ }).click();
  await stageOf(p).waitFor();
}

async function measureInput(browser: Browser) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await bracket(p);
  metrics['census:det-editor@1280'] = await census(p);
  const box = await addBox(p);
  const x0 = (await box.boundingBox())!.x;
  await p.keyboard.press('ArrowRight');
  await settle(1200);
  const step = (await box.boundingBox())!.x - x0;
  const x1 = (await box.boundingBox())!.x;
  for (let i = 0; i < 10; i++) await p.keyboard.press('ArrowRight');
  await settle(1500);
  const moved = (await box.boundingBox())!.x - x1;
  const stageW = (await stageOf(p).boundingBox())!.width;
  metrics['nudge'] = {
    stageWidthPx: stageW,
    onePressPx: Math.round(step * 100) / 100,
    tenFastPressesPx: Math.round(moved * 100) / 100,
    applied: step ? Math.round(moved / step) : null,
  };
  // 지운 박스를 Ctrl+Z로
  const count = () => stageOf(p).locator('button.box:not(.proposal)').count();
  await box.focus();
  const before = await count();
  await p.keyboard.press('Delete');
  await settle(800);
  const afterDelete = await count();
  await p.keyboard.press('Control+z');
  await settle(800);
  metrics['undo'] = { before, afterDelete, afterCtrlZ: await count() };
  // 사진 밖에서(초점 없음) ] 와 Shift+N
  await p.locator('h1').click();
  const pos0 = await positionOf(p);
  await p.keyboard.press(']');
  await settle(400);
  const pos1 = await positionOf(p);
  await p.keyboard.press('ArrowRight');
  await settle(300);
  metrics['photoKeys'] = {
    before: pos0,
    afterBracket: pos1,
    afterArrowOutside: await positionOf(p),
  };
  await p.close();
}

async function measureColours(browser: Browser) {
  const out: Record<string, unknown> = {};
  for (const scheme of ['light', 'dark'] as const) {
    const p = await browser.newPage({
      viewport: { width: 1280, height: 900 },
      colorScheme: scheme,
    });
    await bracket(p);
    // 박스가 있는 사진으로 (앞의 14장 중 14번째: 옛 판에는 사진 키가 없어 띠에서 누른다)
    await p.locator('.strip .thumb').nth(13).click();
    await settle(500);
    out[scheme] = await p.evaluate(() => {
      const boxes = [...document.querySelectorAll<HTMLElement>('.stage button.box')];
      return boxes.map((b) => {
        const s = getComputedStyle(b);
        const label = b.querySelector('.bl')?.getBoundingClientRect();
        const r = b.getBoundingClientRect();
        return {
          name: b.getAttribute('aria-label'),
          border: s.borderTopColor,
          shadow: s.boxShadow,
          outline: s.outlineColor + ' ' + s.outlineStyle,
          labelOutside: label ? label.bottom <= r.top + 1 : null,
        };
      });
    });
    await p.close();
  }
  metrics['colours'] = out;
}

async function measurePrelabel(browser: Browser) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await trainedLocation(p);
  await p.locator('.prelabel-panel > summary').click();
  await p.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  const start = p.getByRole('button', { name: /^사전 박스 만들기/ }).first();
  await start.waitFor({ timeout: 30_000 });
  await settle(300);
  const y = async () => (await stageOf(p).boundingBox())!.y + (await p.evaluate(() => scrollY));
  metrics['census:det-prelabel-ready@1280'] = { ...(await census(p)), stageY: await y() };
  // 옛 판은 라디오를 고른 뒤 만든다. 새 판은 권장 한 단추.
  const radio = p.getByRole('radio', { name: /잘못된 박스 사진당 평균 3개 이하/ });
  if (await radio.isVisible()) await radio.check();
  await start.click();
  await p
    .getByText(/사진 \d+장을 처리했습니다/)
    .first()
    .waitFor({ timeout: 30_000 });
  await settle(800);
  metrics['census:det-prelabel@1280'] = { ...(await census(p)), stageY: await y() };
  await p.close();
}

async function measureMany(browser: Browser) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const t0 = Date.now();
  await p.goto(`${BASE}/p/recent-bracket/data?fake=fast,many`);
  await stageOf(p).waitFor({ timeout: 60_000 });
  const openMs = Date.now() - t0;
  const thumbs = await p.locator('.strip .thumb').count();
  await settle(4000);
  metrics['many'] = {
    photos: 5000,
    openMs,
    stripThumbsAtOpen: thumbs,
    stripThumbsAfterLoad: await p.locator('.strip .thumb').count(),
    position: await positionOf(p),
    nodes: await p.evaluate(() => document.querySelectorAll('#main *').length),
  };
  await p.close();
}

/** 바뀐 화면의 캡처: 1280·820 × 밝게·어둡게 */
async function captures(browser: Browser) {
  if (!SHOTS) return;
  const scenes: [string, (p: Page) => Promise<void>][] = [
    ['det-editor', (p) => bracket(p)],
    [
      'det-editor-selected',
      async (p) => {
        await bracket(p);
        await addBox(p);
        await p.keyboard.press('2');
        await settle(600);
      },
    ],
    [
      'det-rotated',
      async (p) => {
        await bracket(p);
        await p.getByRole('radio', { name: '회전 박스' }).check({ force: true });
        const s = (await stageOf(p).boundingBox())!;
        await p.mouse.move(s.x + s.width * 0.3, s.y + s.height * 0.45);
        await p.mouse.down();
        await p.mouse.move(s.x + s.width * 0.62, s.y + s.height * 0.56, { steps: 6 });
        await p.mouse.up();
        await settle(300);
        await p.keyboard.press('Shift+.');
        await settle(600);
      },
    ],
    [
      'det-keys',
      async (p) => {
        await bracket(p);
        await p.getByText('키보드 사용법').click();
        await settle(300);
      },
    ],
    [
      'det-many',
      async (p) => {
        await p.goto(`${BASE}/p/recent-bracket/data?fake=fast,many`);
        await stageOf(p).waitFor();
        await p.getByRole('button', { name: '미확인만', exact: true }).click();
        await settle(1500);
      },
    ],
    [
      'det-empty',
      async (p) => {
        await p.goto(`${BASE}/?fake=fast`);
        await p.getByRole('radio', { name: /^불량 위치 검출/ }).check({ force: true });
        await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
        await p.getByRole('heading', { level: 1 }).waitFor();
        await settle(300);
      },
    ],
    [
      'seg-editor',
      async (p) => {
        await p.goto(`${BASE}/?fake=fast`);
        await p.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
        await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
        await p.getByRole('button', { name: '폴더 선택' }).click();
        await p.getByRole('application', { name: /마스크 편집 영역/ }).waitFor({ timeout: 15_000 });
        await settle(800);
      },
    ],
    [
      'reading-data',
      async (p) => {
        await p.goto(`${BASE}/?fake=fast`);
        await p.getByRole('radio', { name: /^문자 읽기/ }).check({ force: true });
        await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
        await p.getByRole('button', { name: '폴더 선택' }).first().click();
        const canvas = p.getByRole('application');
        await canvas.waitFor({ timeout: 15_000 });
        const b = (await canvas.boundingBox())!;
        await p.mouse.move(b.x + b.width * 0.2, b.y + b.height * 0.3);
        await p.mouse.down();
        await p.mouse.move(b.x + b.width * 0.5, b.y + b.height * 0.45, { steps: 5 });
        await p.mouse.up();
        await settle(400);
      },
    ],
  ];
  for (const width of [1280, 820])
    for (const scheme of ['light', 'dark'] as const)
      for (const [name, go] of scenes) {
        const p = await browser.newPage({ viewport: { width, height: 900 }, colorScheme: scheme });
        try {
          await go(p);
          await shot(p, `${name}-${width}-${scheme}`);
        } catch (e) {
          console.error(`캡처 실패 ${name}-${width}-${scheme}:`, (e as Error).message);
        }
        await p.close();
      }
  // 사전 박스: 학습이 필요해 폭·테마마다 한 번씩
  for (const width of [1280, 820])
    for (const scheme of ['light', 'dark'] as const) {
      const p = await browser.newPage({ viewport: { width, height: 900 }, colorScheme: scheme });
      try {
        await trainedLocation(p);
        await p.locator('.prelabel-panel > summary').click();
        await p.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
        const start = p.getByRole('button', { name: /^사전 박스 만들기/ }).first();
        await start.waitFor({ timeout: 30_000 });
        await settle(300);
        await shot(p, `det-prelabel-ready-${width}-${scheme}`);
        await start.click();
        await p
          .getByText(/사진 \d+장을 처리했습니다/)
          .first()
          .waitFor({ timeout: 30_000 });
        await settle(800);
        await shot(p, `det-prelabel-${width}-${scheme}`);
      } catch (e) {
        console.error(`캡처 실패 det-prelabel-${width}-${scheme}:`, (e as Error).message);
      }
      await p.close();
    }
}

try {
  await ready();
  const browser = await chromium.launch();
  const steps: [string, (b: Browser) => Promise<void>][] = [
    ['input', measureInput],
    ['colours', measureColours],
    ['prelabel', measurePrelabel],
    ['many', measureMany],
    ['captures', captures],
  ];
  for (const [name, run] of steps) {
    try {
      await run(browser);
    } catch (e) {
      metrics[`error:${name}`] = (e as Error).message.split('\n')[0];
    }
  }
  // 820 가로 넘침
  const p = await browser.newPage({ viewport: { width: 820, height: 900 } });
  await bracket(p);
  metrics['census:det-editor@820'] = await census(p);
  await p.close();
  await browser.close();
  writeFileSync(OUT, JSON.stringify(metrics, null, 2));
  console.log(JSON.stringify(metrics, null, 2));
} finally {
  preview.kill();
}
