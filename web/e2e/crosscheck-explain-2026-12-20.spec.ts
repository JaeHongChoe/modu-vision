import { expect, test } from '@playwright/test';

test('오판정 목록에서 지도와 사진의 잘림과 투명도가 일치합니다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await page
    .getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' })
    .check({ timeout: 20000 });
  const button = page.locator('.wrong .ph-zoom').first();
  await expect(button.locator('.explanation-thumb')).toBeVisible();
  const styles = await button.evaluate((node) => {
    const photo = getComputedStyle(node.querySelector('div img')!);
    const map = getComputedStyle(node.querySelector('.explanation-thumb')!);
    return { photo: photo.objectFit, map: map.objectFit, background: map.backgroundColor };
  });
  expect(styles).toEqual({
    photo: styles.photo,
    map: styles.photo,
    background: 'rgba(0, 0, 0, 0)',
  });
});

test('두 사람 확인에서 모델이 본 곳을 표시하지 않습니다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 15000 });
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  for (let i = 0; i < 3; i++) {
    await expect(reject).toBeEnabled();
    await page.keyboard.press('f');
    await expect(page.locator('.review-last')).toContainText('기록했습니다');
  }
  await page
    .getByRole('link', { name: /오늘로/ })
    .first()
    .click();
  await page
    .locator('.queue-row', { hasText: '두 사람 확인' })
    .first()
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await expect(page.getByLabel('두 사람 확인 위치')).toHaveText('1번째 · 남은 3장');
  const review = page.getByLabel('한 장씩 확인');
  const maps = await review.locator('.explanation-layer, .explanation-controls').count();
  expect(maps).toBe(0);
});

test('재검에서 지도 조절에 초점이 있으면 확정하지 않고 사진에 돌아오면 한 번만 기록합니다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15000 },
  );
  await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 15000 });
  const review = page.getByLabel('한 장씩 확인');
  const heading = review.getByRole('heading');
  await expect(heading).toContainText('No. 13');
  for (let i = 0; i < 4 && !(await heading.innerText()).includes('No. 10'); i++)
    await page.keyboard.press('ArrowRight');
  await expect(heading).toContainText('No. 10');
  await review.getByRole('checkbox', { name: '모델이 본 곳 표시' }).check();
  await expect(review.locator('.explanation-layer')).toBeVisible();
  await expect(review.getByRole('button', { name: '불합격으로 확정' })).toBeEnabled();
  const slider = review.getByRole('slider', { name: /표시 진하기/ });
  await slider.focus();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('f');
  await expect(heading).toContainText('No. 10');
  await review.locator('.zs-viewport').focus();
  await page.keyboard.press('f');
  await expect(review.locator('.review-last')).toContainText('기록했습니다');
  await expect(heading).not.toContainText('No. 10');
});

for (const visible of [true, false]) {
  test(`빠른 합격 재입력은 400밀리초 동안 기록되지 않습니다 (지도 ${visible ? '켬' : '끔'})`, async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '검사를 마쳤지만 확인할 사진이 남아 있습니다',
      { timeout: 15000 },
    );
    await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 15000 });
    const review = page.getByLabel('한 장씩 확인');
    const heading = review.getByRole('heading');
    await expect(heading).toContainText('No. 13');
    for (let i = 0; i < 4 && !(await heading.innerText()).includes('No. 10'); i++)
      await page.keyboard.press('ArrowRight');
    await expect(heading).toContainText('No. 10');
    await review.getByRole('checkbox', { name: '모델이 본 곳 표시' }).check();
    await expect(review.locator('.explanation-layer')).toBeVisible();
    if (!visible) await review.getByRole('checkbox', { name: '모델이 본 곳 표시' }).uncheck();
    await review.locator('.zs-viewport').focus();
    await expect(review.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
    await page.evaluate(() => {
      window.addEventListener('keydown', (event) => {
        if (event.key === 'p')
          document.body.dataset.presses =
            (document.body.dataset.presses ?? '') + ' ' + event.timeStamp;
      });
    });
    await page.keyboard.press('p');
    await expect(review.locator('.decide-armed')).toBeVisible({ timeout: 1000 });
    await page.keyboard.press('p');
    const elapsed = await page.evaluate(() => {
      const times = document.body.dataset.presses!.trim().split(' ').map(Number);
      return times[1]! - times[0]!;
    });
    expect(elapsed).toBeLessThan(400);
    await page.waitForTimeout(500);
    console.log({ visible, elapsed, sameRow: (await heading.innerText()).includes('No. 10') });
    expect(await heading.innerText()).toContain('No. 10');
  });
}
