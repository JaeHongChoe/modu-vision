import { expect, test } from '@playwright/test';

/** 운영 → 모델 → 첫날 기준 맞춤 (가짜 어댑터): 전후 비교, 사유 없이 적용 거절, 적용·이력·되돌리기. */
test('첫날 기준 맞춤을 사유와 함께 적용하고 되돌립니다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/calibration?fake=fast');
  await expect(page.getByRole('heading', { name: '첫날 기준 맞춤', level: 1 })).toBeVisible();
  const compare = page.getByTestId('calibration-compare');
  await expect(compare).toContainText('확인 없이 불합격되는 양품');
  await expect(compare).toContainText('29장');
  await expect(compare).toContainText('2장');
  await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
  await expect(page.getByText('사유를 입력하십시오.')).toBeVisible();
  await page.getByLabel('사유').first().fill('첫 묶음 340장을 모두 확인했습니다.');
  await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
  await expect(page.getByText('맞춘 기준을 적용했습니다.', { exact: false })).toBeVisible();
  await expect(page.getByText('첫 묶음 340장을 모두 확인했습니다.')).toBeVisible();
  await page.getByLabel('사유').last().fill('되돌림 확인');
  await page.getByRole('button', { name: '이전 기준으로 되돌리기' }).click();
  await expect(page.getByText('이전 기준으로 되돌렸습니다.', { exact: false })).toBeVisible();
  const scroll = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(scroll).toBeLessThanOrEqual(0);
});

test('검출에서 첫날 기준 맞춤을 위해 운영 모델 지정을 권하지 않는다', async ({ page }) => {
  await page.goto('/p/recent-bracket/operate/model?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '운영 모델' })).toBeVisible();
  await expect(page.getByRole('link', { name: '첫날 기준 맞춤' })).toHaveCount(0);
  await page.goto('/p/recent-bracket/operate/model/calibration?fake=fast');
  await expect(page.getByText('첫날 기준 맞춤은 양품/불량 분류 모델에서만 씁니다.')).toBeVisible();
  await expect(page.getByText(/운영 모델을 지정한 뒤/)).toHaveCount(0);
  await page.getByRole('link', { name: '운영 모델과 지정 이력 보기' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '운영 모델' })).toBeVisible();
});
