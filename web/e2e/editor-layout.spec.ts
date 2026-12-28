import { expect, test, type Page } from '@playwright/test';
import { chooseTask } from './home';

// 편집기 배치: 1366×768에서 도우미 창을 열어도 사진이 창 너비의 55%, 높이의 60% 이상이고
// 도구 막대가 잘리지 않는다. 좁은 폭에서는 사진 목록과 편집 칸이 접힌 띠가 되고, 펼치면 기억한다.
// 박스를 숨겨도(O) 사진 크기가 그대로다. 가짜 어댑터 위에서 돈다.

const SIZES = [
  [1366, 768],
  [1600, 900],
  [1920, 1080],
  [2560, 1440],
] as const;

async function openAssistant(page: Page, open: boolean) {
  await page.addInitScript((o) => {
    try {
      localStorage.setItem('mv-assistant-open', o ? '1' : '0');
      // 첫 적재에서만 지운다 (다시 불러올 때는 사용자가 정한 값을 본다)
      if (!sessionStorage.getItem('mv-layout-test')) {
        localStorage.removeItem('mv-editor-panels');
        localStorage.removeItem('mv-reading-panels');
      }
      sessionStorage.setItem('mv-layout-test', '1');
    } catch {
      /* */
    }
  }, open);
}

async function newProject(page: Page, task: string, name: string) {
  await page.goto('/?fake=fast&assistant=idle');
  await chooseTask(page, task);
  await page.getByLabel('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
}

/** MV_CAPTURE_DIR가 있으면 밝은·어두운 화면을 저장소 밖에 남긴다 (검토용) */
async function capture(page: Page, name: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400); // 색 전환이 끝난 뒤
    await page.screenshot({ path: `${dir}/editor-${name}-${scheme}.png` });
  }
}

/** 사진 칸이 차지하는 비율과 가로 넘침, 도구 막대가 본문 밖으로 나가는지 */
async function measure(page: Page, selector: string) {
  const vp = page.viewportSize()!;
  const b = (await page.locator(selector).first().boundingBox())!;
  const overflow = await page.evaluate(() => {
    const main = document.querySelector('.det-main, .reading-main');
    const right = main?.getBoundingClientRect().right ?? window.innerWidth;
    const tools = [...document.querySelectorAll('.mask-tools, .zs-toolbar, .reading-bar')];
    return {
      page: document.documentElement.scrollWidth - window.innerWidth,
      tools: Math.max(0, ...tools.map((t) => Math.round(t.getBoundingClientRect().right - right))),
    };
  });
  const m = { w: b.width / vp.width, h: b.height / vp.height, px: b, overflow };
  test.info().annotations.push({
    type: 'photo',
    description: `${selector} ${Math.round(b.width)}×${Math.round(b.height)} (${Math.round(m.w * 100)}% × ${Math.round(m.h * 100)}%)`,
  });
  return m;
}

/** 사진 위 첫 줄에서 이동 줄(저장 상태, 이전·다음)이 왼쪽 단추를 덮은 폭 (px). 겹치지 않으면 0 이하 */
async function firstRowOverlap(page: Page) {
  return page.evaluate(() => {
    const nav = document
      .querySelector('.det-main > .navrow:not(.det-add)')
      ?.getBoundingClientRect();
    if (!nav) return 0;
    const left = [
      '.det-main > .det-add',
      '.det-main > .undo-redo',
      '.det-main > .assist-toggle-row',
    ]
      .map((s) => document.querySelector(s)?.getBoundingClientRect())
      .filter((r): r is DOMRect => !!r && r.width > 0 && r.bottom > nav.top && r.top < nav.bottom);
    return Math.round(Math.max(0, ...left.map((r) => r.right)) - nav.left);
  });
}

/** 한 화면에 맞는 편집기는 본문의 여백 때문에 한 줄 도구가 머리글 뒤로 올라가지 않는다. */
async function expectStillEditor(page: Page, task: 'mask' | 'box') {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollHeight - innerHeight))
    .toBeLessThanOrEqual(1);
  await page.mouse.move(12, 160);
  await page.mouse.wheel(0, 500);
  await expect(page.locator('.det-main > .navrow:not(.det-add)')).toBeInViewport({ ratio: 1 });
  // 가상 서버의 박스 편집기는 사진 추가를 지원하지 않는다. 실제 서버의 두 편집기도 별도로 확인한다.
  if (task === 'mask') await expect(page.locator('.det-add')).toBeInViewport({ ratio: 1 });
  await expect(page.locator('#main h1')).toBeInViewport({ ratio: 1 });
}

/** 어느 창 크기에서도 지키는 하한 (1366×768의 마스크 편집기가 가장 빠듯하다) */
const SHARE = { w: 0.55, h: 0.6 };

for (const [width, height] of SIZES)
  for (const assistant of [true, false]) {
    test.describe(`${width}×${height} 도우미 ${assistant ? '열림' : '닫힘'}`, () => {
      test.use({ viewport: { width, height } });
      test.beforeEach(({ page }) => openAssistant(page, assistant));

      test('박스 편집기: 사진이 넉넉하고 도구 막대가 잘리지 않는다', async ({ page }) => {
        await page.goto('/p/recent-bracket/data?fake=fast&assistant=idle');
        const v = page.locator('.det-main .zs-viewport');
        await expect(v).toBeVisible();
        await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
        if (assistant && width === 1366) {
          await page.locator('.assistant-toggle').click();
          await expect(page.locator('.ap-scrim')).toBeVisible();
        }
        await expectStillEditor(page, 'box');
        const m = await measure(page, '.det-main .zs-viewport');
        await capture(page, `box-${width}-${assistant ? 'asst' : 'plain'}`);
        expect(m.overflow.page).toBeLessThanOrEqual(0);
        expect(m.overflow.tools).toBeLessThanOrEqual(0);
        expect(m.w).toBeGreaterThanOrEqual(SHARE.w);
        expect(m.h).toBeGreaterThanOrEqual(SHARE.h);
        expect(await firstRowOverlap(page)).toBeLessThanOrEqual(0);
        // 편집 칸을 접어도 저장 상태는 한 줄로 보인다
        await expect(page.locator('.save-line')).toBeVisible();
      });

      test('마스크 편집기: 사진이 넉넉하고 도구 막대가 잘리지 않는다', async ({ page }) => {
        await newProject(page, '불량 영역 분할', '배치 시험');
        const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
        await expect(mask).toHaveAttribute('aria-busy', 'false', { timeout: 15_000 });
        if (assistant && width === 1366) await page.locator('.assistant-toggle').click();
        await expectStillEditor(page, 'mask');
        const m = await measure(page, '.det-main .zs-viewport');
        await capture(page, `mask-${width}-${assistant ? 'asst' : 'plain'}`);
        expect(m.overflow.page).toBeLessThanOrEqual(0);
        expect(m.overflow.tools).toBeLessThanOrEqual(0);
        expect(m.w).toBeGreaterThanOrEqual(SHARE.w);
        expect(m.h).toBeGreaterThanOrEqual(SHARE.h);
        expect(await firstRowOverlap(page)).toBeLessThanOrEqual(0);
        // 모든 도구가 보이고 누를 수 있다
        for (const name of ['브러시', '지우개', '다각형', '사각형', '화면 이동'])
          await expect(
            page.getByRole('radiogroup', { name: '도구' }).getByLabel(name),
          ).toBeVisible();
        await expect(page.locator('.save-line')).toBeVisible();
      });

      test('문자 읽기 편집기: 참조 사진이 넉넉하다', async ({ page }) => {
        await newProject(page, '문자 읽기', '배치 시험');
        const stage = page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
        await expect(stage).toBeVisible();
        if (assistant && width === 1366) await page.locator('.assistant-toggle').click();
        const m = await measure(page, '.region-stage');
        await capture(page, `text-${width}-${assistant ? 'asst' : 'plain'}`);
        expect(m.overflow.page).toBeLessThanOrEqual(0);
        expect(m.overflow.tools).toBeLessThanOrEqual(0);
        // 참조 사진은 비율을 지키므로 너비나 높이 중 한쪽이 칸을 채운다
        const fit = await page.locator('.region-fit').boundingBox();
        expect(m.px.width >= fit!.width - 2 || m.px.height >= fit!.height - 2).toBe(true);
        expect(fit!.width / width).toBeGreaterThanOrEqual(SHARE.w);
        expect(fit!.height / height).toBeGreaterThanOrEqual(0.55);
      });
    });
  }

test.describe('1367×768 접는 칸', () => {
  test.use({ viewport: { width: 1367, height: 768 } });
  test.beforeEach(({ page }) => openAssistant(page, true));

  test('도우미가 열리면 양옆 칸이 띠로 접히고, 펼치면 연 채로 기억한다', async ({ page }) => {
    await page.goto('/p/recent-bracket/data?fake=fast&assistant=idle');
    const det = page.locator('.det');
    await expect(det).toHaveAttribute('data-side', 'closed');
    await expect(det).toHaveAttribute('data-strip', 'closed');
    await expect(page.locator('.det-rail-strip')).toContainText('/');
    // 접힌 띠에서도 불량 종류를 고를 수 있다
    const rail = page.locator('.det-rail-side');
    const first = rail.getByRole('button', { name: /^1\. / });
    await first.click();
    await expect(first).toHaveAttribute('aria-pressed', 'true');
    await rail.getByRole('button', { name: '편집 칸 펼치기' }).click();
    await expect(det).toHaveAttribute('data-side', 'open');
    await page.reload();
    await expect(det).toHaveAttribute('data-side', 'open');
    await page.getByRole('button', { name: '편집 칸 접기' }).click();
    await expect(det).toHaveAttribute('data-side', 'closed');
    await page.getByRole('button', { name: '사진 목록 펼치기' }).click();
    await expect(det).toHaveAttribute('data-strip', 'open');
    await expect(page.locator('.det-strip')).toBeVisible();
    await page.getByRole('button', { name: '사진 목록 접기' }).click();
    await expect(det).toHaveAttribute('data-strip', 'closed');
  });

  test('문자 읽기 편집기도 오른쪽 칸을 접고 편다', async ({ page }) => {
    await newProject(page, '문자 읽기', '접기 시험');
    const editor = page.locator('.reading-editor');
    await expect(editor).toHaveAttribute('data-side', 'closed');
    await page.getByRole('button', { name: '편집 칸 펼치기' }).click();
    await expect(editor).toHaveAttribute('data-side', 'open');
    await expect(page.getByRole('button', { name: '폴더 선택' })).toBeVisible();
    await page.getByRole('button', { name: '편집 칸 접기' }).click();
    await expect(editor).toHaveAttribute('data-side', 'closed');
  });

  test('O로 박스를 숨겨도 사진 크기가 그대로다 (안내는 사진 위에 겹친다)', async ({ page }) => {
    await page.goto('/p/recent-bracket/data?fake=fast&assistant=idle');
    const v = page.locator('.det-main .zs-viewport');
    await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
    const before = (await v.boundingBox())!;
    await page.locator('h1').click();
    await page.keyboard.press('o');
    await expect(page.locator('.zs-notice')).toContainText(/숨/);
    const after = (await v.boundingBox())!;
    expect(after.height).toBe(before.height);
    expect(after.width).toBe(before.width);
    await page.keyboard.press('o');
    expect((await v.boundingBox())!.height).toBe(before.height);
  });
});
