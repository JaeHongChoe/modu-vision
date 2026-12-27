import { expect, test, type Page } from '@playwright/test';

// 모델이 본 곳 (분류): 결과 화면의 오판정 목록과 크게 보기, 재검 화면. 가짜 어댑터 위에서 돈다.
// 표시는 판정을 돕는 그림일 뿐이므로 켜고 꺼도 판정·사진 순서·확정 단추가 그대로여야 한다.

const NOTE = '이 표시는 모델이 본 곳이며, 불량의 위치가 아닙니다.';

/** 샘플로 시작해 학습을 마친 결과 화면까지 (시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출) */
async function sampleResult(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
  );
}

test.describe('모델이 본 곳', () => {
  test('결과 화면: 목록에서는 꺼져 있고 크게 보기에서는 켜져 있으며, 지도가 없는 사진은 이유만 보인다', async ({
    page,
  }) => {
    await sampleResult(page);
    const listToggle = page.getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' });
    await expect(listToggle).not.toBeChecked();
    await expect(page.getByText(NOTE)).toBeVisible();
    await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(0);
    await listToggle.check();
    // 둘째 사진은 지도가 없으므로 목록에는 첫째 사진에만 겹친다.
    await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(1);
    const thumb = page.locator('.wrong .explanation-thumb');
    const photo = page.locator('.wrong .ph-zoom').first().locator('div img').first();
    await expect(thumb).toHaveCSS('object-fit', 'cover');
    await expect(photo).toHaveCSS('object-fit', 'cover');
    await expect(thumb).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    expect(await thumb.boundingBox()).toEqual(await photo.boundingBox());
    await listToggle.uncheck();
    await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(0);

    await page.locator('.wrong .ph-zoom').first().click();
    const dialog = page.getByRole('dialog');
    const toggle = dialog.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    await expect(toggle).toBeChecked();
    await expect(dialog.getByText(NOTE)).toBeVisible();
    const layer = dialog.getByRole('img', { name: '모델이 본 곳' });
    await expect(layer).toBeVisible();
    // 진하기는 이상 영역 표시와 같은 조절이다.
    await expect(dialog.getByRole('slider', { name: /표시 진하기/ })).toBeEnabled();
    await toggle.uncheck();
    await expect(layer).toHaveCount(0);
    await expect(dialog.getByRole('slider', { name: /표시 진하기/ })).toBeDisabled();
    await toggle.check();
    await expect(layer).toBeVisible();

    // 단추에 초점이 있으면 화살표 키는 단추의 것이므로 다음 사진 단추로 넘긴다.
    await dialog.getByRole('button', { name: '다음 사진' }).click();
    await expect(
      dialog.getByText('이 사진에는 판정 쪽으로 뚜렷하게 기여한 곳이 없습니다.'),
    ).toBeVisible();
    await expect(dialog.getByRole('img', { name: '모델이 본 곳' })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('heading', { level: 1 })).toContainText(
      '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
    );
  });

  test('재검 화면: 사진마다 처음에는 꺼져 있고, 끄고 켜도 사진 번호와 확정 단추가 그대로다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '검사를 마쳤지만 확인할 사진이 남아 있습니다',
      { timeout: 15_000 },
    );
    await page.getByRole('button', { name: '확인 시작' }).click();
    const review = page.getByLabel('한 장씩 확인');
    const heading = review.getByRole('heading');
    // 처리하지 못한 사진에는 지도가 없으므로 조절도 없다.
    await expect(heading).toContainText('No. 13');
    await expect(review.getByRole('checkbox', { name: '모델이 본 곳 표시' })).toHaveCount(0);
    for (let i = 0; i < 4 && !(await heading.innerText()).includes('No. 10'); i++)
      await page.keyboard.press('ArrowRight');
    await expect(heading).toContainText('No. 10');

    const toggle = review.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    await expect(toggle).not.toBeChecked();
    await expect(review.locator('.explanation-layer')).toHaveCount(0);
    await toggle.check();
    await expect(review.getByText(NOTE)).toBeInViewport({ ratio: 1 });
    const layer = review.locator('.review-image img.explanation-layer');
    await expect(layer).toBeVisible();
    const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
    await expect(pass).toBeEnabled();
    if (process.env.SB_SHOTS)
      await page.screenshot({ path: process.env.SB_SHOTS + '/map-1366.png' });
    const verdict = await review.locator('.review-verdict').innerText();

    await toggle.uncheck();
    await expect(layer).toHaveCount(0);
    await expect(heading).toContainText('No. 10');
    await expect(pass).toBeEnabled();
    expect(await review.locator('.review-verdict').innerText()).toBe(verdict);
    await toggle.check();
    await expect(layer).toBeVisible();
    await expect(heading).toContainText('No. 10');
  });
});
