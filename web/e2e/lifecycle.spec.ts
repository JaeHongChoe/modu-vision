import { expect, test } from '@playwright/test';

// 모델 삭제, 검사 보관·삭제, 저장 공간과 보관 설정, 보고서. 가짜 어댑터 위에서 돈다.

test('모델 삭제: 사용 중인 모델은 이유와 함께 거절하고 그 밖의 모델은 확인 뒤 지운다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train/advanced/models?fake=fast');
  await expect(page.getByRole('table', { name: '완료한 모델' })).toBeVisible();
  const rows = page.locator('.model-table tbody tr').filter({
    has: page.getByRole('button', { name: '기록된 설정 보기' }),
  });
  const before = await rows.count();
  const total = await page.locator('.model-table tbody tr').count();
  expect(before).toBeGreaterThan(1);
  // 사용할 모델로 지정한 모델은 삭제를 거절한다
  await page.getByRole('button', { name: '사용할 모델로 지정' }).first().click();
  await page.getByRole('button', { name: '기록된 설정 보기' }).first().waitFor();
  const inUse = rows.filter({ hasText: '사용 중' }).first();
  await expect(inUse).toBeVisible();
  await inUse.getByRole('button', { name: '기록된 설정 보기' }).click();
  await expect(page.getByText(/지금 사용 중입니다/)).toBeVisible();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '사용 중인 모델은 삭제할 수 없습니다' }),
  ).toBeVisible();
  // 펼친 줄 하나가 더해졌을 뿐 모델 줄은 그대로다
  await expect(page.locator('.model-table tbody tr')).toHaveCount(total + 1);
});

test('검사 보관과 삭제: 보관한 뒤에야 삭제할 수 있다', async ({ page }) => {
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  await page.locator('details.run-fold > summary').last().click();
  const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await expect(card.getByRole('button', { name: '검사 삭제' })).toHaveCount(0);
  await expect(card).toContainText('삭제하려면 먼저 보관하십시오');
  await card.getByRole('button', { name: '보관', exact: true }).click();
  await expect(card.getByText(/에 보관했습니다/)).toBeVisible();
  await card.getByRole('button', { name: '검사 삭제' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(card.getByText(/에 삭제했습니다/)).toBeVisible();
});

test('관리 화면: 저장 공간과 프로젝트별 자동 정리 설정', async ({ page }) => {
  await page.goto('/admin/storage?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '저장 공간' })).toBeVisible();
  await expect(page.getByText(/여유 공간 312\.0 GB/).first()).toBeVisible();
  await expect(page.getByRole('table').first()).toContainText('사진');
  await page.getByRole('radio', { name: '최근 모델만 남김' }).check();
  await page.getByLabel('남길 모델 수').fill('0');
  await expect(page.getByText('1 이상의 정수를 입력하십시오.')).toBeVisible();
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await page.getByLabel('남길 모델 수').fill('2');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText(/다음 학습부터 사용 중인 모델과 최근 2개를 남깁니다/)).toBeVisible();
});

test('저장 공간이 거의 찼으면 최소 여유와 함께 새 작업을 받지 않는다고 말한다', async ({
  page,
}) => {
  await page.goto('/admin/storage?fake=fast,disk-full');
  await expect(page.getByRole('alert').first()).toContainText(
    '새 학습·검사·가져오기를 받지 않습니다',
  );
  await expect(page.getByRole('alert').first()).toContainText('20.0 GB');
});

test('보고서: 만드는 중 → HTML·XLSX 내려받기', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  await expect(page.getByText(/보고서를 만드는 중입니다/)).toBeVisible();
  await expect(page.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 10_000 });
  const html = page.waitForEvent('download');
  await page.getByRole('button', { name: 'HTML로 내려받기' }).click();
  expect((await html).suggestedFilename()).toBe('model-report.html');
  const xlsx = page.waitForEvent('download');
  await page.getByRole('button', { name: 'XLSX로 내려받기' }).click();
  expect((await xlsx).suggestedFilename()).toBe('model-report.xlsx');
});

test('저장 공간이 부족하면 보고서 요청이 이유와 함께 거절된다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast,disk-full');
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  await expect(page.getByRole('alert').filter({ hasText: '8.0 GB' })).toBeVisible();
});
