import { expect, test } from '@playwright/test';

// 현장 사진으로 학습한 운영 모델을 고정한 평가 사진 비교 없이 지정했으면 결과 확인 화면이 한 줄로 말하고, 비교하는 화면으로 간다.
for (const size of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
]) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    test('비교하지 않고 지정한 운영 모델의 결과 화면', async ({ page }) => {
      await page.goto('/p/recent-screw/result?fake=fast');
      await expect(page.locator('.result-page')).toBeVisible();
      const line = page.getByTestId('designated-uncompared');
      await expect(line).toHaveCount(0);

      await page.goto('/p/recent-screw/result?fake=fast&record=uncompared');
      await expect(line).toContainText('고정한 평가 사진으로 비교하지 않고 지정했습니다.');
      await expect(line).toBeInViewport();
      if (process.env.MV_E2E_SHOTS)
        await page.screenshot({
          path: `${process.env.MV_E2E_SHOTS}/r247-result-${size.width}.png`,
        });
      await line.getByRole('link').click();
      await expect(page).toHaveURL(/\/operate\/model\/field/);
    });
  });
}
