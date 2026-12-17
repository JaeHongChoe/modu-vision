import { expect, type Locator, type Page } from '@playwright/test';

/**
 * 확인 창을 거쳐 운영 모델을 지정한다 (되돌리기도 같은 창이다).
 * 경고가 없어도 사유를 적는다: 사유는 언제나 적을 수 있고 경고가 있으면 필수다.
 */
export async function designate(page: Page, opener: Locator, reason = '시험에서 지정') {
  await opener.click();
  const dialog = page.getByRole('alertdialog');
  await dialog.getByLabel(/지정 사유/).fill(reason);
  await dialog.getByRole('button', { name: /^(운영 모델로 지정|이전 모델로 되돌리기)$/ }).click();
  await expect(dialog).toHaveCount(0);
}
