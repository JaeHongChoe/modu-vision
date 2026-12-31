import { expect, test, type Page } from '@playwright/test';

/**
 * 확정 보호가 재는 "사진이 화면에 보인 시간"은 사람이 볼 수 있던 시간이어야 한다.
 * 사진이 한 줄만 걸쳐 있거나 다른 창에 완전히 가려진 동안의 확정은 받지 않는다.
 */
async function openReview(page: Page, query = '') {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast' + query);
  const folder = page.getByRole('radio', { name: '서버 폴더' });
  // 좁은 창에서는 아래에 붙은 시작 막대가 이 선택을 가린다: 사람처럼 스크롤해 보이게 한 뒤 고른다
  await folder.evaluate((el) => el.scrollIntoView({ block: 'center', behavior: 'instant' }));
  await folder.check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  // 좁은 창에서는 안내 줄 때문에 사진 칸의 아래쪽이 화면 밖에 있을 수 있다. 합격은 사진 칸 전체가 보여야 받는다.
  await page.locator('.review-image').evaluate((node) => node.scrollIntoView({ block: 'end' }));
  await page.locator('.review[data-confirm-photo]').waitFor();
}

test('사진이 한 줄만 보일 때에는 합격 키를 받지 않는다', async ({ page }) => {
  await openReview(page);
  // 사진과 단추가 위아래로 놓이는 좁은 창
  await page.setViewportSize({ width: 580, height: 300 });
  const picture = page.locator('.review-image');
  const heading = page.locator('.review h2 .mono');
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  for (let i = 0; i < 15 && !(await pass.isVisible()); i++) await page.keyboard.press(']');
  await expect(pass).toBeVisible();
  // 사진의 아래쪽 2픽셀만 화면 위쪽에 남긴다.
  const visible = await picture.evaluate((node) => {
    window.scrollBy(0, node.getBoundingClientRect().bottom - 2);
    return node.getBoundingClientRect().bottom;
  });
  expect(visible).toBeGreaterThan(0);
  expect(visible).toBeLessThan(4);
  const before = await heading.innerText();
  await page.waitForTimeout(700);
  await page.keyboard.press('p');
  await page.waitForTimeout(700);
  if (await page.locator('.decide-armed').count()) await page.keyboard.press('Enter');
  await page.waitForTimeout(500);
  const saved = (await page.locator('.review-last').allTextContents()).join('');
  expect(saved).not.toContain(before + ' · 합격으로 확정');
});

test('도우미 창이 사진을 완전히 가린 동안에는 확정 키를 받지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 420, height: 800 });
  await openReview(page, '&assistant=idle');
  await page.locator('.assistant-toggle').first().click();
  const panel = page.locator('[data-assistant-panel]');
  await expect(panel).toBeVisible();
  const uncovered = await page.locator('.review-image').evaluate((node) => {
    const box = node.getBoundingClientRect();
    const over = document.querySelector('[data-assistant-panel]')!;
    let seen = 0;
    for (let i = 1; i < 10; i++)
      for (let j = 1; j < 10; j++) {
        const y = box.top + (box.height * j) / 10;
        const top = document.elementFromPoint(box.left + (box.width * i) / 10, y);
        if (y >= 0 && y < innerHeight && !over.contains(top)) seen++;
      }
    return seen;
  });
  expect(uncovered).toBe(0);
  await panel.locator('button').first().focus();
  await page.waitForTimeout(700);
  await page.keyboard.press('f');
  await page.waitForTimeout(700);
  const saved = (await page.locator('.review-last').allTextContents()).join('');
  expect(saved).not.toContain('확정해 서버에 기록했습니다');
});

test('눕힌 휴대전화처럼 낮은 창에서도 사진을 보면서 확정 단추를 누를 수 있다', async ({ page }) => {
  await openReview(page);
  const heading = page.locator('.review h2 .mono');
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  for (let i = 0; i < 15 && !(await pass.isVisible()); i++) await page.keyboard.press(']');
  await page.setViewportSize({ width: 844, height: 390 });
  await page.locator('.review-grid').evaluate((node) => node.scrollIntoView({ block: 'end' }));
  await expect(pass).toBeInViewport({ ratio: 1 });
  await expect(page.locator('.review-image')).toBeInViewport({ ratio: 0.5 });
  await expect(pass).toBeEnabled();
  const before = await heading.innerText();
  await pass.click();
  // 모델이 양품으로 보지 않은 사진은 안내가 나온 뒤 한 번 더 누른다. 단추의 이름은 바뀌지 않는다.
  const armed = page.locator('.decide-armed');
  await expect(armed.or(page.locator('.review-last', { hasText: before }))).toBeVisible();
  if (await armed.isVisible()) {
    await expect(pass).toBeEnabled();
    await pass.click();
  }
  await expect(page.locator('.review-last')).toContainText(before + ' · 합격으로 확정');
});

/** 사진 칸에 고르게 놓은 25점 가운데 화면에서 보이는 점의 수 */
const pointsSeen = (page: Page) =>
  page.locator('.review-image').evaluate((node) => {
    const b = node.getBoundingClientRect();
    let seen = 0;
    for (let i = 0; i < 5; i++)
      for (let j = 0; j < 5; j++) {
        const x = b.left + 6 + ((b.width - 12) * i) / 4;
        const y = b.top + 6 + ((b.height - 12) * j) / 4;
        if (node.contains(document.elementFromPoint(x, y))) seen++;
      }
    return seen;
  });

async function toPassButton(page: Page) {
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  for (let i = 0; i < 15 && !(await pass.isVisible()); i++) await page.keyboard.press(']');
  await expect(pass).toBeVisible();
  return pass;
}

test('사진의 윗줄이 머리글 뒤에 있으면 합격은 받지 않고 불합격은 받는다', async ({ page }) => {
  // 사진과 단추가 위아래로 놓여 화면을 스크롤하는 창
  await page.setViewportSize({ width: 820, height: 700 });
  await openReview(page);
  const pass = await toPassButton(page);
  const heading = page.locator('.review h2 .mono');
  await page.locator('.review-image').evaluate((node) => {
    const bar = document.querySelector('.top')!.getBoundingClientRect().bottom;
    window.scrollBy(0, node.getBoundingClientRect().top - bar + 20);
  });
  await expect.poll(() => pointsSeen(page)).toBe(20);
  await expect(page.locator('.decide-status')).toHaveText(
    '사진 전체가 화면에 보이지 않아 합격을 받지 않습니다. 창을 넓히거나 사진을 가린 창을 닫으십시오.',
  );
  await expect(pass).toBeDisabled();
  const no = await heading.innerText();
  await page.waitForTimeout(700);
  await page.keyboard.press('p');
  await page.waitForTimeout(500);
  await expect(page.locator('.decide-armed')).toHaveCount(0);
  await expect(heading).toHaveText(no);
  await expect(page.locator('.review-last')).not.toContainText('확정해 서버에 기록했습니다');

  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled();
  await page.keyboard.press('f');
  await expect(page.locator('.review-last')).toContainText(`${no} · 불합격으로 확정`);
});

test('910×512 창에서 사진 전체가 보이면 합격을 받고, 한 모서리라도 가리면 받지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 910, height: 512 });
  await openReview(page);
  const pass = await toPassButton(page);
  await expect(pass).toBeEnabled();
  expect(await pointsSeen(page)).toBe(25);
  await page.evaluate(() => {
    const b = document.querySelector('.review-image')!.getBoundingClientRect();
    const cover = document.createElement('div');
    cover.id = 'cover';
    cover.style.cssText = `position:fixed;z-index:99;background:#333;left:${b.right - 30}px;top:${b.bottom - 30}px;width:30px;height:30px`;
    document.body.append(cover);
  });
  await expect(pass).toBeDisabled();
  expect(await pointsSeen(page)).toBe(24);
  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled();
  await page.evaluate(() => document.getElementById('cover')!.remove());
  await expect(pass).toBeEnabled();
  const no = await page.locator('.review h2 .mono').innerText();
  await pass.click();
  const armed = page.locator('.decide-armed');
  await expect(armed.or(page.locator('.review-last', { hasText: no }))).toBeVisible();
  if (await armed.isVisible()) {
    await expect(pass).toBeEnabled();
    await pass.click();
  }
  await expect(page.locator('.review-last')).toContainText(`${no} · 합격으로 확정`);
});

test('910×512 창에서 사진을 확대해도 사진 칸 전체가 보이면 합격을 받는다', async ({ page }) => {
  await page.setViewportSize({ width: 910, height: 512 });
  await openReview(page);
  const pass = await toPassButton(page);
  await page.locator('.review-image').getByRole('button', { name: '100%', exact: true }).click();
  await page.locator('.review-image').getByRole('button', { name: '확대' }).first().click();
  await expect(pass).toBeEnabled();
  expect(await pointsSeen(page)).toBe(25);
  await page.evaluate(() => {
    const b = document.querySelector('.review-image .zs-viewport')!.getBoundingClientRect();
    const cover = document.createElement('div');
    cover.style.cssText = `position:fixed;z-index:99;background:#333;left:${b.left}px;top:${b.bottom - 30}px;width:${b.width}px;height:30px`;
    document.body.append(cover);
  });
  await expect(pass).toBeDisabled();
  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled();
});
