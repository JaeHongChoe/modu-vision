import { expect, test } from '@playwright/test';

test('다른 사람의 불합격을 되돌리기 전에 다른 의견으로 기록됨을 알립니다', async ({ page }) => {
  await page.goto(
    '/p/recent-screw/operate/inspect?fake=fast,decided-elsewhere&record=auto-pass-open',
  );
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review = page.getByLabel('한 장씩 확인');
  await review.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
  await review.getByRole('button', { name: '불합격으로 마감' }).click();
  await expect(
    page.getByText(/다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다/).first(),
  ).toBeVisible();
  await page.keyboard.press('Escape');
  const rejected = page.locator('table.run-table tbody tr', {
    hasText: '불합격으로 확정 · 다른 사용자',
  });
  await rejected.getByRole('button').first().click();
  await expect(review).toContainText('다른 사용자');
  // X11: 단추와 안내가 되돌리기가 아니라 다른 의견의 기록이라고 누르기 전에 말한다.
  await expect(review.getByRole('button', { name: '확정 되돌리기' })).toHaveCount(0);
  await expect(
    review.getByRole('button', { name: '다른 의견으로 기록', exact: true }),
  ).toBeEnabled();
  await expect(review).toContainText(/다른 의견/);
});
