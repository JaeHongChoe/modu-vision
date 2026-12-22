import { expect, test } from '@playwright/test';

// 놓친 불량(정답은 불량, 모델은 양품)의 이름표를 양품으로 바꾸면 그 불량이 학습·평가 자료에서 빠진다.
// 결과 화면은 바로 바꾸는 단추를 두지 않고, 사유를 적어 다른 사람에게 확인을 맡기게 한다. 가짜 어댑터 위에서 돈다.

test('놓친 불량의 이름표는 사유를 적어 다른 사람에게 확인을 요청해야 한다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });

  const missed = page.locator('.wrong-group.missed article.wrong').first();
  await expect(missed.getByRole('button', { name: '이름표 바꾸기' })).toHaveCount(0);
  const ask = missed.getByRole('button', { name: '확인 요청', exact: true });
  await ask.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByRole('heading')).toHaveText('이름표 확인을 다른 사람에게 요청합니다');
  const submit = dialog.getByRole('button', { name: '확인 요청', exact: true });
  // 사유가 없으면 요청할 수 없다
  await expect(submit).toBeDisabled();
  await dialog.getByLabel('요청 사유').fill(' ');
  await expect(submit).toBeDisabled();
  await dialog.getByRole('button', { name: '취소', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(missed.locator('.label-request')).toHaveCount(0);
  // 요청해도 이름표는 바뀌지 않고, 확인 대기라고 밝힌다
  await ask.click();
  const reason = '확대해 보니 이물이 아니라 조명 반사';
  await dialog.getByLabel('요청 사유').fill(reason);
  await submit.click();
  await expect(dialog).toHaveCount(0);
  await expect(missed.locator('.label-request')).toContainText('확인 대기');
  await expect(missed.locator('.label-request')).toContainText(reason);
  await expect(page.locator('article.wrong.fixed')).toHaveCount(0);
  await expect(ask).toHaveCount(0);
  // 취소하면 다시 요청할 수 있고, 취소한 기록은 남는다
  await missed.getByRole('button', { name: '요청 취소' }).click();
  await expect(ask).toBeVisible();
  await expect(missed.locator('.label-request')).toContainText('요청 취소');
});
