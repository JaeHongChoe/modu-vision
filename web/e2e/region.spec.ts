import { expect, test, type Page } from '@playwright/test';

// 검사 영역 (2-A): 프로젝트 설정 → 검사 영역. 공통 사진 뷰어 위에 검사 영역과 제외 영역을 그리고,
// 저장하면 운영 모델은 다시 평가할 때까지 자동 합격을 보류한다. 가짜 어댑터 위에서 돈다.

const stage = (page: Page) => page.getByTestId('region-stage');

/** 사진 위에서 비율 좌표 (0~1) 두 점을 끈다 */
async function drag(page: Page, from: [number, number], to: [number, number]) {
  await stage(page).scrollIntoViewIfNeeded();
  const box = await stage(page).boundingBox();
  if (!box) throw new Error('no stage');
  const at = ([x, y]: [number, number]) => [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(from));
  await page.mouse.down();
  await page.mouse.move(...at([(from[0] + to[0]) / 2, (from[1] + to[1]) / 2]), { steps: 4 });
  await page.mouse.move(...at(to), { steps: 4 });
  await page.mouse.up();
}

async function click(page: Page, p: [number, number]) {
  await stage(page).scrollIntoViewIfNeeded();
  const box = await stage(page).boundingBox();
  if (!box) throw new Error('no stage');
  await page.mouse.click(box.x + p[0] * box.width, box.y + p[1] * box.height);
}

/** 가린 곳이 있을 때의 상태 (나가는 값: 자동 합격을 열지 않는다) */
const maskedNow =
  '가린 곳의 불량은 모델이 볼 수 없습니다. 이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';

/** recent-screw: 운영 모델이 있는 분류 예제, recent-bracket: 운영 모델이 없는 검출 예제 */
async function open(page: Page, project = 'recent-screw', query = '') {
  await page.goto(`/p/${project}/settings?fake=fast${query}`);
  const card = page.locator('[aria-labelledby="region-card-title"]');
  await expect(card).toContainText('사진 전체를 검사합니다.');
  await card.getByRole('link', { name: '검사 영역 설정' }).click();
  await expect(page).toHaveURL(new RegExp(`/p/${project}/settings/region`));
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 영역');
  await expect(stage(page)).toBeVisible();
}

test('검사 영역을 그려 저장하면 운영 모델의 자동 합격을 보류하고, 다시 평가하면 풀린다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page);
  await expect(page.getByText('운영 모델이 지금 검사 영역으로 평가되었습니다')).toBeVisible();
  await expect(page.getByText('그린 검사 영역이 없어 사진 전체를 검사합니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '검사 영역 저장' })).toBeDisabled();
  // 분류 모델은 위치를 내지 않는다는 안내
  await expect(
    page.getByText('양품/불량 분류 모델은 불량 위치를 알려 주지 않습니다.', { exact: false }),
  ).toBeVisible();

  // 도구마다 설명 길이가 달라도 사진의 위쪽 위치는 고정한다.
  await expect(page.getByText(/모델 패키지에 같은 영역/)).toBeVisible();
  const y = (await stage(page).boundingBox())!.y;
  await page.getByRole('button', { name: '검사 영역 □' }).click();
  expect((await stage(page).boundingBox())!.y).toEqual(y);
  await drag(page, [0.15, 0.2], [0.85, 0.8]);
  await expect(page.getByRole('button', { name: '검사 영역 1 · 사각형 고르기' })).toBeVisible();
  await expect(page.getByText('저장하지 않은 변경이 있습니다.')).toBeVisible();
  await expect(page.getByText(/불량을 놓칠 위험을 줄이기 위한 기본 설정/)).toBeVisible();
  // 너무 작게 누른 것은 도형이 되지 않는다
  await click(page, [0.5, 0.5]);
  await expect(page.getByText('너무 작은 도형은 그리지 않았습니다.')).toBeVisible();

  // 다각형 제외 영역: 세 점을 누르고 Enter로 닫는다
  await page.getByRole('button', { name: '제외 영역 ⬠' }).click();
  await click(page, [0.3, 0.3]);
  await click(page, [0.45, 0.3]);
  await click(page, [0.4, 0.45]);
  await page.keyboard.press('Enter');
  const ex = page.locator('.rg-ex');
  await expect(ex).toHaveCount(1);
  await ex.getByLabel('이름').fill('날짜 인쇄');
  await expect(ex.getByRole('radio', { name: '가리지 않고 함께 판정', exact: true })).toBeChecked();
  await expect(ex).toContainText('이곳만 재검으로 보낼 수 없습니다.');
  await expect(page.getByText(/이곳에서만 불량 후보를 찾으면/)).toHaveCount(0);
  await expect(page.getByText('운영 모델이 지금 검사 영역으로 평가되었습니다')).toHaveCount(0);

  // 분류는 영역 밖도 함께 판정한다. 가리면 사유를 적어야 한다.
  await page
    .getByRole('radio', { name: /가리고 검사하지 않음/ })
    .first()
    .check();
  await expect(
    page.getByText('이곳의 불량은 검사하지 않으므로 사유를 남겨야 합니다.'),
  ).toBeVisible();
  // 이번 버전은 자동 합격을 열지 않으므로, 가림 때문에 없는 것처럼 말하지 않는다
  await expect(page.locator('main')).not.toContainText('자동 합격이 없습니다');
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await expect(page.getByText('가리는 곳마다 사유를 적으십시오.')).toBeVisible();
  await page.getByLabel('가리는 사유').first().fill('고정 지그. 제품이 놓이지 않는 자리입니다.');

  // 모델이 보는 사진: 가린 곳을 회색으로 칠한다 (저장 전이면 화면이 직접 칠한다)
  await page.getByLabel('모델이 보는 사진').check();
  await expect(page.locator('.rg-fill')).toBeVisible();
  await expect(
    page.getByText('가린 곳을 회색으로 칠한 모습입니다.', { exact: false }),
  ).toBeVisible();
  await page.getByLabel('모델이 보는 사진').uncheck();

  await page.getByLabel('변경 메모 (선택)').fill('지그 교체');
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  // 가리는 곳이 새로 생기면 한 번 더 확인한다
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('가린 곳의 불량은 검사하지 않습니다');
  await expect(dialog).toContainText('합격 후보는 사람이 확인합니다.');
  await dialog.getByRole('button', { name: '가린 채로 저장' }).click();
  await expect(page.getByText('검사 영역 판 1을 저장했습니다.')).toBeVisible();

  // 가린 곳의 뜻을 먼저, 이번 버전의 문장을 다음에 말한다. 다시 평가해도 같다
  await expect(page.locator('.rg-side')).toContainText(maskedNow);
  const history = page.getByRole('table');
  await expect(history.getByRole('row').nth(1)).toContainText('검사 영역 1곳 · 제외 1곳 · 가림');
  await expect(history.getByRole('row').nth(1)).toContainText('지그 교체');
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(1366);

  const recheck = page.getByRole('button', { name: '운영 모델 다시 평가' });
  await expect(recheck).toBeEnabled();
  await page.getByRole('radio', { name: '가리지 않고 함께 판정' }).first().check();
  await expect(page.getByText('편집 중인 영역은 아직 평가되지 않았습니다')).toBeVisible();
  await expect(recheck).toHaveCount(0);
  await page.getByRole('button', { name: '변경 취소' }).click();
  await recheck.click();
  await expect(page.getByText('검사 영역 판 1의 평가 결과를 저장했습니다.')).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.locator('.rg-side')).toContainText(maskedNow);
  // 가림을 해제한 판은 다시 평가하면 된다
  await page.getByRole('radio', { name: '가리지 않고 함께 판정' }).first().check();
  await expect(page.getByText('이곳의 불량은 검사하지 않으므로 사유를 남겨야 합니다.')).toHaveCount(
    0,
  );
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await expect(page.getByText('검사 영역 판 2를 저장했습니다.')).toBeVisible();
  await expect(page.getByText('자동 합격 보류 중 · 운영 모델을 다시 평가하십시오')).toBeVisible();
  await recheck.click();
  await expect(page.getByText('운영 모델이 지금 검사 영역으로 평가되었습니다')).toBeVisible({
    timeout: 20_000,
  });

  // 설정 카드에도 판과 요약이 보인다
  await page.locator('#main').getByRole('link', { name: '프로젝트 설정' }).click();
  await expect(page.locator('[aria-labelledby="region-card-title"]')).toContainText(
    '판 2 · 검사 영역 1곳 · 제외 영역 1곳',
  );
});

test('가리는 곳이 불량 표시와 겹치면 저장하지 않고 겹치는 사진을 알린다', async ({ page }) => {
  await open(page, 'recent-bracket', '&record=region-conflict');
  await expect(page.getByText('운영 모델이 없습니다.', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '제외 영역 □' }).click();
  await drag(page, [0.1, 0.1], [0.4, 0.4]);
  await expect(page.getByText('사진 전체에 아래의 제외 영역 규칙을 적용합니다.')).toBeVisible();
  await page.getByRole('radio', { name: /가리고 검사하지 않음/ }).check();
  await expect(page.getByText('가린 곳을 뺀 나머지 부분을 검사합니다.')).toBeVisible();
  await expect(page.getByText('그린 검사 영역이 없어 사진 전체를 검사합니다.')).toHaveCount(0);
  await page.getByLabel('가리는 사유').fill('날짜 인쇄');
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '가린 채로 저장' }).click();
  await expect(page.getByText('가린 곳과 겹치는 불량 표시가 있습니다')).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('scratch-03.png');
  // 재검으로 바꾸면 저장된다
  await page.getByRole('radio', { name: /재검으로 보냄/ }).check();
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await expect(page.getByText('검사 영역 판 1을 저장했습니다.')).toBeVisible();
});

test('선택 도구로 도형을 옮기고 Delete로 지운다', async ({ page }) => {
  await open(page, 'recent-bracket');
  await page.getByRole('button', { name: '검사 영역 □' }).click();
  await drag(page, [0.2, 0.2], [0.5, 0.5]);
  await page.getByRole('button', { name: '선택', exact: true }).click();
  await drag(page, [0.35, 0.35], [0.55, 0.45]);
  await expect(page.locator('.rg-handle')).toHaveCount(4);
  await page.keyboard.press('Delete');
  await expect(page.getByText('그린 검사 영역이 없어 사진 전체를 검사합니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '검사 영역 저장' })).toBeDisabled();
});

test('겹쳐 그린 검사 영역 두 곳은 미리보기에서도 모두 보인다', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: '검사 영역 □' }).click();
  await drag(page, [0.1, 0.1], [0.65, 0.65]);
  await drag(page, [0.4, 0.4], [0.9, 0.9]);
  await page.getByRole('radio', { name: /가리고 검사하지 않음/ }).check();
  await page.getByLabel('모델이 보는 사진').check();
  // 실제 SVG를 렌더링해 바깥, 각각의 영역과 교집합의 불투명도를 확인한다.
  const samples = await page.locator('svg.rg-svg').evaluate(async (svg) => {
    const copy = svg.cloneNode(true) as SVGElement;
    copy.setAttribute('width', '100');
    copy.setAttribute('height', '100');
    const image = new Image();
    image.src =
      'data:image/svg+xml;charset=utf-8,' +
      encodeURIComponent(new XMLSerializer().serializeToString(copy));
    await image.decode();
    const ctx = document.createElement('canvas').getContext('2d')!;
    ctx.drawImage(image, 0, 0);
    return [5, 25, 50, 80, 95].map((i) => ctx.getImageData(i, i, 1, 1).data[3]);
  });
  expect(samples).toEqual([255, 0, 0, 0, 255]);
});

test('가린 범위 변경과 미저장 도형을 확인하고 모델 미리보기에서는 삭제하지 않는다', async ({
  page,
}) => {
  await open(page);
  const tool = page.getByRole('button', { name: '검사 영역 □' });
  const save = page.getByRole('button', { name: '검사 영역 저장' });
  const dialog = page.getByRole('alertdialog');
  await tool.click();
  await drag(page, [0.1, 0.1], [0.65, 0.65]);
  await drag(page, [0.4, 0.4], [0.9, 0.9]);
  await page.getByRole('radio', { name: /가리고 검사하지 않음/ }).check();
  await page.getByLabel('가리는 사유').fill('양쪽 여백');
  await save.click();
  await dialog.getByRole('button', { name: '가린 채로 저장' }).click();
  await expect(page.getByText('검사 영역 판 1을 저장했습니다.')).toBeVisible();
  const second = page.getByRole('button', { name: '검사 영역 2 · 사각형 고르기' });
  await second.click();
  await page.getByLabel('모델이 보는 사진').check();
  await stage(page).click();
  await page.keyboard.press('Delete');
  await expect(second).toBeVisible();
  await page.getByLabel('모델이 보는 사진').uncheck();
  await page.getByRole('button', { name: '검사 영역 2 · 사각형 지우기' }).click();
  await save.click();
  await expect(dialog).toContainText('가린 곳의 불량은 검사하지 않습니다');
  await dialog.getByRole('button', { name: '돌아가 고치기' }).click();
  const back = page.locator('#main').getByRole('link', { name: '프로젝트 설정' });
  await back.click();
  await expect(dialog).toContainText('검사 영역에 저장하지 않은 변경이 있습니다');
  await dialog.getByRole('button', { name: '편집 계속' }).click();
  await expect(second).toHaveCount(0);
  await expect(save).toBeEnabled();
  await back.click();
  await dialog.getByRole('button', { name: '변경을 버리고 이동' }).click();
  await expect(page.locator('[aria-labelledby="region-card-title"]')).toContainText(
    '판 1 · 검사 영역 2곳',
  );
});
