import { expect, test, type Page } from '@playwright/test';

// 2차 2-B: 마스크 편집기와 보조 도구도 공용 사진 보기 안에 있고(확대·이동·밝기·대비·좌표),
// 라벨 초안(비슷한 곳 찾기, 박스를 영역으로, 확인한 사진으로 만든 초안, 한꺼번에 채택)을 쓴다.
// 가짜 어댑터 위에서 돈다. 초안은 채택하기 전까지 이름표가 아니며, 채택해도 사진은 확인 전 상태다.

const viewport = (page: Page) => page.getByRole('group', { name: /사진 보기\. 휠로 확대·축소/ });
const toolbar = (page: Page) => page.getByRole('toolbar', { name: '사진 보기 도구' });
const zoomOf = async (page: Page) => Number(await viewport(page).getAttribute('data-zoom'));
const mask = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });
const drafts = (page: Page) => page.getByRole('region', { name: '라벨링 보조' });

async function readout(page: Page) {
  const text = await toolbar(page).locator('.zs-coord').innerText();
  const m = /X ([\d,]+) · Y ([\d,]+)/.exec(text);
  if (!m) return null;
  return { x: Number(m[1]!.replace(/,/g, '')), y: Number(m[2]!.replace(/,/g, '')) };
}

/** 마스크 화면의 원본 픽셀이 칠해졌는가 (칠하는 캔버스는 원본 크기다) */
const painted = (page: Page, x: number, y: number) =>
  page
    .locator('canvas.mask-paint')
    .evaluate(
      (c: HTMLCanvasElement, [px, py]) =>
        c.getContext('2d')!.getImageData(px as number, py as number, 1, 1).data[3]! > 0,
      [x, y],
    );

/** 영역 분할 샘플 프로젝트를 만들고 첫 미확인 사진을 연다. 프로젝트 id를 돌려준다. */
async function segmentation(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 15_000 });
  await expect.poll(() => zoomOf(page)).toBeGreaterThan(0);
  return /\/p\/([^/]+)\//.exec(page.url())![1]!;
}

/** 검출 샘플: 자동 초안을 끄고 확인한 사진 IMG_001을 연다 */
async function bracket(page: Page) {
  await page.addInitScript(() => localStorage.setItem('mv.drafts.auto.recent-bracket', 'off'));
  await page.goto('/p/recent-bracket/data?fake=fast');
  await page.getByRole('button', { name: 'IMG_001.jpg, 확인됨' }).click();
  const boxes = page
    .getByRole('group', { name: /마우스로 드래그/ })
    .locator('button.box:not(.proposal)');
  await expect(boxes.first()).toBeVisible({ timeout: 15_000 });
  return boxes;
}

async function centre(page: Page) {
  await mask(page).evaluate((el) => el.scrollIntoView({ block: 'center' }));
}

test.describe('마스크 편집기의 공용 사진 보기', () => {
  test('800%에서 그린 사각형이 원본 픽셀에 정확히 칠해지고, 맞춤으로 돌아와도 그대로다', async ({
    page,
  }) => {
    await segmentation(page);
    await expect(toolbar(page).getByRole('button', { name: '밝기·대비' })).toBeVisible();
    await centre(page);
    await page.keyboard.press('1');
    await page.keyboard.press('r');
    for (let i = 0; i < 10 && (await zoomOf(page)) < 8; i++) {
      await page.keyboard.press('+');
      await page.waitForTimeout(20);
    }
    expect(await zoomOf(page)).toBeCloseTo(8, 3);
    const vb = (await viewport(page).boundingBox())!;
    const a = { x: vb.x + vb.width * 0.35, y: vb.y + vb.height * 0.35 };
    const b = { x: a.x + 160, y: a.y + 96 };
    await page.mouse.move(a.x, a.y);
    const pa = (await readout(page))!;
    await page.mouse.move(b.x, b.y);
    const pb = (await readout(page))!;
    // 800%에서 화면 160 px은 원본 20 px
    expect(pb.x - pa.x).toBeGreaterThanOrEqual(19);
    expect(pb.x - pa.x).toBeLessThanOrEqual(21);
    await page.mouse.move(a.x, a.y);
    await page.mouse.down();
    await page.mouse.move(b.x, b.y, { steps: 5 });
    await page.mouse.up();
    await expect(page.getByText(/저장 전 1획/)).toBeVisible();
    // 안쪽은 칠하고, 바깥 두 픽셀은 칠하지 않았다 (1 px 안에서 정확)
    expect(await painted(page, pa.x + 1, pa.y + 1)).toBe(true);
    expect(await painted(page, pb.x - 1, pb.y - 1)).toBe(true);
    expect(await painted(page, pa.x - 2, pa.y + 5)).toBe(false);
    expect(await painted(page, pb.x + 2, pb.y - 5)).toBe(false);
    expect(await painted(page, pa.x + 5, pa.y - 2)).toBe(false);
    // 맞춤으로 돌아와도 칠한 자리는 같다 (캔버스는 원본 좌표 그대로)
    await page.keyboard.press('0');
    await expect(toolbar(page).getByRole('button', { name: '맞춤' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(await painted(page, pa.x + 1, pa.y + 1)).toBe(true);
    expect(await painted(page, pa.x - 2, pa.y + 5)).toBe(false);
  });

  test('스페이스를 누른 채 끌면 칠하지 않고 사진을 옮기며, 밝기·대비는 사진에만 적용된다', async ({
    page,
  }) => {
    await segmentation(page);
    await centre(page);
    await page.keyboard.press('1');
    await page.keyboard.press('b');
    const fit = await zoomOf(page);
    await page.keyboard.press('+');
    await page.keyboard.press('+');
    await expect.poll(() => zoomOf(page)).toBeGreaterThan(fit * 1.5);
    const vb = (await viewport(page).boundingBox())!;
    // 넓은 작업 화면에서는 두 단계 확대로는 사진이 가로로 넘치지 않아 옮길 곳이 없다: 넘칠 때까지 더 확대한다
    const natural = await page
      .locator('canvas.mask-paint')
      .evaluate((c: HTMLCanvasElement) => c.width);
    for (let i = 0; i < 12 && natural * (await zoomOf(page)) < vb.width + 300; i += 1)
      await page.keyboard.press('+');
    expect(natural * (await zoomOf(page))).toBeGreaterThanOrEqual(vb.width + 300);
    const at = { x: vb.x + vb.width / 2, y: vb.y + vb.height / 2 };
    await page.mouse.move(at.x, at.y);
    const before = (await readout(page))!;
    await page.keyboard.down('Space');
    await page.mouse.down();
    await page.mouse.move(at.x - 120, at.y - 80, { steps: 6 });
    await page.mouse.up();
    await page.keyboard.up('Space');
    await page.mouse.move(at.x, at.y + 0.1);
    const after = (await readout(page))!;
    // 화면 120 px을 끌면 원본 120 / 배율 px만큼 옮겨진다
    const z = await zoomOf(page);
    expect(Math.abs(after.x - before.x - 120 / z)).toBeLessThanOrEqual(1.5);
    await expect(page.getByText(/저장 전 \d+획/)).toHaveCount(0);

    await toolbar(page).getByRole('button', { name: '밝기·대비' }).click();
    await page.getByRole('slider', { name: '밝기' }).fill('160');
    const img = viewport(page).locator('img.zs-photo').first();
    await expect.poll(() => img.evaluate((e) => getComputedStyle(e).filter)).toContain('1.6');
    expect(
      await page.locator('canvas.mask-paint').evaluate((e) => getComputedStyle(e).filter),
    ).toBe('none');
  });
});

test.describe('라벨 초안', () => {
  test('영역 분할: 박스를 영역으로 바꾼 초안을 채택하면 칠해지고, 사진은 확인 전 상태로 남는다', async ({
    page,
  }) => {
    await segmentation(page);
    await centre(page);
    // 자동 초안(확인한 사진으로 만든 초안)이 끝나기를 기다렸다가 모두 제외한다
    await expect(drafts(page).getByText(/시험한 결과 초안/)).toBeVisible({ timeout: 10_000 });
    const rejectAll = page.getByRole('button', { name: '모두 제외' });
    if (await rejectAll.isVisible()) await rejectAll.click();
    await expect(drafts(page).getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
    await expect(page.getByRole('button', { name: /모두 채택/ })).toHaveCount(0);
    await page.keyboard.press('1');
    await page.keyboard.press('g');
    await expect(drafts(page).getByRole('button', { name: /박스를 영역으로/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(drafts(page).getByText(/영역으로 바꿀 박스를 그리십시오/)).toBeVisible();
    const box = (await mask(page).boundingBox())!;
    await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.3);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.5, { steps: 5 });
    await page.mouse.up();
    await expect(drafts(page).getByText('이 사진의 초안 1개')).toBeVisible();
    await expect(page.locator('.draft-layer .draft-shape')).toHaveCount(1);
    await expect(page.locator('.draft-layer .draft-tag')).toHaveText('초안 1');
    // 초안은 이름표가 아니다: 아직 칠하지 않았다
    await expect(page.getByText('칠한 영역이 없습니다.')).toBeVisible();
    await page.keyboard.press('Escape');
    await page.keyboard.press('a');
    await expect(
      page.getByText('초안 1개를 채택했습니다. 사진 확인은 따로 하십시오.').first(),
    ).toBeVisible();
    await expect(page.getByText('칠한 종류: 균열')).toBeVisible();
    await expect(page.getByText('확인 전', { exact: true })).toBeVisible();
    await expect(page.locator('.draft-layer .draft-shape')).toHaveCount(0);
    await expect(page.getByText('확인한 사진 10 / 14장')).toBeVisible();
  });

  test('확인한 사진으로 만든 초안: 시험 결과와 기준을 보이고 다음 사진을 열면 초안을 만든다', async ({
    page,
  }) => {
    const id = await segmentation(page);
    const bar = drafts(page);
    await expect(bar.getByText(/시험한 결과 초안 \d+개 중 \d+개가 맞았고/)).toBeVisible({
      timeout: 10_000,
    });
    await expect(
      bar.getByText('초안의 50% 이상이 맞고 불량 표시의 30% 이상을 찾아야 합니다.'),
    ).toBeVisible();
    await expect(bar.getByText(/이 사진의 초안 \d+개/)).toBeVisible();
    await expect(
      bar.getByRole('list', { name: /이 사진의 초안/ }).getByText('확인한 사진'),
    ).toBeVisible();
    await expect(
      bar.getByText(/확인한 사진 [1-9]\d*장에서 시험한 결과.*불량 표시 [1-9]\d*개/),
    ).toBeVisible();
    await expect(bar.getByText(/미확인 사진을 열면 초안을 자동으로 만듭니다/)).toBeVisible();
    const jump = page.getByRole('button', { name: /초안 \d+개 검토/ });
    await expect(jump).toBeVisible();
    // 초안을 정하는 단추는 옆 칸 맨 위에 있다
    await expect(page.getByRole('button', { name: '모두 제외' })).toBeInViewport();
    await jump.click();
    await expect(bar).toBeFocused();
    // 자동 만들기를 끄면 이 브라우저에 프로젝트별로 기억한다
    await bar.getByRole('checkbox', { name: '다음 사진을 열면 자동으로 만들기' }).uncheck();
    await expect(bar.getByText(/자동 초안 만들기를 껐습니다/)).toBeVisible();
    await expect(bar.getByText(/초안을 자동으로 만듭니다/)).toHaveCount(0);
    expect(await page.evaluate((k) => localStorage.getItem(k), `mv.drafts.auto.${id}`)).toBe('off');
  });

  test('검출: 고른 박스와 비슷한 곳을 찾아 Shift+A로 모두 채택하면 박스가 늘고, 사진은 확인 전으로 돌아간다', async ({
    page,
  }) => {
    const boxes = await bracket(page);
    const count = await boxes.count();
    await boxes.first().click();
    await page.keyboard.press('f');
    const bar = drafts(page);
    await expect(bar.getByText(/이 사진의 초안 [1-9]\d*개/)).toBeVisible();
    const n = Number((await bar.locator('.draft-count').innerText()).match(/(\d+)개/)![1]);
    await expect(page.locator('.draft-layer .draft-shape')).toHaveCount(n);
    await expect(page.locator('.draft-layer .draft-tag').first()).toHaveText('초안 1');
    await expect(bar.getByText(`초안 ${n}개를 만들었습니다.`)).toBeVisible();
    await expect(bar.getByText(/초안은 채택하기 전까지 이름표가 아닙니다/)).toBeVisible();
    await page.keyboard.press('Shift+A');
    await expect(boxes).toHaveCount(count + n);
    await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
    // 채택한 사진은 확인 전 상태로 돌아간다 (사진 전체를 보고 다시 확인)
    await expect(page.getByRole('button', { name: 'IMG_001.jpg, 확인됨' })).toHaveCount(0);
  });

  test('다음 10장에서 찾은 초안을 한꺼번에 확인: 일부를 빼고 채택한다', async ({ page }) => {
    const boxes = await bracket(page);
    await boxes.first().click();
    const bar = drafts(page);
    await bar.locator('summary', { hasText: '찾을 범위' }).click();
    await bar.getByRole('radio', { name: '이 사진과 다음 10장' }).check();
    await expect(bar.getByText(/비공개 데이터 B의 불량 30장에서 찾은 비율 6% 이하/)).toBeVisible();
    await expect(bar.getByText(/비슷한 곳: .*Apache-2.0/)).toBeVisible();
    await bar.getByRole('button', { name: /비슷한 곳 찾기/ }).click();
    await expect(bar.getByText(/사진 \d+장에서 초안 \d+개를 만들었습니다./)).toBeVisible();
    const open = bar.getByRole('button', { name: /초안 한꺼번에 확인 \(\d+장\)/ });
    await expect(open).toBeEnabled();
    await open.click();
    const drawer = page.getByRole('dialog', { name: '초안 한꺼번에 확인' });
    await expect(drawer.locator('.draft-card').first()).toBeVisible();
    await expect(drawer.getByText(/선택한 초안 [1-9]\d*개/)).toBeVisible();
    const total = Number(
      (await drawer.getByText(/선택한 초안 \d+개/).innerText()).match(/초안 (\d+)개/)![1],
    );
    expect(total).toBeGreaterThan(1);
    await drawer.locator('.draft-card').last().scrollIntoViewIfNeeded();
    await expect(drawer.getByRole('button', { name: '선택한 초안 채택' })).toBeInViewport();
    await expect(drawer.getByText(/선택한 초안 \d+개/)).toBeInViewport();
    await drawer.locator('.draft-card-list input[type=checkbox]').first().uncheck();
    await expect(drawer.getByText(`선택한 초안 ${total - 1}개`, { exact: false })).toBeVisible();
    await drawer.getByRole('button', { name: '선택한 초안 채택' }).click();
    const ask = page.getByRole('alertdialog', { name: `사진 11장의 초안 ${total - 1}개` });
    // 묻는 동안에는 아무것도 저장하지 않았다: 목록이 그대로다
    await expect(page.locator('.draft-card')).toHaveCount(11);
    await ask.getByRole('button', { name: `초안 ${total - 1}개 채택` }).click();
    await expect(
      drawer.getByText(`초안 ${total - 1}개를 채택하고 0개를 제외했습니다.`),
    ).toBeVisible();
    // 남은 초안 하나는 목록에 남는다
    await expect(drawer.locator('.draft-card')).toHaveCount(1);
    await expect(drawer.locator('.draft-card-list input[type=checkbox]')).not.toBeChecked();
    await expect(drawer.getByRole('button', { name: '선택한 초안 채택' })).toBeDisabled();
    await expect(drawer.getByRole('button', { name: '선택한 초안 제외' })).toBeDisabled();
    await drawer.getByRole('button', { name: '모두 선택' }).click();
    await expect(drawer.locator('.draft-card-list input[type=checkbox]')).toBeChecked();
  });
});

test('보조 도구도 공용 사진 보기 안에서 확대하고 스페이스로 옮기며, 열고 닫아도 보던 자리가 이어진다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await page.getByRole('button', { name: '보조 도구' }).click();
  const stage = page.getByRole('group', { name: '불량 제안 영역' });
  await expect(stage).toBeVisible();
  await expect(toolbar(page)).toBeVisible();
  await stage.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await page.keyboard.press('Shift+0');
  await expect(toolbar(page).locator('.zs-zoom')).toHaveText('100%');
  const before = (await stage.boundingBox())!;
  const vb = (await viewport(page).boundingBox())!;
  await page.mouse.move(vb.x + vb.width / 2, vb.y + vb.height / 2);
  await page.keyboard.down('Space');
  await page.mouse.down();
  await page.mouse.move(vb.x + vb.width / 2 - 60, vb.y + vb.height / 2 - 40, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.up('Space');
  const after = (await stage.boundingBox())!;
  expect(before.x - after.x).toBeGreaterThan(30);
  // 보조 도구를 닫아도 보던 배율과 자리가 이어진다 (다시 열어도 같다)
  const seen = await zoomOf(page);
  await page.getByRole('button', { name: '보조 도구' }).click();
  await expect(stage).toHaveCount(0);
  await expect.poll(() => zoomOf(page)).toBeCloseTo(seen, 3);
  await page.getByRole('button', { name: '보조 도구' }).click();
  await expect(stage).toBeVisible();
  await expect.poll(() => zoomOf(page)).toBeCloseTo(seen, 3);
});
