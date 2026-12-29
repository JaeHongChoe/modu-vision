import { expect, test, type Page } from '@playwright/test';

// 결과 화면 맨 위의 판단 요약(쓸 수 있는가 · 무엇을 놓치는가 · 얼마나 확인하는가),
// 검사 금지 모델의 모델 개선 길, 검출 오판정 사진 격자(거르기·크게 보기), 그림 먼저인 지정 창.

const strip = (page: Page) => page.getByTestId('decision-strip');
const grid = (page: Page) => page.getByTestId('detection-mistakes');

for (const [scene, missed, locations] of [
  ['dense-poor', 1, 16],
  ['dense-moderate', 0, 3],
] as const) {
  test(`저장 평가에서 놓친 불량 ${missed}장과 위치를 찾지 못한 불량 ${locations}장을 구분하고 ${
    scene === 'dense-poor' ? '지정 단추를 두지 않는다' : '지정 사유를 요구한다'
  }`, async ({ page }) => {
    await page.goto(`/p/sample-detection/result?fake=fast&record=${scene},saved-evaluation`);
    const label = `위치를 찾지 못한 불량 사진 ${locations}장`;
    const figure = strip(page).locator('[data-figure="miss"]');
    await expect(figure.locator('.decision-num')).toHaveText(`${missed} / 19장`);
    await expect(figure.locator('[data-figure="locations"]')).toHaveText(label);
    const bar = page.locator('.usebar');
    await expect(bar).toContainText(`놓친 불량 ${missed}장 · ${label}`);
    const designate = bar.getByRole('button', { name: '운영 모델로 지정…', exact: true });
    if (scene === 'dense-poor') {
      await expect(strip(page).locator('[data-verdict="improve"]')).toBeVisible();
      await expect(bar.getByRole('button', { name: /검사 시작/ })).toHaveCount(0);
      // 검사할 수 없는 모델은 지정할 수도 없다: 접힌 곳에도 지정 단추가 없다
      await bar.getByText('운영 모델과 평가 기록 보기').click();
      await expect(bar.locator('details[open]').first()).toBeVisible();
      await expect(designate).toHaveCount(0);
      return;
    }
    await designate.click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog.getByRole('row', { name: /^놓친 불량/ })).toContainText(
      `검증에서 놓친 불량 ${missed}장`,
    );
    await expect(dialog.getByRole('row', { name: /^위치를 찾지 못한 불량 사진/ })).toContainText(
      `검증 ${locations}장`,
    );
    // 사유를 적기 전에는 지정 단추가 꺼져 있고 까닭이 그 옆에 있다
    await expect(dialog.getByLabel('지정 사유 (필수)')).toBeVisible();
    await expect(
      dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
    ).toBeDisabled();
    await expect(dialog).toContainText('지정 사유를 두 글자 이상 적으십시오.');
  });
}

test('검사 금지 모델: 판단 요약이 검사하지 말라고 하고, 다음 할 일은 모델 개선이다', async ({
  page,
}) => {
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-poor');
  await expect(strip(page)).toBeVisible();
  await expect(strip(page).locator('[data-verdict="improve"]')).toHaveText(
    '이 모델로 검사하지 마십시오',
  );
  await expect(strip(page).locator('[data-figure="use"]')).toContainText(
    '불량을 찾는 비율이 낮아 폴더 검사 화면에서 시험·운영 검사를 시작할 수 없습니다.',
  );
  await expect(strip(page).locator('[data-figure="miss"] .decision-num')).toHaveText('58 / 62곳');
  const improve = page.getByTestId('improve-actions');
  await expect(improve.getByRole('heading', { name: '모델 개선' })).toBeVisible();
  await expect(improve).toContainText('박스를 그린 뒤 다시 학습하십시오.');
  await expect(improve.getByRole('button', { name: '고급 학습으로 다시 학습' })).toBeVisible();
  await expect(improve.getByRole('button', { name: '학습 기록과 비교' })).toBeVisible();
  // 맨 아래 사용 막대도 검사가 아니라 개선으로 이끈다
  await expect(page.getByRole('button', { name: /검사 시작/ })).toHaveCount(0);
  await improve.getByRole('button', { name: '놓친 불량과 비슷한 사진 더하기' }).click();
  await expect(page).toHaveURL(/\/p\/sample-detection\/data/);
});

test('보통 모델: 판단 요약에 개선 묶음이 없다', async ({ page }) => {
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-moderate');
  await expect(strip(page)).toBeVisible();
  await expect(strip(page).locator('[data-verdict="improve"]')).toHaveCount(0);
  await expect(page.getByTestId('improve-actions')).toHaveCount(0);
});

test('평가 사진에 불량이 없으면 놓친 수 대신 잴 수 없다고 하고, 이유도 그렇게 말한다', async ({
  page,
}) => {
  await page.goto('/p/sample-anomaly/result?fake=fast&record=anomaly-good-only');
  await expect(strip(page).locator('[data-verdict="caution"]')).toBeVisible();
  await expect(strip(page).locator('[data-figure="use"]')).toContainText(
    '평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다',
  );
  await expect(strip(page).locator('[data-figure="miss"]')).toContainText(
    '평가 사진에 불량이 없어 잴 수 없습니다',
  );
});

test('검출 오판정 사진은 격자로 보이고, 오류 종류·불량 종류로 거르고, 크게 보며 넘긴다', async ({
  page,
}) => {
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-scratch');
  await expect(grid(page)).toBeVisible();
  const tiles = grid(page).locator('.dm-tile');
  await expect(tiles).toHaveCount(3);
  const kinds = grid(page).getByRole('radiogroup', { name: '오류 종류' });
  await expect(kinds).toContainText('전체 3');
  await expect(kinds).toContainText('위치를 찾지 못한 불량이 있는 사진 3');
  await expect(kinds).toContainText('놓친 박스 없이 잘못 검출한 사진 0');

  await kinds.getByText('놓친 박스 없이 잘못 검출한 사진 0').click();
  await expect(grid(page).getByRole('status')).toHaveText(
    '조건에 맞는 사진이 없습니다. 거르기 조건을 바꾸십시오.',
  );
  await expect(grid(page)).not.toContainText('사진을 누르면');
  await kinds.getByText('전체 3').click();
  await expect(tiles).toHaveCount(3);

  await expect(grid(page)).toContainText('과검출은 양품을 불합격으로 판정한 사진 수입니다.');
  await expect(tiles.first()).toContainText('놓친 박스 1개 · 잘못 검출 2개');
  // 첫 사진에만 잘못 검출한 박스(찍힘)가 있다
  await grid(page).getByLabel('불량 종류').selectOption('찍힘');
  await expect(tiles).toHaveCount(1);
  await expect(grid(page)).toContainText('사진을 누르면 크게 볼 수 있습니다.');
  await expect(grid(page)).not.toContainText('좌우 화살표 키');
  await tiles.first().click();
  await expect(page.locator('.lightbox .lb-help')).toHaveText('Esc 닫기 · ? 모든 단축키');
  await page.keyboard.press('Escape');
  await expect(tiles.first()).toBeFocused();
  await grid(page).getByLabel('불량 종류').selectOption('');
  await expect(tiles).toHaveCount(3);

  await expect(grid(page)).toContainText('좌우 화살표 키');
  await tiles.first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.locator('.lb-nav')).toHaveCount(2);
  await expect(dialog.locator('.lb-help')).toContainText('이전·다음 사진');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('.lb-caption')).toContainText('놓친 박스 1개');
  await expect(dialog.locator('.lb-caption')).toContainText('잘못 검출한 박스 2개');
  await expect(dialog.locator('.lb-caption')).toContainText(
    '정답과 겹쳐도 중복이거나 위치가 맞지 않을 수 있습니다.',
  );
  await expect(dialog.locator('.lb-caption')).not.toContainText('불량이 아닌 곳');
  const extraBoxes = dialog.locator('rect[stroke-dasharray="1 4"]');
  const extraToggle = dialog.getByRole('checkbox', { name: '잘못 검출 (점선)' });
  await expect(extraBoxes).toHaveCount(2);
  await extraToggle.uncheck();
  await expect(extraBoxes).toHaveCount(0);
  await expect(dialog.getByRole('checkbox', { name: '놓친 정답 (파선)' })).toBeChecked();
  await extraToggle.check();
  await expect(extraBoxes).toHaveCount(2);
  await dialog.locator('.lb-caption').click();
  await page.keyboard.press('ArrowRight');
  await expect(dialog.locator('.lb-caption')).not.toContainText('잘못 검출한 박스');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(tiles.nth(1)).toBeFocused();
});

test('운영 모델 지정 창: 숫자와 한 줄 판정이 먼저, 자세한 설명은 접혀 있다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  await page
    .getByRole('table', { name: '완료한 모델' })
    .getByRole('button', { name: '운영 모델로 지정…' })
    .first()
    .click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByRole('rowheader', { name: '놓친 불량' })).toBeVisible();
  await expect(dialog.locator('.dd-verdict')).toBeInViewport({ ratio: 1 });
  await expect(dialog.locator('.dd-evidence > .dd-verdict ~ .dd-figures')).toBeAttached();
  await expect(dialog.locator('.dd-verdict')).toContainText(
    /불량 [\d,]+장이 합격 후보입니다\.|합격 후보로 본 불량 · 시험 [\d,]+장 · 검증 [\d,]+장/,
  );
  expect(
    (await dialog.locator('.dd-verdict').innerText()).match(/지정하려면 사유를 적으십시오/g),
  ).toHaveLength(1);
  await expect(dialog.getByTestId('designation-daily')).toBeVisible();
  await expect(dialog.getByRole('heading', { name: '바뀌는 것' })).toBeHidden();
  await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
  await expect(dialog.getByRole('heading', { name: '바뀌는 것' })).toBeVisible();
  // 사유 칸은 그대로: 놓친 불량이 있으면 사유 없이 지정되지 않는다
  await expect(dialog.getByLabel('지정 사유 (필수)')).toBeVisible();
  const confirm = dialog.getByRole('button', { name: '운영 모델로 지정' });
  const needed = dialog.getByText('지정 사유를 두 글자 이상 적으십시오.');
  await expect(confirm).toBeDisabled();
  await expect(needed).toBeInViewport({ ratio: 1 });
  // 한 글자와 빈칸은 사유가 아니다
  await dialog.getByLabel('지정 사유 (필수)').fill(' 가 ');
  await expect(confirm).toBeDisabled();
  await expect(needed).toBeVisible();
  await dialog.getByLabel('지정 사유 (필수)').fill('확인');
  await expect(confirm).toBeEnabled();
  await expect(needed).toHaveCount(0);
  await expect(dialog).toBeVisible();
});

test('운영 모델 유무와 관계없이 지정 사유와 단추가 긴 표와 따로 보인다', async ({ page }) => {
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const operating of [true, false]) {
      await page.goto(
        operating
          ? '/p/recent-screw/operate/model?fake=fast&record=turned-checking'
          : '/p/sample-detection/result?fake=fast&record=dense-moderate,saved-evaluation',
      );
      await page.getByRole('button', { name: '운영 모델로 지정…', exact: true }).first().click();
      const dialog = page.getByRole('alertdialog');
      const field = dialog.getByLabel('지정 사유 (필수)');
      const label = dialog.locator('label', { hasText: '지정 사유 (필수)' });
      const confirm = dialog.getByRole('button', { name: '운영 모델로 지정', exact: true });
      await expect(dialog.getByRole('columnheader', { name: /지금 운영 모델/ })).toHaveCount(
        operating ? 1 : 0,
      );
      const visible = async () => {
        for (const part of [label, field, confirm]) await expect(part).toBeInViewport({ ratio: 1 });
        const box = (await field.boundingBox())!;
        expect(box.y + box.height).toBeLessThanOrEqual(
          (await dialog.locator('.modal-acts').boundingBox())!.y,
        );
      };
      await visible();
      await expect(confirm).toBeDisabled();
      await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
      await dialog.getByTestId('routing-forecast').scrollIntoViewIfNeeded();
      await visible();
      await dialog.getByText('지정 사유를 두 글자 이상 적으십시오.').click();
      await expect(field).toBeFocused();
      await field.fill('확인');
      await expect(confirm).toBeEnabled();
      await visible();
    }
  }
});

test('사용 판단에서 운영 준비로 초점을 옮긴다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  const jump = strip(page).getByRole('link', { name: '운영 준비로 이동' });
  await jump.press('Enter');
  const target = page.getByRole('heading', { name: '운영 준비' });
  await expect(target).toBeFocused();
  await expect(target).toBeInViewport({ ratio: 1 });
});
