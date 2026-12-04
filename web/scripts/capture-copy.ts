// 문구·길이 정리 화면의 사진과 측정(본문 낱말 수, 페이지 높이)을 만든다. 가짜 어댑터의 생성 데이터만 쓴다.
// 실행: npm run build 한 뒤  node scripts/capture-copy.ts <출력 폴더> [before|after]
import { chromium, type Page } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const out = resolve(process.argv[2] ?? resolve(root, 'docs/reviews/copy'));
const tag = process.argv[3] ?? 'after';
mkdirSync(out, { recursive: true });
const PORT = process.env.CAPTURE_PORT ?? '4181';
const BASE = `http://127.0.0.1:${PORT}`;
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
const ready = async () => {
  for (let i = 0; i < 50; i++) {
    try {
      if ((await fetch(BASE)).ok) return;
    } catch {
      /* 아직 */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error('preview가 뜨지 않았습니다');
};

const startProject = async (p: Page, kind: RegExp, name: string) => {
  await p.goto(`${BASE}/?fake=fast`);
  await p.getByRole('radio', { name: kind }).check({ force: true });
  await p.getByLabel('프로젝트 이름').fill(name);
  await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await p.waitForURL(/\/data$/);
  await p.getByRole('button', { name: '폴더 선택' }).first().click();
  await p.waitForTimeout(800);
};

const scenes: { name: string; go: (p: Page) => Promise<void> }[] = [
  {
    name: 'advanced-settings',
    go: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/settings?fake=fast`);
      await p.getByRole('heading', { level: 1 }).waitFor();
      await p.waitForTimeout(600);
    },
  },
  {
    name: 'enhancement-tab1',
    go: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/enhancement?fake=fast`);
      await p.getByRole('heading', { level: 1 }).waitFor();
      await p.waitForTimeout(600);
    },
  },
  {
    name: 'enhancement-tab2',
    go: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/enhancement?fake=fast`);
      await p.getByRole('heading', { level: 1 }).waitFor();
      const t = p.getByRole('tab', { name: /사진 쌍 복원 학습/ });
      if (await t.count()) await t.click();
      await p.waitForTimeout(600);
    },
  },
  {
    name: 'impact',
    go: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/result/enhancement?fake=fast`);
      await p.getByRole('heading', { level: 1 }).waitFor();
      await p.waitForTimeout(600);
    },
  },
  {
    name: 'reading-data',
    go: async (p) => {
      await startProject(p, /^문자 읽기/, '로트 번호 읽기');
    },
  },
  {
    name: 'reading-train',
    go: async (p) => {
      await startProject(p, /^문자 읽기/, '로트 번호 읽기');
      const st = p.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
      const b = await st.boundingBox();
      if (b) {
        await p.mouse.move(b.x + b.width * 0.06, b.y + b.height * 0.15);
        await p.mouse.down();
        await p.mouse.move(b.x + b.width * 0.94, b.y + b.height * 0.52, { steps: 5 });
        await p.mouse.up();
      }
      await p.getByRole('button', { name: /다음: / }).click();
      await p.waitForURL(/\/train/);
      await p.waitForTimeout(600);
    },
  },
  {
    name: 'restoration-data',
    go: async (p) => {
      await startProject(p, /^사진 복원/, '복원 시험');
    },
  },
];

await ready();
const browser = await chromium.launch();
const metrics: Record<string, unknown>[] = [];
try {
  for (const s of scenes) {
    for (const theme of ['light', 'dark'] as const) {
      for (const width of [1280, 820]) {
        const ctx = await browser.newContext({
          viewport: { width, height: 900 },
          colorScheme: theme,
        });
        const p = await ctx.newPage();
        try {
          await s.go(p);
          await p.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
          await p.waitForTimeout(200);
          const m = await p.evaluate(() => {
            const text = (document.querySelector('#main') as HTMLElement | null)?.innerText ?? '';
            return {
              words: text.split(/\s+/).filter(Boolean).length,
              height: document.documentElement.scrollHeight,
              hscroll: document.documentElement.scrollWidth > window.innerWidth,
            };
          });
          metrics.push({ tag, scene: s.name, theme, width, ...m });
          await p.screenshot({
            path: resolve(out, `${tag}-${s.name}-${width}-${theme}.png`),
            fullPage: true,
          });
        } catch (e) {
          metrics.push({ tag, scene: s.name, theme, width, error: String(e).slice(0, 160) });
        }
        await ctx.close();
      }
    }
  }
} finally {
  await browser.close();
  preview.kill();
}
writeFileSync(resolve(out, `${tag}-metrics.json`), JSON.stringify(metrics, null, 1));
console.log(
  metrics
    .filter((m) => m.theme === 'light')
    .map((m) => JSON.stringify(m))
    .join('\n'),
);
