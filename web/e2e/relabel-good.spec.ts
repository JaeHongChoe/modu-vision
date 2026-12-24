import { expect, test } from '@playwright/test';

// 놓친 불량(정답은 불량, 모델은 양품)의 이름표를 양품으로 바꾸면 그 불량이 학습·평가 자료에서 빠진다.
// 결과 화면은 한 번 누름으로 바꾸지 않고, 사유를 적어 확인한 뒤에만 바꾼다. 가짜 어댑터 위에서 돈다.

test('놓친 불량을 양품으로 바꾸려면 사유를 적어 확인해야 한다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });

  const missed = page.locator('article.wrong').first();
  await missed.getByRole('button', { name: '이름표 바꾸기', exact: true }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByRole('heading')).toContainText('놓친 불량의 이름표를');
  const confirm = dialog.getByRole('button', { name: /변경$/ });
  // 사유가 없으면 바꿀 수 없다
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel('바꾸는 사유').fill(' ');
  await expect(confirm).toBeDisabled();
  // 바꾸지 않으면 아무것도 바뀌지 않는다
  await dialog.getByRole('button', { name: '바꾸지 않음' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('article.wrong.fixed')).toHaveCount(0);
  // 사유를 적고 확인하면 바뀐다
  await missed.getByRole('button', { name: '이름표 바꾸기', exact: true }).click();
  const reason = '확대해 보니 이물이 아니라 조명 반사';
  await dialog.getByLabel('바꾸는 사유').fill(reason);
  await expect(confirm).toBeEnabled();
  await confirm.click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('article.wrong.fixed')).toHaveCount(1);
  await expect(page.locator('article.wrong.fixed')).toContainText(reason);
});
