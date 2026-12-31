import { expect, test } from '@playwright/test';
import { expectNoRawIds } from './rawIds';

/**
 * 모델은 어디서나 하나의 표시 이름(과 구별이 필요한 곳의 짧은 번호)으로 불린다. 내부 작업 번호, 레시피 식별자,
 * 학습 엔진 이름은 화면 글자에 나오지 않고 관리자의 지원 문의용 접힘에만 있다. 가짜 어댑터 위에서 돈다.
 */
const SCREENS: [string, string][] = [
  ['결과', '/p/recent-screw/result?fake=fast'],
  ['운영 현황', '/p/recent-screw/operate?fake=fast'],
  ['모델 목록', '/p/recent-screw/operate/model?fake=fast'],
  ['검사', '/p/recent-screw/operate/inspect?fake=fast'],
  ['고급 학습 설정', '/p/recent-screw/train/advanced/settings?fake=fast'],
  ['후보 시험', '/p/recent-screw/train/advanced/search?fake=fast'],
  ['모델 묶음', '/p/recent-screw/operate/model/package?fake=fast'],
];

for (const [name, path] of SCREENS) {
  test(`내부 식별자가 화면에 없다: ${name}`, async ({ page }) => {
    await page.goto(path);
    await page.getByRole('heading', { level: 1 }).first().waitFor();
    await page.waitForTimeout(600);
    await expectNoRawIds(page, name);
  });
}

test('모델 목록·지정 확인 창·지정 이력이 같은 이름과 번호를 쓰고, 식별자는 관리자 접힘에만 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const table = page.locator('table.model-table');
  await expect(table.locator('tbody tr').first()).toBeVisible();
  const name = (await table.locator('tr.in-use th .model-title').innerText()).trim();
  expect(name.length).toBeGreaterThan(0);
  await expect(table.locator('tbody tr').first()).toContainText(/번호 [0-9a-f]{6}/);

  // 운영 중이 아닌 모델의 지정 확인 창: 같은 이름과 번호
  const row = table
    .locator('tbody tr')
    .filter({ has: page.getByRole('button', { name: '운영 모델로 지정…' }) })
    .first();
  const other = (await row.locator('th .model-title').innerText()).trim();
  await row.getByRole('button', { name: '운영 모델로 지정…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.locator('strong').first()).toHaveText(other);
  await expect(dialog).toContainText(/번호 [0-9a-f]{6}/);
  await expectNoRawIds(page, '지정 확인 창');
  await dialog.getByRole('button', { name: '취소' }).click();

  // 지정 이력의 이름도 목록과 같다 (최근 지정 = 운영 중인 모델)
  const history = page.getByRole('table', { name: '운영 모델 지정 이력, 최근 것부터' });
  await expect(history.getByRole('rowheader').first()).toContainText(name);

  // 관리자는 기록된 설정 안의 접힘에서 지원 문의용 식별자를 본다 (닫혀 있으면 화면 글자가 아니다)
  await table.locator('tbody tr').first().getByRole('button', { name: '평가·설정 보기' }).click();
  const fold = page.locator('details.support-ids').first();
  await expect(fold).toBeVisible();
  await expectNoRawIds(page, '설정 펼침');
  await fold.locator('summary').click();
  await expect(fold).toContainText(/job_[0-9a-f]/);
});

test('관리자가 아니면 지원 문의용 식별자 접힘이 없다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&role=team');
  const table = page.locator('table.model-table');
  await table.locator('tbody tr').first().getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(page.getByText('이름과 메모').first()).toBeVisible();
  await expect(page.locator('details.support-ids')).toHaveCount(0);
});

test('태블릿의 모델 카드는 비교 체크와 이름 입력을 숨기지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 900 });
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const models = page.getByRole('list', { name: '완료한 모델' });
  const card = models.getByRole('listitem').first();
  await expect(card).toBeVisible();
  const check = card.getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(check).toHaveCSS('opacity', '1');
  await check.check();
  await expect(check).toBeChecked();
  await card.getByRole('button', { name: '평가·설정 보기' }).click();
  const name = card.getByRole('textbox', { name: '이름', exact: true });
  for (const width of [820, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(name).toHaveCSS('opacity', '1');
    await expect(name).toHaveCSS('pointer-events', 'auto');
    await name.click();
    await name.fill('표면 확인');
    await expect(name).toHaveValue('표면 확인');
    await expect(check).toBeChecked();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    );
  }
});

test('쓰던 이름과 메모는 폭을 바꾸고 다른 모델을 펼친 뒤에도 모델별로 남는다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const opens = page.getByRole('button', { name: '평가·설정 보기' });
  await opens.first().click();
  const form = page.locator('.recorded form');
  const memo = form.getByLabel('메모', { exact: true });
  const name = form.getByLabel('이름', { exact: true });
  await memo.fill('첫 확인');
  await name.fill('표면 확인');
  await page.setViewportSize({ width: 710, height: 900 });
  await expect(memo).toHaveValue('첫 확인');
  await expect(name).toHaveValue('표면 확인');
  await page.getByRole('button', { name: '평가·설정 접기' }).click();
  await expect(page.locator('li.model-card').first()).toContainText('이름·메모 저장 전');
  await opens.nth(1).click();
  await expect(memo).not.toHaveValue('첫 확인');
  await memo.fill('다른 모델의 메모');
  await page.setViewportSize({ width: 1366, height: 768 });
  await expect(memo).toHaveValue('다른 모델의 메모');
  await opens.first().click();
  await expect(memo).toHaveValue('첫 확인');
  await expect(name).toHaveValue('표면 확인');
  await form.getByRole('button', { name: '저장', exact: true }).click();
  await expect(form.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await expect(page.locator('.model-table .model-title').first()).toHaveText('표면 확인');
  await opens.first().click();
  await expect(memo).toHaveValue('다른 모델의 메모');
});
test.describe('390px 모델 목록', () => {
  test.use({ viewport: { width: 390, height: 900 } });

  test('표 대신 카드로 보이고 운영 표시·평가·지정(권한 사유)·비교 선택을 모두 담는다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/operate/model?fake=fast');
    const cards = page.getByRole('list', { name: '완료한 모델' }).getByRole('listitem');
    await expect(cards.first()).toBeVisible();
    await expect(page.locator('table.model-table')).toHaveCount(0);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);

    const inUse = page.locator('.model-card.in-use');
    await expect(inUse).toHaveCount(1);
    await expect(inUse).toContainText('운영 중');
    await expect(cards.first()).toContainText(/사진 \d+장으로 평가/);
    await expect(cards.first()).toContainText(/번호 [0-9a-f]{6}/);
    await expect(
      page.locator('.model-card').getByRole('button', { name: '운영 모델로 지정…' }).first(),
    ).toBeVisible();
    await expectNoRawIds(page, '390px 모델 목록');

    // 비교 선택: 두 개를 고르면 비교 단추가 열린다
    const picks = page.locator('.model-card label.check');
    await expect(picks.nth(0).getByRole('checkbox')).toHaveCSS('opacity', '1');
    await expect(picks.nth(0).getByRole('checkbox')).toHaveCSS('pointer-events', 'auto');
    await picks.nth(0).click();
    await picks.nth(1).click();
    await expect(page.locator('.model-card').getByRole('checkbox', { checked: true })).toHaveCount(
      2,
    );
    const compare = page.getByRole('button', { name: '선택한 모델 비교' });
    await expect(compare).toBeEnabled();
    await expect(compare).toBeInViewport({ ratio: 1 });
    const bar = page.locator('.model-pickbar');
    await expect(bar).toContainText('모델 2개 선택');
    await bar.getByRole('button', { name: '선택 해제' }).click();
    await expect(picks.first().getByRole('checkbox')).toBeFocused();
    await expect(page.locator('.model-card').getByRole('checkbox', { checked: true })).toHaveCount(
      0,
    );
    await expect(bar).toHaveCount(0);
    await expect(compare).toBeDisabled();
  });

  test('지정 권한이 없으면 카드마다 그 까닭을 말한다', async ({ page }) => {
    await page.goto('/p/recent-screw/operate/model?fake=fast&role=team');
    const card = page.locator('.model-card:not(.in-use)').first();
    await expect(card).toContainText(
      '운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다.',
    );
    await expect(card.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
  });
});

test('자동 확인을 마치지 못한 모델에만 검증 사진 확인 안내가 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=unchecked');
  const table = page.getByRole('table', { name: '완료한 모델' });
  const warning = table.getByText(
    '학습 성과를 자동으로 확인하지 못했습니다. 검증 사진의 결과를 직접 확인한 뒤 사용하십시오.',
    { exact: true },
  );
  // 표에는 짧은 표시가 있고, 문장은 펼친 칸에 있다
  await expect(table.getByText('학습 확인 필요', { exact: true })).toHaveCount(1);
  await table
    .getByRole('row')
    .filter({ hasText: '학습 확인 필요' })
    .getByRole('button', { name: '평가·설정 보기' })
    .click();
  await expect(warning).toBeVisible();
  await expect(table.getByRole('row').filter({ hasText: '학습 성과를 자동으로' })).toHaveCount(1);
});

test('결과 확인에서 보고 있는 모델의 자동 확인 실패를 알린다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=unchecked');
  await expect(
    page.getByText(
      '학습 성과를 자동으로 확인하지 못했습니다. 검증 사진의 결과를 직접 확인한 뒤 사용하십시오.',
      { exact: true },
    ),
  ).toBeVisible();
});
