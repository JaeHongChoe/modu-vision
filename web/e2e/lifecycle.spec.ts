import { captureLabelPage } from './label-page';
import { expect, test } from '@playwright/test';

// 모델 삭제, 검사 보관·삭제, 저장 공간과 보관 설정, 보고서. 가짜 어댑터 위에서 돈다.

test('모델 삭제: 사용 중인 모델은 이유와 함께 거절하고 그 밖의 모델은 확인 뒤 지운다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  await expect(page.getByRole('table', { name: '완료한 모델' })).toBeVisible();
  const rows = page.locator('.model-table tbody tr').filter({
    has: page.getByRole('button', { name: '기록된 설정 보기' }),
  });
  const before = await rows.count();
  const total = await page.locator('.model-table tbody tr').count();
  expect(before).toBeGreaterThan(1);
  // 운영 모델은 삭제를 거절한다 (예시 프로젝트는 업그레이드 때 이전한 운영 모델이 있다)
  const inUse = rows.filter({ hasText: '운영 중' }).first();
  await expect(inUse).toBeVisible();
  const number = (await inUse.getByRole('rowheader').innerText()).match(/번호 \S+/)?.[0];
  expect(number).toBeTruthy();
  await inUse.getByRole('button', { name: '기록된 설정 보기' }).click();
  await expect(page.getByText(/지금 사용 중입니다/)).toBeVisible();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  await expect(page.getByRole('alertdialog')).toContainText(number!);
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '운영 모델은 삭제할 수 없습니다' }),
  ).toBeVisible();
  // 펼친 줄 하나가 더해졌을 뿐 모델 줄은 그대로다
  await expect(page.locator('.model-table tbody tr')).toHaveCount(total + 1);
});

test('검사 보관과 삭제: 보관한 뒤에야 삭제할 수 있다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=ending-holds');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  await page.locator('details.run-fold > summary').last().click();
  const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await expect(card.getByRole('button', { name: '검사 삭제' })).toHaveCount(0);
  await expect(card).toContainText('삭제하려면 먼저 보관하십시오');
  await card.getByRole('button', { name: '보관', exact: true }).click();
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '보관', exact: true })
    .click();
  await expect(card.getByText(/에 보관했습니다/)).toBeVisible();
  await card.getByRole('button', { name: '검사 삭제' }).click();
  await expect(page.getByRole('alertdialog')).toContainText(
    '프로젝트 전체의 합격을 보류한 기록 2건',
  );
  await expect(page.getByRole('alertdialog')).toContainText(
    '같은 파일 이름의 합격을 보류한 기록 1건',
  );
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(card).toHaveCount(0);
  const receipt = page.getByRole('heading', { name: '삭제 기록' }).locator('..');
  await expect(receipt.getByText(/에 삭제했습니다/)).toBeVisible();
  await expect(receipt).toContainText('결정 기록과 이미 만든 보고서');
  await expect(page.getByRole('heading', { name: '삭제한 검사입니다' })).toBeVisible();
  await expect(page.locator('.run-fold')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /확인 시작|보고서|복사/ })).toHaveCount(0);
  await expect(page.getByRole('link', { name: /결과 파일/ })).toHaveCount(0);
  await page.getByRole('link', { name: '검사 목록', exact: true }).click();
  await expect(page.getByRole('heading', { name: '검사 기록' })).toBeVisible();
});

test('관리 화면: 저장 공간과 프로젝트별 자동 정리 설정', async ({ page }) => {
  await page.goto('/admin/storage?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '저장 공간' })).toBeVisible();
  await expect(page.getByText(/여유 공간 312\.0 GiB/).first()).toBeVisible();
  await expect(page.getByRole('table', { name: '전체 프로젝트와 공용 캐시' })).toContainText(
    '사진',
  );
  const volume = page.getByRole('progressbar', { name: /저장 볼륨 사용률/ });
  await expect(volume).toHaveAttribute('aria-valuetext', '37.6%');
  const rate = Number(await volume.getAttribute('aria-valuenow'));
  expect(rate).toBeCloseTo(37.6, 1);
  expect(Math.round(rate)).toBe(38);
  await expect(
    page
      .getByRole('region', { name: '서버 전체' })
      .getByRole('heading', { name: '저장 볼륨 사용률 37.6%' }),
  ).toBeVisible();
  await expect(page.getByRole('table', { name: '선택한 프로젝트 사용량' })).toBeVisible();
  await expect(page.getByRole('progressbar', { name: /저장 볼륨 사용률/ })).toHaveCount(1);
  await page.getByText('이 프로젝트가 있는 저장 볼륨').click();
  await expect(page.getByRole('progressbar', { name: /저장 볼륨 사용률/ })).toHaveCount(2);
  // 백업은 서버 전체 아래의 자기 구역이다. 단일 사용자 설치에는 예약과 기록이 없다고 말한다
  await expect(page.getByRole('region', { name: '백업' })).toContainText(
    '로그인 없는 단일 사용자 설치에는 서버 백업 예약과 기록이 없습니다',
  );
  await page.getByRole('radio', { name: '최근 모델만 남김' }).check();
  await page.getByLabel('남길 모델 수').fill('0');
  await expect(page.getByText('1 이상의 정수를 입력하십시오.')).toBeVisible();
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await page.getByLabel('남길 모델 수').fill('2');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText(/다음 학습부터 운영 모델과 최근 2개를 남깁니다/)).toBeVisible();
});

test('저장 공간이 거의 찼으면 최소 여유와 함께 새 작업을 받지 않는다고 말한다', async ({
  page,
}) => {
  await page.goto('/admin/storage?fake=fast,disk-full');
  await expect(page.getByRole('alert').first()).toContainText(
    '새 학습·검사·가져오기를 받지 않습니다',
  );
  await expect(page.getByRole('alert').first()).toContainText('20.0 GiB');
});

test('보고서: 만드는 중 → HTML·XLSX 내려받기', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  await expect(page.getByText(/보고서를 만드는 중입니다/)).toBeVisible();
  await expect(page.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 10_000 });
  const html = page.waitForEvent('download');
  await page.getByRole('button', { name: 'HTML로 내려받기' }).click();
  expect((await html).suggestedFilename()).toMatch(
    /_모델 결과 보고서_\d{4}-\d{2}-\d{2}_\d{4}\.html$/,
  );
  await expect(page.getByText('HTML 파일 내려받기를 시작했습니다.')).toBeVisible();
  const xlsx = page.waitForEvent('download');
  await page.getByRole('button', { name: 'XLSX로 내려받기' }).click();
  await expect(page.getByText('XLSX 파일 내려받기를 시작했습니다.')).toBeVisible();
  await captureLabelPage(page, 'report');
  expect((await xlsx).suggestedFilename()).toMatch(
    /_모델 결과 보고서_\d{4}-\d{2}-\d{2}_\d{4}\.xlsx$/,
  );
});

test('저장 공간이 부족하면 보고서 요청이 이유와 함께 거절된다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast,disk-full');
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  await expect(page.getByRole('alert').filter({ hasText: '8.0 GiB' })).toBeVisible();
});

test('삭제 전 보류 건수를 읽는 동안 두 번 누를 수 없고 읽지 못하면 경고한다', async ({ page }) => {
  const warning = '불합격 기록에 따른 합격 보류 건수를 확인할 수 없습니다.';
  await page.goto('/?fake=fast&record=holds-unavailable');
  const menu = page.getByRole('button', { name: "'포장 부품 종류' 더보기" });
  await menu.click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  await expect(menu).toBeDisabled();
  await expect(menu).toContainText('보류 확인 중');
  await expect(page.getByRole('alertdialog')).toContainText(warning);

  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=holds-unavailable');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  await page.locator('details.run-fold > summary').last().click();
  const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await card.getByRole('button', { name: '보관', exact: true }).click();
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '보관', exact: true })
    .click();
  await card.getByRole('button', { name: '검사 삭제' }).click();
  await expect(card.getByRole('button', { name: /보류 확인 중/ })).toBeDisabled();
  await expect(page.getByRole('alertdialog')).toContainText(warning);
});
