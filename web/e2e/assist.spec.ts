import { expect, test } from '@playwright/test';
import { capture, draw } from '../e2e-support/assist';

test('보조 도구로 제안한 박스는 채택 후 되돌릴 수 있습니다', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  const assist = page.getByRole('button', { name: '보조 도구' });
  await assist.click();
  const stage = page.getByRole('group', { name: '불량 제안 영역' });
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await capture(page, 'box-empty');
  await stage.scrollIntoViewIfNeeded();
  const area = (await stage.boundingBox())!;
  await page.mouse.move(area.x + area.width * 0.44, area.y + area.height * 0.57);
  await page.mouse.down();
  await page.mouse.move(area.x + area.width * 0.61, area.y + area.height * 0.71, { steps: 4 });
  await page.mouse.up();
  await expect(stage.locator('.proposal')).toBeVisible();
  await capture(page, 'box-proposal');
  await stage.press('r');
  await expect(stage.locator('.proposal')).toHaveCount(0);
  await stage.click();
  await expect(stage.locator('.proposal')).toBeVisible();
  await stage.press('a');
  await expect(stage.locator('.proposal')).toHaveCount(0);
  await assist.click();
  const boxes = page.locator('.stage button.box');
  await expect(boxes).toHaveCount(1);
  await page.keyboard.press('Control+z');
  await expect(boxes).toHaveCount(0);
});

for (const method of ['hand', 'box', 'point'] as const) {
  test('합성 결함 10개 ' + method, async ({ page }) => {
    test.setTimeout(180000);
    await page.goto('/p/recent-bracket/data?fake=fast');
    let elapsed = 0,
      hits = 0;
    // Use generated photos with known annotations as ground truth. Remove their boxes before timing.
    for (const index of [0, 1, 2, 4, 5, 6, 8, 9, 10, 12]) {
      await page.locator('.strip button.thumb').nth(index).click();
      const stage = page.locator('.stage');
      const boxes = stage.locator('button.box');
      const rect = await boxes
        .first()
        .evaluate((el) =>
          ['left', 'top', 'width', 'height'].map(
            (k) => parseFloat((el as HTMLElement).style.getPropertyValue(k)) / 100,
          ),
        );
      while (await boxes.count()) {
        await boxes.first().click();
        await page.keyboard.press('Delete');
      }
      await expect(page.locator('.save-line')).toContainText('저장됨');
      elapsed += await draw(page, method, rect);
      const [x, y, w, h] = rect as [number, number, number, number];
      const [l, t, r, b] = (await boxes
        .first()
        .evaluate((el) =>
          ['left', 'top', 'width', 'height'].map(
            (k) => parseFloat((el as HTMLElement).style.getPropertyValue(k)) / 100,
          ),
        )) as [number, number, number, number];
      const ix =
        Math.max(0, Math.min(l + r, x + w) - Math.max(l, x)) *
        Math.max(0, Math.min(t + b, y + h) - Math.max(t, y));
      if (ix / (r * b + w * h - ix) >= 0.7) hits++;
    }
    console.log(
      'fake benchmark',
      method,
      Math.round(elapsed),
      'ms',
      method === 'hand' ? 10 : 40,
      'editing actions',
      hits,
      '/10 IoU>=0.7',
    );
  });
}

test('추천 순서는 선택한 뒤에만 미확인 사진과 이유를 보여줍니다', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  const toggle = page.getByRole('checkbox', { name: '추천 순서' });
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(
    page.getByText('등록된 사진에 확인할 이름표가 남아 있습니다.').first(),
  ).toBeVisible();
  await capture(page, 'recommended-order');
  await toggle.uncheck();
  await expect(page.getByText('등록된 사진에 확인할 이름표가 남아 있습니다.')).toHaveCount(0);
});

test('사진 열람 권한만 있으면 보조 도구를 표시하지 않습니다', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?role=viewer');
  await expect(page.locator('#main img').first()).toBeVisible();
  await expect(page.getByRole('button', { name: '보조 도구' })).toHaveCount(0);
});
