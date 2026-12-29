import { expect, test } from '@playwright/test';

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  for (const scale of [1, 1.25]) {
    test(`가린 곳과 사유, 저장을 함께 봅니다 (${width}, ${scale})`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await page.goto('/p/recent-screw/settings/region?fake=fast');
      const photo = page.getByTestId('region-stage');
      await expect(photo).toBeVisible();
      await page.evaluate(async (factor) => {
        await document.fonts.ready;
        const root = document.documentElement;
        const style = getComputedStyle(root);
        for (const name of Array.from(style).filter((key) => key.startsWith('--fs-'))) {
          root.style.setProperty(name, parseFloat(style.getPropertyValue(name)) * factor + 'px');
        }
      }, scale);
      await page.getByRole('button', { name: '제외 영역 □' }).click();
      const box = (await photo.boundingBox())!;
      await page.mouse.move(box.x + box.width / 4, box.y + box.height / 4);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 5 });
      await page.mouse.up();
      await page.getByRole('radio', { name: '가리고 검사하지 않음' }).check();
      const reason = page.getByLabel('가리는 사유');
      await expect(reason).toBeVisible();
      const save = page.getByRole('button', { name: '검사 영역 저장' });
      if (process.env.SB_SHOTS) {
        for (const colorScheme of ['light', 'dark'] as const) {
          await page.emulateMedia({ colorScheme });
          await page.waitForTimeout(200);
          await page.screenshot({
            path: `${process.env.SB_SHOTS}/region-${width}-${scale}-${colorScheme}.png`,
          });
        }
        console.log(
          width,
          scale,
          await photo.boundingBox(),
          await reason.boundingBox(),
          await save.boundingBox(),
        );
      }
      expect(await page.evaluate(() => scrollY)).toBe(0);
      for (const part of [photo, reason, save]) await expect(part).toBeInViewport({ ratio: 0.999 });
      expect((await photo.boundingBox())!.height).toBeGreaterThanOrEqual(height * 0.59);
      await page.keyboard.press('Tab');
      await expect(reason).toBeFocused();
      await reason.fill('고정 지그');
      for (let i = 0; i < 3; i++) {
        await page.keyboard.press('Tab');
        await expect(page.locator(':focus')).toBeInViewport({ ratio: 0.999 });
      }
      await expect(save).toBeFocused();
      await expect(photo).toBeInViewport({ ratio: 0.999 });
    });
  }
}
