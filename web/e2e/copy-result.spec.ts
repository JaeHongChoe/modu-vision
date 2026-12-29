import { expect, test } from '@playwright/test';

// 판정별 복사: 마친 뒤 어디에(하위 폴더) 무엇을 몇 장 복사했는지 화면에 남고, 폴더 이름은 사람이 읽을 수 있다
test('판정별 복사: 마치면 하위 폴더 이름과 판정별 장수를 화면에 남기고, 식별자를 쓰지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  // 확인할 사진이 남아 있으면 결과 저장은 접혀 있다
  await page.locator('.run-summary').getByRole('button', { name: '보고서·파일' }).click();
  const summary = page.locator('summary', { hasText: '보고서 · 결과 파일 저장 · 보관' });
  await expect(summary).toBeFocused();
  await expect(summary).toBeInViewport({ ratio: 1 });
  await expect(summary).toBeVisible();
  expect(
    await summary.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(r.left + 12, r.top + 2));
    }),
  ).toBe(true);
  await page.getByLabel('판정별 복사 폴더').selectOption('검사 보관');
  await page.getByRole('button', { name: '복사', exact: true }).click();
  const result = page.getByRole('status').filter({ hasText: '판정별 복사를 마쳤습니다' });
  await expect(result).toBeVisible();
  await expect(result).toContainText('폴더에 판정별 복사를 마쳤습니다.');
  const where = await result.locator('.mono').innerText();
  // 프로젝트_검사 시각_검사 이름_복사 시각
  expect(where).toMatch(
    /^만든 하위 폴더: .+_\d{4}-\d{2}-\d{2}_\d{4}_폴더 검사 .+_복사 \d{4}-\d{2}-\d{2}_\d{6}$/,
  );
  expect(where).not.toMatch(/[0-9a-f]{20,}|run\d+0{10,}/);
  await expect(result).toContainText('복사 당시');
  await expect(result).toContainText(/재검 \d+장/);
  await expect(result).toContainText('(모두 36장)');
  // 잠시 뒤 사라지는 알림이 아니라 화면에 남는다
  await page.waitForTimeout(6_000);
  await expect(result).toBeVisible();
  await page.getByRole('link', { name: '수량과 확인으로 돌아가기' }).click();
  await expect(page.locator('.run-summary')).toBeFocused();
  await expect(page.getByRole('button', { name: '확인 시작' })).toBeInViewport();
  await expect(result).toBeVisible();
});

test('판정별 복사: 복원한 서버에서 재검 폴더로 보낸 합격의 수를 한 문장으로 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=restored-passes');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page
    .locator('.run-summary')
    .getByRole('button', { name: '보고서·파일' })
    .click({ timeout: 15_000 });
  await page.getByLabel('판정별 복사 폴더').selectOption('검사 보관');
  await page.getByRole('button', { name: '복사', exact: true }).click();
  const result = page.getByRole('status').filter({ hasText: '판정별 복사를 마쳤습니다' });
  await expect(result).toContainText(
    /복원 뒤 첫 검사 때 입력 폴더에 있던 사진 \d+장은 사람이 다시 판정할 때까지 합격이나 분류 결과 대신 재검 폴더에 넣었습니다\./,
  );
  await expect(result).not.toContainText(/합격 \d+장 ·/);
});

test('검사 중에 연 ‘보고서·파일’은 검사가 끝나 확인할 사진이 생겨도 닫히지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.locator('.run-summary').getByRole('button', { name: '보고서·파일' }).click();
  // 아직 검사 중이다: 끝난 뒤에 누르면 이 시험은 아무것도 보이지 못한다
  const heading = page.getByRole('heading', { level: 1 });
  await expect(heading).not.toHaveText(/^검사를 마쳤/);
  const folder = page.getByLabel('판정별 복사 폴더');
  await expect(folder).toBeVisible();
  await expect(heading).toHaveText('검사를 마쳤지만 확인할 사진이 남아 있습니다', {
    timeout: 60_000,
  });
  await expect(folder).toBeVisible();
  // 손대지 않은 접힘은 전처럼 확인할 사진에 자리를 내준다
  const folds = page.locator('details.run-fold');
  await expect(folds.first()).toHaveJSProperty('open', false);
  await expect(folds.last()).toHaveJSProperty('open', true);
  // 사람이 접으면 접힌 채로 있다
  await folds.last().locator('summary').first().click();
  await expect(folder).toBeHidden();
});
