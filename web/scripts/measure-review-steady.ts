// 확인·결과·도우미 화면을 가짜 어댑터로 몰아 같은 방법(Playwright로 위치·초점을 읽는다)으로 다시 재고,
// 밝게·어둡게 × 1280·820 캡처를 docs/reviews/steady/에 저장한다 (합성 데이터만 쓴다).
// 실행: npm run build 한 뒤  node scripts/measure-review-steady.ts
import { chromium, type Page } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const out = resolve(root, 'docs/reviews/steady');
mkdirSync(out, { recursive: true });
const PORT = process.env.CAPTURE_PORT ?? '4177';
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
  throw new Error('vite preview가 뜨지 않았습니다');
};

const metrics: Record<string, unknown> = {};
const sizes = [
  { name: '1280', width: 1280, height: 900 },
  { name: '820', width: 820, height: 900 },
] as const;
const themes = ['light', 'dark'] as const;

async function enterRun(p: Page) {
  await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast`);
  await p.getByRole('button', { name: '검사 시작', exact: true }).click();
  await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 20_000 });
}
async function enterReview(p: Page) {
  await enterRun(p);
  await p.getByRole('button', { name: '확인 시작' }).click();
  await p.getByLabel('한 장씩 확인').waitFor();
}
async function sampleResult(p: Page) {
  await p.goto(`${BASE}/?fake=fast`);
  await p.getByRole('button', { name: '샘플로 시작' }).click();
  await p.getByRole('button', { name: '이름표 없는 사진 모두 선택' }).click();
  await p.getByRole('button', { name: '→ 양품' }).click();
  await p.getByText('모든 사진에 이름표가 있습니다.').waitFor();
  await p.getByRole('button', { name: /다음: 학습/ }).click();
  await p.getByRole('button', { name: '학습 시작', exact: true }).click();
  await p.waitForURL(/\/result$/, { timeout: 20_000 });
  await p.getByRole('heading', { level: 1 }).filter({ hasText: '정답' }).waitFor();
}
async function panelOpen(p: Page) {
  const t = p.locator('.assistant-toggle');
  if ((await t.getAttribute('aria-expanded')) !== 'true') await t.click();
  await p.locator('[data-assistant-panel]').waitFor();
}

const browser = await chromium.launch();
try {
  await ready();
  for (const size of sizes) {
    for (const theme of themes) {
      const ctx = await browser.newContext({
        viewport: { width: size.width, height: size.height },
        colorScheme: theme,
      });
      const p = await ctx.newPage();
      const shot = (name: string, full = false) =>
        p.screenshot({ path: `${out}/${name}-${size.name}-${theme}.png`, fullPage: full });
      const tag = `${size.name}-${theme}`;

      // 한 장씩 확인
      await enterReview(p);
      const ok = p.getByRole('button', { name: '합격으로 확정', exact: true });
      const before = await ok.boundingBox();
      await shot('inspect-review-before-confirm');
      await ok.click();
      await p
        .locator('.review-last')
        .getByText(/서버에 기록했습니다/)
        .waitFor();
      const after = await p
        .getByRole('button', { name: '합격으로 확정', exact: true })
        .boundingBox();
      const focus = await p.evaluate(() => {
        const a = document.activeElement;
        return `${a?.tagName}.${a?.className} "${a?.getAttribute('aria-label') ?? ''}"`;
      });
      metrics[`review:decideButton@${tag}`] = {
        yBefore: before?.y,
        yAfter: after?.y,
        moved: (after?.y ?? 0) - (before?.y ?? 0),
        height: before?.height,
        bottomBeforeViewport: (before?.y ?? 0) + (before?.height ?? 0),
        viewportHeight: size.height,
        focusAfterClick: focus,
      };
      await shot('inspect-review');
      // 확정한 사진: 꺼진 단추와 문장
      const status = p.locator('.decide-status');
      for (let i = 0; i < 12 && !/확정함/.test(await status.innerText()); i++) {
        const h = p.getByLabel('한 장씩 확인').getByRole('heading');
        const was = await h.innerText();
        await p.keyboard.press('ArrowRight');
        await p.waitForFunction(
          (w) => document.querySelector('.review h2')?.textContent !== w,
          was,
        );
      }
      metrics[`review:decidedLine@${tag}`] = await status.innerText();
      await shot('inspect-review-decided');
      await p.keyboard.press('Control+z');
      await p
        .getByText(/확정을 되돌렸습니다/)
        .first()
        .waitFor();
      metrics[`review:ctrlZ@${tag}`] = 'accepted';
      const toast = await p.locator('.toast').first().boundingBox();
      metrics[`toast@${tag}`] = toast;
      await p.keyboard.press('Escape');

      // 검사 실행 화면
      await p.getByRole('heading', { level: 1 }).waitFor();
      metrics[`run:order@${tag}`] = await p.evaluate(() => {
        const top = (s: string) =>
          Math.round(document.querySelector(s)?.getBoundingClientRect().top ?? -1);
        return {
          counts: top('.run-counts'),
          start: top('.review-start'),
          list: top('table.run-table'),
          policyFold: top('details.run-fold:nth-of-type(1)'),
          archiveFold: top('details.run-fold:nth-of-type(2)'),
        };
      });
      await shot('inspect-list');

      // 결과
      await sampleResult(p);
      metrics[`result:bar@${tag}`] = await p.evaluate(() => ({
        lead: document.querySelector('.usebar p')?.textContent,
        primary: [...document.querySelectorAll('.usebar .btn.primary')].map((b) => b.textContent),
        wrongActions: [...document.querySelectorAll('article.wrong')]
          .slice(0, 2)
          .map((a) => [...a.querySelectorAll('button')].map((b) => b.textContent)),
      }));
      await shot('result', true);

      // 도우미: 승인 카드와 편집기 위의 시트
      await p.goto(`${BASE}/?fake=fast&assistant=approval`);
      await p.getByRole('button', { name: '샘플로 시작' }).click();
      await p.getByRole('heading', { level: 1, name: '사진과 이름표' }).waitFor();
      await panelOpen(p);
      const panel = p.locator('[data-assistant-panel]');
      await shot('assistant-intro');
      await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
      await panel.getByRole('button', { name: '보내기', exact: true }).click();
      await panel.locator('[data-approval]').waitFor();
      await p.waitForFunction(() =>
        [...document.querySelectorAll('[data-approval-targets] img')].every(
          (i) => (i as HTMLImageElement).complete,
        ),
      );
      metrics[`assistant:approval@${tag}`] = {
        thumbnails: await panel.locator('[data-approval-targets] li img').count(),
        names: await panel.locator('[data-approval-targets] li .mono').allInnerTexts(),
      };
      await shot('assistant-approval');
      await panel.getByRole('button', { name: '화면에서 보기' }).click();
      await p.locator('.thumb[aria-pressed="true"]').first().waitFor();
      metrics[`assistant:showSelected@${tag}`] = await p
        .locator('.thumb[aria-pressed="true"]')
        .count();
      await shot('assistant-approval-selected');

      await p.goto(`${BASE}/p/recent-bracket/data?fake=fast&assistant=approval`);
      await panelOpen(p);
      const box = await p.locator('[data-assistant-panel]').boundingBox();
      const send = await p
        .locator('[data-assistant-panel]')
        .getByRole('button', { name: '보내기', exact: true })
        .boundingBox();
      metrics[`assistant:overEditor@${tag}`] = {
        panel: box,
        sendBottom: (send?.y ?? 0) + (send?.height ?? 0),
        viewportHeight: size.height,
        scrimVisible: await p.locator('.ap-scrim').isVisible(),
      };
      await shot('assistant-over-editor');
      await ctx.close();
    }
  }
} finally {
  writeFileSync(`${out}/_metrics.json`, JSON.stringify(metrics, null, 2));
  await browser.close();
  preview.kill();
}
