import { expect, test, type Locator, type Page } from '@playwright/test';

// 공통 사진 뷰어 (1차 1-A): 박스 편집기, 크게 보기, 한 장씩 확인의 확대·이동·밝기·대비·좌표.
// 가짜 어댑터 위에서 돈다. 좌표는 원본 픽셀 기준으로 어느 배율에서나 같아야 한다.

const viewport = (scope: Page | Locator) =>
  scope.getByRole('group', { name: /사진 보기\. 휠로 확대·축소/ });
const toolbar = (scope: Page | Locator) => scope.getByRole('toolbar', { name: '사진 보기 도구' });
const zoomOf = async (v: Locator) => Number(await v.getAttribute('data-zoom'));
const editorStage = (page: Page) => page.getByRole('group', { name: /마우스로 드래그/ });

/** 도구 막대의 좌표 표시 "X 1,234 · Y 567" → {x, y} */
async function readout(scope: Page | Locator) {
  const text = await toolbar(scope).locator('.zs-coord').innerText();
  const m = /X ([\d,]+) · Y ([\d,]+)/.exec(text);
  if (!m) return null;
  return { x: Number(m[1]!.replace(/,/g, '')), y: Number(m[2]!.replace(/,/g, '')) };
}

async function bracket(page: Page) {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(editorStage(page)).toBeVisible();
  await expect.poll(() => zoomOf(viewport(page))).toBeGreaterThan(0);
}

/** 원본 크기: 좌표 표시의 title "… · 원본 W × H px" */
async function originalSize(page: Page) {
  const title = (await toolbar(page).locator('.zs-coord').getAttribute('title')) ?? '';
  const m = /원본 ([\d,]+) × ([\d,]+) px/.exec(title);
  return { width: Number(m![1]!.replace(/,/g, '')), height: Number(m![2]!.replace(/,/g, '')) };
}

test.describe('박스 편집기', () => {
  test('휠은 포인터 아래 픽셀을 붙잡은 채 확대하고, 키로 맞춤·100%·단계 확대를 한다', async ({
    page,
  }) => {
    await bracket(page);
    const v = viewport(page);
    const fit = await zoomOf(v);
    const box = (await v.boundingBox())!;
    // 넓은 보기 창에서는 맞춤 상태의 사진이 가로 가운데에 놓이고, 사진이 창보다 좁은 동안은 가운데를 지킨다.
    // 그래서 가로는 가운데, 세로는 위쪽에서 41% 자리를 붙잡는다.
    const at = { x: box.x + box.width * 0.5, y: box.y + box.height * 0.41 };
    await page.mouse.move(at.x, at.y);
    const before = (await readout(page))!;
    expect(before).not.toBeNull();
    for (let i = 0; i < 6; i++) {
      await page.mouse.wheel(0, -240);
      await page.waitForTimeout(30);
    }
    await expect.poll(() => zoomOf(v)).toBeGreaterThan(fit * 3);
    // 포인터를 움직이지 않았으므로 같은 원본 픽셀이 포인터 아래에 있다 (±1 px)
    await page.mouse.move(at.x + 0.1, at.y + 0.1);
    const after = (await readout(page))!;
    expect(Math.abs(after.x - before.x)).toBeLessThanOrEqual(1);
    expect(Math.abs(after.y - before.y)).toBeLessThanOrEqual(1);

    // 0: 맞춤, Shift+0: 100%, + −: 단계
    await page.keyboard.press('0');
    await expect.poll(() => zoomOf(v)).toBeCloseTo(fit, 3);
    await expect(toolbar(page).getByRole('button', { name: '맞춤' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await page.keyboard.press('Shift+0');
    await expect.poll(() => zoomOf(v)).toBeCloseTo(1, 3);
    await expect(toolbar(page).locator('.zs-zoom')).toHaveText('100%');
    await page.keyboard.press('+');
    await expect.poll(() => zoomOf(v)).toBeCloseTo(1.5, 3);
    await page.keyboard.press('-');
    await page.keyboard.press('-');
    await expect.poll(() => zoomOf(v)).toBeLessThan(1);
    // 단추도 같다
    await toolbar(page).getByRole('button', { name: '확대', exact: true }).click();
    await expect.poll(() => zoomOf(v)).toBeCloseTo(1, 3);
  });

  test('확대한 채 그린 박스의 원본 좌표가 정확하고, 맞춤으로 돌아와도 같은 자리에 있다', async ({
    page,
  }) => {
    await bracket(page);
    const v = viewport(page);
    const size = await originalSize(page);
    const boxes = editorStage(page).locator('button.box:not(.proposal)');
    const count = await boxes.count();
    // 400%로 키운다
    await page.keyboard.press('Shift+0');
    for (let i = 0; i < 4; i++) await page.keyboard.press('+');
    await expect.poll(() => zoomOf(v)).toBeCloseTo(4, 3);
    const vb = (await v.boundingBox())!;
    const a = { x: vb.x + vb.width * 0.3, y: vb.y + vb.height * 0.3 };
    const b = { x: a.x + 200, y: a.y + 120 };
    await page.mouse.move(a.x, a.y);
    const pa = (await readout(page))!;
    await page.mouse.move(b.x, b.y);
    const pb = (await readout(page))!;
    // 400%에서 화면 200 px은 원본 50 px
    expect(pb.x - pa.x).toBeGreaterThanOrEqual(49);
    expect(pb.x - pa.x).toBeLessThanOrEqual(51);
    await page.mouse.move(a.x, a.y);
    await page.mouse.down();
    await page.mouse.move(a.x + 100, a.y + 60, { steps: 4 });
    await page.mouse.move(b.x, b.y, { steps: 4 });
    await page.mouse.up();
    await expect(boxes).toHaveCount(count + 1);
    const drawn = boxes.last();
    // 저장된 박스(백분율)를 원본 픽셀로 바꾸면 그린 두 점과 1 px 안에서 같다
    const style = (await drawn.getAttribute('style')) ?? '';
    const pct = (k: string) => Number(new RegExp(`${k}: ([\\d.]+)%`).exec(style)![1]);
    expect(Math.abs((pct('left') / 100) * size.width - pa.x)).toBeLessThanOrEqual(1);
    expect(Math.abs((pct('top') / 100) * size.height - pa.y)).toBeLessThanOrEqual(1);
    expect(Math.abs((pct('width') / 100) * size.width - (pb.x - pa.x))).toBeLessThanOrEqual(1.5);
    expect(Math.abs((pct('height') / 100) * size.height - (pb.y - pa.y))).toBeLessThanOrEqual(1.5);

    // 맞춤으로 돌아와도 박스는 사진 위의 같은 자리에 있다 (사진 크기에 대한 비율로 비교)
    await page.keyboard.press('Escape');
    await page.keyboard.press('0');
    const content = v.locator('.zs-content');
    const cb = (await content.boundingBox())!;
    const db = (await drawn.boundingBox())!;
    expect(Math.abs(((db.x - cb.x) / cb.width) * size.width - pa.x)).toBeLessThanOrEqual(2);
    expect(Math.abs(((db.y - cb.y) / cb.height) * size.height - pa.y)).toBeLessThanOrEqual(2);
  });

  test('스페이스를 누른 채 끌거나 가운데 단추로 끌면 이동만 하고 박스를 만들지 않는다', async ({
    page,
  }) => {
    await bracket(page);
    const v = viewport(page);
    const boxes = editorStage(page).locator('button.box');
    const count = await boxes.count();
    await page.keyboard.press('Shift+0');
    const content = v.locator('.zs-content');
    const vb = (await v.boundingBox())!;
    const c = { x: vb.x + vb.width / 2, y: vb.y + vb.height / 2 };
    const x0 = (await content.boundingBox())!.x;
    await page.mouse.move(c.x, c.y);
    await page.keyboard.down(' ');
    await page.mouse.down();
    await page.mouse.move(c.x + 120, c.y + 40, { steps: 5 });
    await page.mouse.up();
    await page.keyboard.up(' ');
    await expect.poll(async () => (await content.boundingBox())!.x - x0).toBeCloseTo(120, 0);
    await expect(boxes).toHaveCount(count);
    // 가운데 단추
    const x1 = (await content.boundingBox())!.x;
    await page.mouse.move(c.x, c.y);
    await page.mouse.down({ button: 'middle' });
    await page.mouse.move(c.x - 80, c.y, { steps: 5 });
    await page.mouse.up({ button: 'middle' });
    await expect.poll(async () => (await content.boundingBox())!.x - x1).toBeCloseTo(-80, 0);
    await expect(boxes).toHaveCount(count);
    // 다른 사진으로 가면 맞춤으로 돌아간다
    await page.keyboard.press(']');
    await expect(toolbar(page).getByRole('button', { name: '맞춤' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
  });

  test('밝기·대비는 보기만 바꾸고 사진 주소와 박스는 그대로이며, 원래대로 돌리고 사진을 넘기면 남지 않는다', async ({
    page,
  }) => {
    await bracket(page);
    const v = viewport(page);
    const img = v.locator('img.zs-photo').first();
    const src = await img.getAttribute('src');
    const boxesBefore = await editorStage(page)
      .locator('button.box')
      .evaluateAll((els) => els.map((e) => e.getAttribute('style')));
    await toolbar(page).getByRole('button', { name: '밝기·대비' }).click();
    const bright = page.getByRole('slider', { name: '밝기' });
    const contrast = page.getByRole('slider', { name: '대비' });
    await bright.fill('160');
    await contrast.fill('140');
    await expect(
      page.getByText('보기만 바뀝니다. 저장된 사진과 모델이 판정하는 사진은 그대로입니다.'),
    ).toBeVisible();
    await expect
      .poll(() => img.evaluate((e) => getComputedStyle(e).filter))
      .toBe('brightness(1.6) contrast(1.4)');
    expect(await img.getAttribute('src')).toBe(src);
    expect(
      await editorStage(page)
        .locator('button.box')
        .evaluateAll((els) => els.map((e) => e.getAttribute('style'))),
    ).toEqual(boxesBefore);
    // 막대를 닫아도 조정 중임을 알린다
    await toolbar(page).getByRole('button', { name: '밝기·대비' }).click();
    await expect(page.getByText('보기 조정 중 · 밝기 160% · 대비 140%')).toBeVisible();
    const filter = () => img.evaluate((e) => getComputedStyle(e).filter);
    await page.getByRole('button', { name: '원래대로' }).click();
    await expect.poll(filter).toBe('none');
    // 다른 사진은 늘 원래 밝기로 열리고, 돌아와도 마찬가지다
    await toolbar(page).getByRole('button', { name: '밝기·대비' }).click();
    await bright.fill('160');
    await expect.poll(filter).toBe('brightness(1.6) contrast(1)');
    for (const key of [']', '[']) {
      await page.keyboard.press(key);
      await expect(img).toBeVisible();
      await expect.poll(filter).toBe('none');
      await expect(page.getByText(/보기 조정 중/)).toHaveCount(0);
    }
  });

  test('확대하면 미니맵이 보이고 누른 자리로 옮긴다. 방향키로도 옮긴다', async ({ page }) => {
    await bracket(page);
    const v = viewport(page);
    const nav = v.locator('.zs-nav');
    await expect(nav).toHaveCount(0);
    await page.keyboard.press('Shift+0');
    await page.keyboard.press('+');
    await expect(nav).toBeVisible();
    await nav.scrollIntoViewIfNeeded();
    const content = v.locator('.zs-content');
    const nb = (await nav.boundingBox())!;
    await page.mouse.click(nb.x + 2, nb.y + 2);
    // 왼쪽 위 끝으로 간다
    await expect
      .poll(async () => (await content.boundingBox())!.x)
      .toBeCloseTo((await v.boundingBox())!.x, 0);
    await expect.poll(() => readout(page)).toBeNull();
    await v.focus();
    await v.hover();
    await expect.poll(() => readout(page)).not.toBeNull();
    const pixel = (await readout(page))!;
    const x0 = (await content.boundingBox())!.x;
    await page.keyboard.press('ArrowRight');
    await expect.poll(async () => (await content.boundingBox())!.x).toBeLessThan(x0 - 10);
    await expect.poll(async () => (await readout(page))?.x).toBeGreaterThan(pixel.x);
    expect((await readout(page))?.y).toBe(pixel.y);
  });
});

test.describe('크게 보기', () => {
  async function openLightbox(page: Page) {
    await page.goto('/?fake=fast');
    await page.getByRole('button', { name: '샘플로 시작' }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
    const first = page.locator('[id^="bin-"] .thumb-cell').first();
    await first.hover();
    await first.getByRole('button', { name: /크게 보기$/ }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect.poll(() => zoomOf(viewport(dialog))).toBeGreaterThan(0);
    return dialog;
  }

  test('휠·끌기·두 번 누르기로 확대·이동하고, 맞춤 상태의 화살표는 사진을 넘긴다', async ({
    page,
  }) => {
    const dialog = await openLightbox(page);
    const v = viewport(dialog);
    const fit = await zoomOf(v);
    const vb = (await v.boundingBox())!;
    const c = { x: vb.x + vb.width / 2, y: vb.y + vb.height / 2 };
    await page.mouse.move(c.x, c.y);
    for (let i = 0; i < 4; i++) {
      await page.mouse.wheel(0, -400);
      await page.waitForTimeout(30);
    }
    await expect.poll(() => zoomOf(v)).toBeGreaterThan(fit * 4);
    const content = v.locator('.zs-content');
    const x0 = (await content.boundingBox())!.x;
    await page.mouse.down();
    await page.mouse.move(c.x - 60, c.y, { steps: 4 });
    await page.mouse.up();
    await expect.poll(async () => (await content.boundingBox())!.x).toBeLessThan(x0 - 30);
    // 두 번 누르면 맞춤
    await page.mouse.dblclick(c.x, c.y);
    await expect.poll(() => zoomOf(v)).toBeCloseTo(fit, 3);
    // 맞춤에서 화살표는 다음 사진
    await expect(dialog.locator('.lb-pos')).toHaveText(/^1 \/ \d+$/);
    await page.keyboard.press('ArrowRight');
    await expect(dialog.locator('.lb-pos')).toHaveText(/^2 \/ \d+$/);
    // 키 안내는 넘기기·닫기와 모든 단축키를 여는 ?를 말한다 (뷰어 키는 단축키 목록에 있다)
    await expect(dialog.locator('.lb-help')).toContainText('? 모든 단축키');
  });

  test.describe('터치', () => {
    test.use({ hasTouch: true });
    test('두 손가락으로 벌리면 확대한다', async ({ page }) => {
      const dialog = await openLightbox(page);
      const v = viewport(dialog);
      const fit = await zoomOf(v);
      const vb = (await v.boundingBox())!;
      const cx = vb.x + vb.width / 2;
      const cy = vb.y + vb.height / 2;
      const cdp = await page.context().newCDPSession(page);
      const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', d: number) =>
        cdp.send('Input.dispatchTouchEvent', {
          type,
          touchPoints:
            type === 'touchEnd'
              ? []
              : [
                  { x: cx - d, y: cy, id: 0 },
                  { x: cx + d, y: cy, id: 1 },
                ],
        });
      await touch('touchStart', 40);
      for (const d of [60, 80, 100, 120]) await touch('touchMove', d);
      await touch('touchEnd', 0);
      await expect.poll(() => zoomOf(v)).toBeGreaterThan(fit * 2.5);
    });
  });
});

test.describe('한 장씩 확인', () => {
  test('검사 사진을 확대·이동하고, 찾은 박스 테두리는 배율과 무관하게 같은 굵기로 원본 좌표에 그린다', async ({
    page,
  }) => {
    await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-moderate');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    // 검사가 끝난 뒤에 연다: 검사 중에는 불합격 줄이 하나씩 늘어, 넘길 다음 사진이 아직 없을 수 있다.
    await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 마쳤', {
      timeout: 30_000,
    });
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    const rows = page.locator('table.run-table tbody tr');
    await expect(rows.nth(1)).toBeVisible();
    await rows.first().getByRole('button').first().click();
    const review = page.getByLabel('한 장씩 확인');
    await expect(review).toBeVisible();
    const v = viewport(review);
    const heading = review.getByRole('heading');
    const next = review.getByRole('button', { name: /^다음/ });
    await expect.poll(() => zoomOf(v)).toBeGreaterThan(0);
    // 가짜 검출 검사의 불합격 사진에는 모두 박스가 있다. 첫 사진에서 테두리를 기다린다.
    const outlines = v.locator('.zs-outlines rect, .zs-outlines polygon');
    await expect(outlines.first()).toBeVisible();
    expect(await outlines.count()).toBeGreaterThan(0);
    await expect(next).toBeEnabled();
    const line = v.locator('.zs-outlines .line rect, .zs-outlines .line polygon').first();
    const width = () => line.evaluate((e) => getComputedStyle(e).strokeWidth);
    expect(await width()).toBe('2px');
    await page.keyboard.press('Shift+0');
    // 100%에서 단계를 올린다 (맞춤 배율도 멈추는 자리다)
    for (let i = 0; i < 5; i++) await page.keyboard.press('+');
    await expect.poll(() => zoomOf(v)).toBeGreaterThan(2.9);
    expect(await width()).toBe('2px');
    // 테두리 둘레가 사진 크기 × 배율에 맞는다 (원본 좌표 그대로)
    const r = await line.evaluate((e) => {
      const el = e as SVGRectElement;
      return el.tagName === 'rect' ? { x: el.x.baseVal.value, w: el.width.baseVal.value } : null;
    });
    if (r) {
      const scale = await zoomOf(v);
      const bb = (await line.boundingBox())!;
      expect(Math.abs(bb.width - r.w * scale)).toBeLessThanOrEqual(3);
    }
    // O로 표시를 끄면 테두리도 사라진다
    await page.keyboard.press('o');
    await expect(outlines).toHaveCount(0);
    await page.keyboard.press('o');
    await expect.poll(() => outlines.count()).toBeGreaterThan(0);
    // 맞춤으로 돌아오면 화살표가 다시 사진을 넘긴다
    await page.keyboard.press('0');
    await expect(v).not.toHaveClass(/can-pan/);
    const no = await heading.innerText();
    await page.keyboard.press('ArrowRight');
    await expect(heading).not.toHaveText(no);
    await expect.poll(() => zoomOf(v)).toBeGreaterThan(0);
  });
});
