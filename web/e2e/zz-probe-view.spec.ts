// @ts-nocheck
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';

const say = (...a: unknown[]) => console.log('PROBE', ...a);
const CAPTURE = process.env.MV_CAPTURE_DIR;

test('start button in view', async ({ page }) => {
  test.setTimeout(600_000);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
  const main = page.locator('#main');
  await expect(main.locator('.location-notice')).toBeVisible();
  const box = main.getByRole('checkbox', { name: /운영에 지정할 수 없는 모델임을 알고/ });
  const start = main.getByRole('button', { name: '학습 시작', exact: true });
  const fonts = ['', 'Noto Sans CJK KR', 'Noto Sans KR', 'Nanum Gothic', 'NanumGothic', 'NanumBarunGothic', 'UnDotum', 'Baekmuk Gulim', 'WenQuanYi Zen Hei', 'DejaVu Sans', 'Pretendard', 'Malgun Gothic'];
  const seen = new Set<string>();
  for (const font of fonts) {
    await page.evaluate((f) => {
      document.getElementById('zz')?.remove();
      if (!f) return;
      const s = document.createElement('style');
      s.id = 'zz';
      s.textContent = `:root{--font:'${f}' !important} body{font-family:'${f}'}`;
      document.head.append(s);
    }, font);
    const metric = await page.evaluate((f) => {
      const c = document.createElement('canvas').getContext('2d')!;
      c.font = `15px ${f ? `'${f}'` : getComputedStyle(document.body).fontFamily}`;
      const m = c.measureText('불량 위치 검출은 사진마다 학습합니다 100장');
      return [m.width, m.fontBoundingBoxAscent, m.fontBoundingBoxDescent].map((x) => Math.round(x * 100) / 100).join('/');
    }, font);
    if (font && seen.has(metric)) { say('view font', font, 'draws as another one', metric); continue; }
    seen.add(metric);
    for (const [w, h] of [[1366, 768], [1366, 650], [1280, 720], [1280, 600], [1440, 900], [1536, 730], [1920, 1080], [1920, 940]] as const) {
      await page.setViewportSize({ width: w, height: h });
      const r: Record<string, unknown> = {};
      for (const checked of [false, true]) {
        await box.setChecked(checked);
        await page.evaluate(() => window.scrollTo(0, 0));
        const b = await start.evaluate((e) => {
          const q = e.getBoundingClientRect();
          let sticky = '';
          for (let n: Element | null = e; n; n = n.parentElement) {
            const p = getComputedStyle(n).position;
            if (p === 'sticky' || p === 'fixed') sticky = p + ' ' + n.className;
          }
          return { top: Math.round(q.top * 10) / 10, bottom: Math.round(q.bottom * 10) / 10, h: q.height, sticky, page: document.documentElement.scrollHeight };
        });
        r[checked ? 'checked' : 'open'] = { ...b, below: Math.round((b.bottom - h) * 10) / 10 };
      }
      say('view', font || '(as shipped)', metric, `${w}x${h}`, JSON.stringify(r));
      if (CAPTURE && !font) {
        mkdirSync(CAPTURE, { recursive: true });
        await page.screenshot({ path: join(CAPTURE, `train-${w}x${h}.png`) });
      }
    }
    if (!font || font === 'Noto Sans CJK KR') {
      await page.setViewportSize({ width: 1366, height: 768 });
      await page.evaluate(() => window.scrollTo(0, 0));
      const parts = await main.evaluate((m) =>
        [...m.querySelectorAll('h1,h2,h3,p,dl,dt,dd,section,ul,li,label,.card,.row,.warn,summary')]
          .map((e) => ({ e, r: e.getBoundingClientRect() }))
          .filter(({ r }) => r.height > 0 && r.top < 900)
          .map(({ e, r }) => `${e.tagName.toLowerCase()}.${String(e.className).split(' ')[0]} ${Math.round(r.top)}-${Math.round(r.bottom)} "${(e.textContent ?? '').slice(0, 24)}"`),
      );
      say('view parts', font || '(as shipped)', '\n    ' + parts.join('\n    '));
    }
  }
  // what the test itself measures: after a capture-less run the page stands where the last click left it
});

test('as the spec does it', async ({ page }) => {
  await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
  const main = page.locator('#main');
  await main.getByRole('checkbox', { name: /운영에 지정할 수 없는 모델임을 알고/ }).check();
  await page.setViewportSize({ width: 1366, height: 768 });
  const r = await main.getByRole('button', { name: '학습 시작', exact: true }).evaluate((e) => {
    const q = e.getBoundingClientRect();
    return { top: q.top, bottom: q.bottom, scrollY: window.scrollY, page: document.documentElement.scrollHeight };
  });
  say('view as the spec', JSON.stringify(r));
});

test('start button with the row kept in view', async ({ page }) => {
  test.setTimeout(300_000);
  await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
  const main = page.locator('#main');
  const box = main.getByRole('checkbox', { name: /운영에 지정할 수 없는 모델임을 알고/ });
  const start = main.getByRole('button', { name: '학습 시작', exact: true });
  await expect(box).toBeVisible();
  await page.addStyleTag({ content: '.train-acts{position:sticky;bottom:0;z-index:2;background:var(--bg)}' });
  for (const [w, h] of [[1366, 768], [1366, 650], [1280, 720], [1280, 600], [1440, 900], [1536, 730], [1920, 1080], [390, 844]] as const) {
    await page.setViewportSize({ width: w, height: h });
    const out: Record<string, unknown> = {};
    for (const checked of [false, true]) {
      await box.setChecked(checked);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(50);
      out[String(checked)] = await page.evaluate(() => {
        const row = document.querySelector('.train-acts')!, b = [...row.querySelectorAll('button')].at(-1)!.getBoundingClientRect(), c = document.querySelector('.start-confirm input')!.getBoundingClientRect(), r = row.getBoundingClientRect();
        return { button: [b.top, b.bottom].map(Math.round), row: [r.top, r.bottom].map(Math.round), check: [c.top, c.bottom].map(Math.round), wide: document.documentElement.scrollWidth > innerWidth };
      });
    }
    await expect(start).toBeInViewport({ ratio: 1 });
    await box.scrollIntoViewIfNeeded(); await box.uncheck(); await box.check(); await start.click({ trial: true });
    say('view sticky', `${w}x${h}`, JSON.stringify(out));
    if (CAPTURE) await page.screenshot({ path: join(CAPTURE, `sticky-${w}x${h}.png`) });
  }
});
