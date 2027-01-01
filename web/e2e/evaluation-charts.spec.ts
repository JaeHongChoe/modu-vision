import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';

// 결과 확인의 평가 그래프: 점수 분포, 판정 기준 미리 보기(놓친 불량·과검출·재검 연동), 누르는 혼동 행렬.
// 가짜 양품/불량: 검증 40장(불량 7), 저장된 판정 기준 60%에서 확신도 66%인 불량 1장을 놓친다.
// 가짜 위치 검출: 검증 30장(불량 12), 0.60에서 박스 확신도 33%인 불량 1장을 놓친다.
// MV_CAPTURE_DIR가 있으면 검토용 화면을 그 폴더에 남긴다 (저장소 밖).

const LOCKED = '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';
const card = (page: Page) => page.getByTestId('threshold-preview');
const tile = (page: Page, key: string) => card(page).locator(`[data-tile="${key}"]`);
const capture = async (page: Page, name: string) => {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  await card(page).screenshot({ path: join(dir, `${name}.png`) });
};

for (const width of [1366, 1920]) {
  for (const theme of ['light', 'dark'] as const) {
    test(`양품/불량: 판정 기준을 옮기면 세 숫자가 함께 바뀌고 엄격한 쪽만 저장한다 (${width}, ${theme})`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 1000 });
      await page.emulateMedia({ colorScheme: theme });
      await page.goto('/p/recent-screw/result?fake=fast');
      await page.locator('[data-testid="threshold-fold"] > summary').click();
      await expect(card(page)).toBeVisible();
      await expect(
        card(page).getByRole('heading', { name: '판정 기준과 점수 분포' }),
      ).toBeVisible();
      await expect(card(page)).toContainText('검증 사진 40장(양품 33장, 불량 7장)');
      await expect(card(page)).toContainText('분류 모델은 양품으로 판정한 사진의 확신도');
      // 저장된 판정 기준 60%: 놓친 불량 1장이 빨간 칸과 비용 문장, 사진 목록으로 보인다
      await expect(tile(page, 'missed')).toContainText('1장');
      await expect(tile(page, 'missed')).toHaveClass(/is-missed/);
      // 칸과 아래 문장이 같은 비율을 쓴다: 7장 중 1장은 14.2%로 내려 쓰지 않는다
      await expect(tile(page, 'missed')).toContainText('검증 불량 7장 중 14.3%');
      const cost = card(page).getByRole('alert');
      await expect(cost).toContainText('이 기준에서 불량 1장이 합격 후보가 됩니다.');
      await expect(cost).toContainText(
        '검증 불량 7장 중 1장(14.3%)입니다. 합격 후보는 사람이 확인합니다.',
      );
      await expect(
        cost.getByRole('list', { name: '합격 후보가 되는 불량 사진' }).getByRole('listitem'),
      ).toHaveCount(1);
      await expect(card(page)).toContainText(LOCKED);
      await expect(card(page)).toContainText(
        /검증 사진 40장 중 이 기준에서 사람이 확인할 사진 [0-9]+장\(재검 [0-9]+ \+ 보류한 합격 후보 [0-9]+\)입니다/,
      );
      await expect(card(page).locator('[data-cell="defect-pass"]')).toContainText('놓친 불량');
      // 그림: 놓친 불량 막대가 한 칸, 저장된 판정 기준과 고른 기준이 같으면 점선이 없다
      await expect(card(page).locator('g[data-missed="1"]')).toHaveCount(1);
      await expect(card(page).locator('.sh-frame .sh-line-saved')).toHaveCount(0);
      const save = card(page).getByRole('button', { name: '판정 기준 저장…' });
      await expect(save).toBeDisabled();
      if (width === 1366) await capture(page, `goodbad-${theme}-${width}-saved`);

      // 검증 경계로: 놓친 불량 0, 재검이 늘고, 저장할 수 있다
      await card(page)
        .getByRole('button', { name: /검증 경계/ })
        .click();
      await expect(card(page).getByTestId('tp-value')).toHaveText('67%');
      await expect(tile(page, 'missed')).toContainText('0장');
      await expect(tile(page, 'missed')).toContainText('저장된 판정 기준보다 −1장');
      await expect(card(page).getByRole('alert')).toHaveCount(0);
      await expect(card(page)).toContainText(
        '이 기준에서는 검증 불량을 모두 재검이나 불합격으로 보냅니다.',
      );
      // 합격 후보도 사람이 확인하므로 합격 후보가 재검으로 바뀌어도 확인할 장수는 같다
      await expect(tile(page, 'review')).toContainText('저장된 판정 기준과 같음');
      await expect(card(page).locator('.sh-frame .sh-line-saved')).toHaveCount(2);
      await expect(save).toBeEnabled();
      await capture(page, `goodbad-${theme}-${width}-zero`);

      // 느슨한 쪽은 저장하지 않는다
      const range = card(page).getByRole('slider', { name: '판정 기준' });
      await range.focus();
      for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowLeft');
      await expect(card(page).getByTestId('tp-value')).toHaveText('47%');
      await expect(save).toBeDisabled();
      await expect(card(page).getByTestId('tp-block')).toContainText(
        '저장된 판정 기준보다 합격이 쉬워지는 값은 이 화면에서 저장할 수 없습니다.',
      );
      // 0.47에서는 확신도 52%인 불량이 재검에서 불합격으로 바뀌어 확인할 장수가 34장에서 33장이 된다.
      // 과검출과 놓친 불량(확신도 66%로 정상 판정)은 그대로다
      await expect(tile(page, 'review')).toContainText('33장');
      await expect(tile(page, 'review')).toContainText('저장된 판정 기준보다 −1장');
      await expect(tile(page, 'rejected')).toContainText('저장된 판정 기준과 같음');
      await expect(tile(page, 'missed')).toContainText('1장');
      if (theme === 'light' && width === 1920)
        await capture(page, `goodbad-${theme}-${width}-looser`);

      // 다시 엄격하게 올려 저장한다: 확인 창이 바뀌는 숫자를 말한다
      await card(page)
        .getByRole('button', { name: /검증 경계/ })
        .click();
      await save.click();
      const dialog = page.getByRole('alertdialog');
      await expect(dialog).toContainText('판정 기준을 60%에서 67%로 바꿉니다.');
      await expect(dialog).toContainText('놓친 불량 1장 → 0장');
      await expect(dialog).toContainText('판정 중인 사진의 합격 후보는 재검으로 넘어갑니다.');
      await dialog.getByRole('button', { name: '저장', exact: true }).click();
      await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
      await expect(card(page)).toContainText('저장된 판정 기준 67%');
      await expect(tile(page, 'missed')).toContainText('저장된 판정 기준과 같음');
      await expect(save).toBeDisabled();
    });
  }
}

test('100%에 저장한 기준 표시가 그림 오른쪽 밖으로 나가지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  const range = card(page).getByRole('slider', { name: '판정 기준' });
  await range.press('End');
  await expect(card(page).getByTestId('tp-value')).toHaveText('100%');
  await card(page).getByRole('button', { name: '판정 기준 저장…' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
  // 저장 알림은 새 결과보다 먼저 온다. 새 기준을 다 읽으면 막대를 다시 움직일 수 있다.
  await expect(range).toBeEnabled();
  await range.press('ArrowLeft');
  const label = card(page).locator('.sh-saved-label');
  await expect(label).toBeVisible();
  const bounds = await label.evaluate(
    (el) =>
      [el.getBoundingClientRect().right, el.closest('svg')!.getBoundingClientRect().right] as const,
  );
  expect(bounds[0]).toBeLessThanOrEqual(bounds[1]);
  await range.press('Home');
  const handle = (await card(page).locator('.sh-handle').boundingBox())!;
  const lane = (await card(page).locator('.sh-lane-label').first().boundingBox())!;
  expect(lane.y + lane.height).toBeLessThanOrEqual(handle.y);
  const saved = (await label.boundingBox())!;
  expect(lane.y + lane.height).toBeLessThanOrEqual(saved.y);
  expect(saved.y + saved.height).toBeLessThanOrEqual(handle.y);
});

test('그림은 키보드로 칸을 옮겨 사진을 열고, 표와 혼동 행렬의 칸도 사진을 연다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  const chart = card(page).getByRole('group', { name: /점수 분포/ });
  await chart.focus();
  await expect(card(page).locator('.sh-tip')).toBeVisible();
  await page.keyboard.press('End');
  await expect(card(page).locator('.sh-tip')).toContainText('양품으로 판정한 사진');
  await page.keyboard.press('Enter');
  const box = page.getByRole('dialog');
  await expect(box).toBeVisible();
  await expect(box).toContainText('실제 양품');
  await page.keyboard.press('Escape');
  await expect(box).toBeHidden();
  await expect(chart).toBeFocused();

  // 마우스: 놓친 불량이 있는 칸에 올리면 설명에 놓친 불량이 보인다
  await card(page).locator('g[data-missed="1"] .sh-hit').hover();
  await expect(card(page).locator('.sh-tip')).toContainText('놓친 불량 1장');

  await card(page).locator('[data-cell="defect-pass"] button').click();
  await expect(box).toContainText('판정 기준 60% 미리 보기 · ');
  await expect(box).toContainText('불량 → 합격');
  await expect(box).toContainText('모델 판정 양품');
  await expect(box).toContainText('확신도 66%');
  await page.keyboard.press('Escape');
  await expect(card(page).locator('[data-cell="defect-pass"] button')).toBeFocused();

  // 결과 머리의 혼동 행렬: 칸을 누르면 그 칸의 사진이 열린다
  await page.locator('.result-figures > summary').click();
  const matrix = page.locator('table.cm');
  await expect(matrix).toContainText('칸을 누르면 그 사진이 열립니다.');
  await matrix.getByRole('button', { name: '정답 불량, 모델 판정 양품 1장 사진 보기' }).click();
  await expect(box).toContainText('정답 불량 → 모델 판정 양품');
  await page.keyboard.press('Escape');
  await expect(
    matrix.getByRole('button', { name: '정답 불량, 모델 판정 양품 1장 사진 보기' }),
  ).toBeFocused();
  const correct = matrix.getByRole('button', { name: '정답 양품, 모델 판정 양품 32장 사진 보기' });
  await correct.click();
  await expect(box).toBeVisible();
  await page.keyboard.press('End');
  await expect(box.locator('.lb-pos')).toHaveText('32 / 32');
  await page.keyboard.press('Escape');
  await expect(correct).toBeFocused();
});

test('학습 때 판정 기준을 정하지 못한 모델은 미리 보기만 하고 저장 단추가 없다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=training-cutoff');
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  await expect(card(page)).toBeVisible();
  await expect(card(page).getByTestId('tp-block')).toContainText(
    '학습할 때 판정 기준을 정하지 못해 합격 후보를 모두 재검으로 보냅니다',
  );
  await expect(card(page).getByRole('button', { name: '판정 기준 저장…' })).toHaveCount(0);
  await card(page)
    .getByRole('button', { name: /검증 경계/ })
    .click();
  await expect(tile(page, 'missed')).toContainText('0장');
});

test('위치 검출: 박스 없음 칸이 있고 판정 기준을 내리는 쪽이 엄격하다', async ({ page }) => {
  for (const theme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize({ width: 1366, height: 1000 });
    await page.goto('/p/recent-bracket/result?fake=fast');
    await page.locator('[data-testid="threshold-fold"] > summary').click();
    await expect(card(page)).toBeVisible();
    await expect(card(page)).toContainText('검출 모델은 박스의 확신도가 판정 기준 이상이면 불합격');
    await expect(card(page)).toContainText(
      '사람이 확인할 사진에는 현장에서 표본으로 확인하려고 합격·불합격 후보 중 따로 뽑는 사진이 포함되지 않습니다.',
    );
    await expect(card(page).locator('[data-lane="all"]')).toHaveCount(1);
    await expect(card(page).locator('g[data-bin="none"]')).toHaveCount(1);
    await expect(tile(page, 'missed')).toContainText('1장');
    const photoScore = card(page).locator('.tp-cost-photos button > span:last-child');
    await expect(photoScore).toHaveText('최고 박스 확신도 33%');
    await expect(photoScore).toBeVisible();
    expect(await photoScore.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
    await expect(card(page).locator('.tp-cost-photos img')).toHaveCSS('object-fit', 'contain');
    await capture(page, `detection-${theme}-1366-saved`);
    await card(page)
      .getByRole('button', { name: /검증 경계/ })
      .click();
    await expect(card(page).getByTestId('tp-value')).toHaveText('53%');
    await expect(tile(page, 'missed')).toContainText('0장');
    await expect(card(page).getByRole('button', { name: '판정 기준 저장…' })).toBeEnabled();
    await capture(page, `detection-${theme}-1366-zero`);
    const range = card(page).getByRole('slider', { name: '판정 기준' });
    await range.focus();
    await page.keyboard.press('End');
    await expect(card(page).getByTestId('tp-block')).toContainText('합격이 쉬워지는 값');
  }
});

test('종류 분류: 양품 이름표가 없으면 기준 미리 보기 대신 이유를 말하고, 혼동 행렬 칸은 열린다', async ({
  page,
}) => {
  await page.goto('/p/recent-parts/result?fake=fast');
  await expect(card(page)).toContainText('합격과 불합격은 판정하지 않습니다.');
  await expect(page.locator('.usebar')).not.toContainText('합격 후보도 사람이 확인');
  await expect(card(page)).toContainText(
    '양품에 해당하는 이름표를 지정하지 않아 합격·불합격 기준이 없습니다.',
  );
  await expect(card(page).getByRole('slider')).toHaveCount(0);
  await page.locator('.result-figures > summary').click();
  await page
    .locator('table.cm')
    .getByRole('button', { name: /정답 와셔, 모델 판정 너트 2장/ })
    .click();
  await expect(page.getByRole('dialog')).toContainText('정답 와셔 → 모델 판정 너트');
});
