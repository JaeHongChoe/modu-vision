import { expect, test, type Browser, type Page } from '@playwright/test';

// 편집기 배치 (r3-editor V5): 실제 팀 서버에서 도우미 창을 연 채 박스·마스크 편집기와 보조 도구 칸의 사진 크기를 잰다.
// 1366×768에서도 사진이 창 폭의 55%, 높이의 57% 이상이고 마스크 도구 막대가 잘리지 않는다.
// 문자 읽기는 시험 서버에 읽기 모델이 없어 가짜 어댑터 시험(e2e/editor-layout.spec.ts)에서 잰다.
import { png } from '../e2e-http/images';
import { checkProjectHeader } from '../e2e/project-header-check';

const PASSWORD = 'fixture-password-123';
const MAIN = () => process.env.MV_E2E_ASSISTANT_URL!;

async function signIn(browser: Browser, open: boolean, width: number, height: number) {
  const ctx = await browser.newContext({
    baseURL: MAIN(),
    ignoreHTTPSErrors: true,
    viewport: { width, height },
  });
  await ctx.addInitScript((o) => {
    try {
      localStorage.setItem('mv-assistant-open', o ? '1' : '0');
    } catch {
      /* */
    }
  }, open);
  const page = await ctx.newPage();
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호').fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByLabel('계정 메뉴 (admin)', { exact: true })).toBeVisible();
  return { ctx, page };
}

async function headers(page: Page) {
  return {
    'X-CSRF-Token': (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!
      .value,
    Origin: new URL(page.url()).origin,
  };
}

async function post<T>(page: Page, path: string, body: unknown): Promise<T> {
  const r = await page.request.post('/api/v2' + path, { headers: await headers(page), data: body });
  if (!r.ok()) throw new Error(`${path} ${r.status()} ${await r.text()}`);
  return (await r.json()) as T;
}

function photo(seed: number) {
  return png(
    1280,
    (x, y) => {
      const n = (x * 7 + y * 13 + seed * 31) % 16;
      const d = Math.hypot(x - 640, y - 480);
      return d < 300 ? [140 + n, 145 + n, 150 + n] : [210 + n, 212 + n, 208 + n];
    },
    960,
  );
}

async function seed(page: Page, task: 'detection' | 'segmentation', name: string) {
  const { id } = await post<{ id: string }>(page, '/projects', { name, task });
  await post(page, `/projects/${id}/labels`, { name: '긁힘' });
  await post(page, `/projects/${id}/labels`, { name: '찍힘' });
  for (const i of [0, 1, 2]) {
    const r = await page.request.post(`/api/v2/projects/${id}/imports`, {
      headers: await headers(page),
      multipart: { files: { name: `p${i}.png`, mimeType: 'image/png', buffer: photo(i) } },
    });
    if (!r.ok()) throw new Error(`upload ${r.status()} ${await r.text()}`);
  }
  await expect
    .poll(
      async () =>
        (
          (await (await page.request.get(`/api/v2/projects/${id}/photos`)).json()) as {
            items: unknown[];
          }
        ).items.length,
      { timeout: 60_000 },
    )
    .toBe(3);
  return id;
}

test('도우미 창을 연 1366·1920 화면에서 편집기 사진 칸이 넉넉하다', async ({ browser }) => {
  test.setTimeout(300_000);
  const { ctx, page } = await signIn(browser, false, 1366, 768);
  // 도우미 단추는 키가 있어야 보인다. 끝에 지워 다른 시험(키 없음)에 영향을 주지 않는다.
  const put = await page.request.put('/api/v2/assistant/settings', {
    headers: await headers(page),
    data: { key: 'sk-test-placeholder' },
  });
  expect(put.ok()).toBe(true);
  try {
    const det = await seed(page, 'detection', '배치 검출');
    const title = '평판 표면 불량 검사';
    const seg = await seed(page, 'segmentation', title);
    await ctx.close();
    for (const [w, h] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      const { ctx: c, page: p } = await signIn(browser, true, w, h);
      if (w === 1366) await p.locator('.assistant-toggle').click();
      await expect(p.locator('#assistant-panel')).toBeVisible();
      for (const [kind, id, sel] of [
        ['box', det, '.det-main .zs-viewport'],
        ['mask', seg, '.det-main .zs-viewport'],
        ['assist', det, '.assist-pane .zs-viewport'],
      ] as const) {
        await p.goto(`/p/${id}/data`);
        await p.locator('.det-main .zs-viewport').first().waitFor({ timeout: 30_000 });
        if (kind === 'assist') await p.getByRole('button', { name: '보조 도구' }).click();
        const ok = p.getByRole('button', { name: '확인했습니다' });
        if (await ok.isVisible()) await ok.click();
        if (w === 1366) await p.locator('.assistant-toggle').click();
        await expect(p.locator('#assistant-panel')).toBeVisible();
        const v = p.locator(sel).first();
        await expect(v).toBeVisible();
        await p.waitForTimeout(500);
        const b = (await v.boundingBox())!;
        test.info().annotations.push({
          type: 'photo',
          description: `${w}×${h} ${kind} ${Math.round(b.width)}×${Math.round(b.height)}`,
        });
        expect(b.width / w, `${kind} ${w} 폭`).toBeGreaterThanOrEqual(0.55);
        // 보조 도구 칸은 위에 안내와 단추 줄이 있어 조금 낮다
        expect(b.height / h, `${kind} ${w} 높이`).toBeGreaterThanOrEqual(
          kind === 'assist' ? 0.5 : 0.57,
        );
        const over = await p.evaluate(() => {
          const main = document.querySelector('.det-main')!.getBoundingClientRect().right;
          const tools = [...document.querySelectorAll('.mask-tools, .zs-toolbar')];
          return Math.max(0, ...tools.map((t) => t.getBoundingClientRect().right - main));
        });
        expect(over).toBeLessThanOrEqual(0);
        if (process.env.MV_CAPTURE_DIR)
          await p.screenshot({ path: `${process.env.MV_CAPTURE_DIR}/team-${kind}-${w}.png` });
        const save = p.locator('.save-line[role="status"]');
        await expect(save).toHaveText(
          kind === 'mask'
            ? '칠한 뒤 사진을 넘기거나 Ctrl+S를 누르면 저장합니다.'
            : '변경하면 자동으로 저장합니다.',
        );
        await expect(save).toBeInViewport({ ratio: 1 });
        const clipped = await save.evaluate((e) => ({
          width: e.scrollWidth - e.clientWidth,
          height: e.scrollHeight - e.clientHeight,
          extraHeight: e.clientHeight - e.parentElement!.querySelector('button')!.clientHeight,
        }));
        expect.soft(clipped.width, `${kind} ${w} 저장 안내 너비`).toBe(0);
        expect.soft(clipped.height, `${kind} ${w} 저장 안내 높이`).toBe(0);
        expect.soft(clipped.extraHeight, `${kind} ${w} 이동 줄 높이`).toBeLessThanOrEqual(0);
      }
      // 학습·운영은 편집기보다 본문 폭이 좁다. 도우미를 켜도 짧은 프로젝트 이름을 온전히 읽는다.
      for (const route of ['train', 'operate']) {
        await p.goto(`/p/${seg}/${route}`);
        const name = p.locator('header .brand .proj');
        await expect(name).toHaveText(title);
        await expect(p.locator('.assistant-toggle')).toBeVisible();
        await expect(p.locator('header .project-settings-link')).toBeVisible();
        await expect(name).toBeVisible();
        expect(
          await name.evaluate((e) => e.scrollWidth - e.clientWidth),
          `${w} ${route}`,
        ).toBeLessThanOrEqual(1);
      }
      if (w === 1366) {
        // 도우미가 연결된 상태에서 단축키까지 있는 편집기를 확인한다.
        await p.goto(`/p/${seg}/data`);
        await expect(p.locator('.det-main .zs-viewport').first()).toBeVisible();
        await expect(p.locator('.assistant-toggle')).toBeVisible();
        await checkProjectHeader(p);
      }
      await c.close();
    }
  } finally {
    const { ctx: c2, page: p2 } = await signIn(browser, false, 1366, 768);
    await p2.request.delete('/api/v2/assistant/settings/key', { headers: await headers(p2) });
    await c2.close();
  }
});
