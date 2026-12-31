import { expect, test } from '@playwright/test';

test.use({ viewport: { width: 1366, height: 768 } });

test('A2 현장 후보에서 고른 이름표의 안쪽 공백을 그대로 둔다', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast&role=manager');
  const name = '표면  흠';
  await page.getByText('+ 이름표 추가', { exact: true }).click();
  await page.locator('#newlabel').fill(name);
  await page.locator('#newlabel').press('Enter');
  await expect(page.locator('#newlabel')).toHaveCount(0);
  // 가짜 서버에 추가한 이름표를 유지하고 다른 화면을 연다.
  await page.evaluate(() => {
    history.pushState({}, '', '/p/recent-screw/operate/model/field');
    window.dispatchEvent(new PopStateEvent('popstate'));
  });
  await page.locator('summary', { hasText: '제안된 이름표 검토' }).click();
  const picker = page.getByLabel('확정할 이름표');
  await expect(picker).toBeEnabled();
  const index = (await picker.locator('option').allTextContents()).indexOf(name);
  expect(index).toBeGreaterThan(0);
  await picker.selectOption({ index });
  await expect(page.getByRole('button', { name: '제안 채택' })).toBeEnabled();
  const chosen = await picker.inputValue();
  expect(chosen).toBe(name);
});

test('A3 불량 정의서에서 다른 탭을 보고 돌아와도 작성하던 기준이 남는다', async ({ page }) => {
  await page.goto('/p/recent-bracket/label-quality?fake=fast&role=manager');
  const card = page.locator('.db-class', { hasText: '긁힘' });
  await card.getByRole('button', { name: '정의 고치기' }).click();
  const text = '모서리에 닿으면 길이에 관계없이 불량';
  await card.getByLabel('판정 기준').fill(text);
  const other = page.getByRole('radio', { name: '일치 점수' });
  await other.click({ force: true });
  await expect
    .poll(
      async () => (await other.isChecked()) || (await page.getByRole('alertdialog').isVisible()),
    )
    .toBe(true);
  if (await other.isChecked()) {
    await page.getByRole('radio', { name: '불량 정의서' }).click({ force: true });
    await expect(card).toBeVisible();
  }
  const edit = card.getByRole('button', { name: '정의 고치기' });
  if (await edit.isVisible()) await edit.click();
  const actual = await card.getByLabel('판정 기준').inputValue();
  expect(actual).toBe(text);
  await page.evaluate(() => {
    history.pushState({}, '', '/p/recent-bracket/data');
    window.dispatchEvent(new PopStateEvent('popstate'));
  });
  await expect(card).toHaveCount(0);
  await page.goBack();
  await expect(card.getByLabel('판정 기준')).toHaveValue(text);
  await card.getByRole('button', { name: '취소', exact: true }).click();
  await card.getByRole('button', { name: '정의 고치기' }).click();
  await expect(card.getByLabel('판정 기준')).not.toHaveValue(text);
});

test('A4 관리에서 결정 기록을 조회한 주소가 프로젝트도 보존한다', async ({ page }) => {
  await page.goto('/admin/decisions?fake=fast');
  const project = page.getByRole('combobox', { name: '프로젝트', exact: true });
  await expect(project.locator('option').nth(1)).toBeAttached();
  const [picked] = await project.selectOption({ index: 1 });
  await page.locator('#records-q').fill('002');
  await page.locator('#records-go').click();
  await expect(page).toHaveURL(/q=002/);
  await page.reload();
  await expect(page.locator('#records-q')).toHaveValue('002');
  const actual = await project.inputValue();
  expect(actual).toBe(picked);
});

test('D1 오늘에서 이름을 저장하면 키보드 초점이 같은 줄에 남는다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page
    .locator('.recent-row')
    .getByRole('button', { name: /더보기$/ })
    .first()
    .click();
  await page.getByRole('menuitem', { name: '이름 변경' }).click();
  const name = '새 검사 7';
  await page.locator('.recent-rename input').fill(name);
  await page.locator('.recent-rename input').press('Enter');
  const row = page.locator('.recent-row', { hasText: name });
  await expect(row).toBeVisible();
  const menu = row.getByRole('button', { name: /더보기$/ });
  await expect(menu).toBeFocused();
  await menu.click();
  await page.getByRole('menuitem', { name: '이름 변경' }).click();
  await page.locator('.recent-rename').getByRole('button', { name: '취소' }).click();
  await expect(menu).toBeFocused();
  await menu.click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
  await expect(row).toHaveCount(0);
  await expect(page.locator('.recent-row [aria-haspopup="menu"]:focus')).toHaveCount(1);
});

test('A4 없는 프로젝트의 주소를 열어도 다른 프로젝트의 기록을 보이지 않는다', async ({ page }) => {
  await page.goto('/admin/decisions?fake=fast&project=missing&q=002');
  await expect(
    page.getByText('프로젝트를 찾을 수 없습니다. 목록에서 다시 선택하십시오.'),
  ).toBeVisible();
  const picker = page.getByRole('combobox', { name: '프로젝트', exact: true });
  await expect(picker).toHaveValue('');
  await expect(page.locator('#records-q')).toHaveCount(0);
  await picker.selectOption({ index: 1 });
  await expect(page.locator('#records-q')).toHaveValue('002');
});
