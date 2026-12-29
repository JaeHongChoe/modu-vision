import { expect, test } from '@playwright/test';

// 후보를 비교하는 학습에서 가림이 적용되지 않은 모델은 결과 확인 화면에서 그 사실과 다음 행동을 말한다.
for (const size of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
]) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    test('가림 없이 학습한 후보의 결과 화면은 다시 학습하라고 한다', async ({ page }) => {
      await page.goto('/p/recent-screw/result?fake=fast&record=region-lost');
      const line = page.getByTestId('region-lost');
      await expect(line).toContainText('가리지 않은 사진으로 학습했습니다. 다시 학습하십시오.');
      await expect(line).toBeInViewport();
      if (process.env.MV_E2E_SHOTS)
        await page.screenshot({
          path: `${process.env.MV_E2E_SHOTS}/r237-result-${size.width}.png`,
        });
      await page.goto('/p/recent-screw/result?fake=fast');
      await expect(page.locator('.result-page')).toBeVisible();
      await expect(line).toHaveCount(0);
    });
  });
}
