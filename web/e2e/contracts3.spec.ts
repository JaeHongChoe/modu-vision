import { expect, test, type Page } from '@playwright/test';

// 최신 백엔드 계약을 화면이 그대로 읽는지 (가짜 어댑터 record=dense-*의 합성 값).
// 검출·영역 분할 결과는 10초에 읽혀야 한다: 제목, 검증에서 확인한 점과 추가로 확인할 점, 다음 할 일 하나.

const h1 = (page: Page) => page.getByRole('heading', { level: 1 });
const reading = (page: Page) => page.getByTestId('dense-reading');
const reliable = (page: Page) => page.locator('.dense-col.is-reliable');
const unreliable = (page: Page) => page.locator('.dense-col.is-unreliable');

test.describe('검출 결과 (실데이터 모양)', () => {
  test('사진 단위도 낮고 결함 대부분을 놓치고 없는 표시가 많다', async ({ page }) => {
    await page.goto('/p/sample-detection/result?fake=fast&record=dense-poor');
    await expect(h1(page)).toHaveText('모델이 검증 사진의 불량 62곳 중 4곳만 찾았습니다');
    await expect(reliable(page)).toContainText('없음');
    await expect(unreliable(page)).toContainText('검증 불량 사진 19장 중 3장');
    await expect(reading(page)).toContainText('표시 밖을 포함해 사진 전체를 확인하십시오.');
    await expect(unreliable(page)).toContainText('불량 62곳 중 4곳을 찾았습니다');
    await expect(unreliable(page)).toContainText(
      '정답과 짝이 맞지 않은 박스가 148개 있습니다. 맞게 찾은 수보다 많습니다.',
    );
    await expect(reading(page).locator('.weak-next')).toContainText('이 모델로 검사하지 마십시오');
    await expect(reading(page)).toContainText('승인된 사전 학습 파일로 시작해 학습했습니다.');
    await expect(page.locator('.verdict-hero.is-weak')).toBeVisible();
  });

  test('승인된 사전 학습 파일이 없어 처음부터 학습: 다음 할 일은 관리자에게 설치 요청', async ({
    page,
  }) => {
    await page.goto('/p/sample-detection/result?fake=fast&record=dense-scratch');
    await expect(h1(page)).toHaveText('모델이 검증 사진의 불량 62곳 중 하나도 찾지 못했습니다');
    await expect(reading(page)).toContainText(
      '승인된 사전 학습 파일이 서버에 없어 처음부터 학습했습니다.',
    );
    await expect(reading(page).locator('.weak-next')).toContainText(
      '관리자에게 승인된 사전 학습 파일의 설치를 요청한 뒤 다시 학습하십시오',
    );
  });

  test('사전 학습으로 보통 결과: 불량 사진은 믿고 위치는 사람이 확인', async ({ page }) => {
    await page.goto('/p/sample-detection/result?fake=fast&record=dense-moderate');
    await expect(h1(page)).toHaveText(
      '검증 불량 사진 19장 중 16장에서 실제 불량 위치를 찾았습니다',
    );
    await expect(reliable(page)).toContainText('검증 불량 사진 19장 중 16장');
    await expect(unreliable(page)).toContainText('불량 62곳 중 35곳을 찾았습니다 (56.4%)');
    await expect(reliable(page)).not.toContainText('정답과 짝이 맞지 않은 박스');
    await expect(unreliable(page)).toContainText(
      '정답과 짝이 맞지 않은 박스가 15개 있습니다. 같은 불량을 중복으로 표시한 경우도 포함합니다.',
    );
    await page.getByText('종류별 숫자와 검증 방식', { exact: true }).click();
    await expect(page.locator('details.dense-details')).toContainText('자동 합격 기준과 별개');
    await expect(reading(page).locator('.weak-next')).toContainText(
      '표시된 위치는 사람이 확인해야 합니다',
    );
    await expect(page.locator('.verdict-hero.is-weak')).toHaveCount(0);
  });
});

test.describe('영역 분할 결과 (실데이터 모양)', () => {
  test('거의 찾지 못함, 처음부터 학습, 보통', async ({ page }) => {
    await page.goto('/p/sample-segmentation/result?fake=fast&record=dense-poor');
    await expect(h1(page)).toHaveText('모델이 검증 사진의 불량 19개 중 1개만 찾았습니다');
    await expect(unreliable(page)).toContainText('검증 불량 사진 12장 중 1장');
    await expect(page.getByTestId('decision-strip')).toContainText(
      '시험·운영 검사를 시작할 수 없습니다.',
    );
    const improve = page.getByTestId('improve-actions');
    await expect(improve).toContainText('불량 영역을 표시한 뒤 다시 학습하십시오.');
    await expect(improve).not.toContainText('박스');
    await expect(reading(page)).toContainText('표시 밖을 포함해 사진 전체를 확인하십시오.');
    await page.goto('/p/sample-segmentation/result?fake=fast&record=dense-scratch');
    await expect(h1(page)).toHaveText('모델이 검증 사진의 불량 19개 중 하나도 찾지 못했습니다');
    await expect(reading(page).locator('.weak-next')).toContainText('관리자에게');
    await page.goto('/p/sample-segmentation/result?fake=fast&record=dense-moderate');
    await expect(h1(page)).toHaveText('검증 불량 12장 중 10장에서 불량 영역을 찾았습니다');
    await expect(unreliable(page)).toContainText('불량 19개 중 11개를 찾았습니다');
  });
});

async function inspectFromServerFolder(page: Page, project: string, scene: string) {
  await page.goto(`/p/${project}/operate/inspect?fake=fast&record=${scene}`);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  await page
    .getByRole('button', { name: /확인 시작/ })
    .first()
    .click();
  await expect(page.locator('.review h2')).toBeVisible();
}

test('위치를 충분히 찾지 못한 모델(서버 사유)이면 한 장씩 확인이 사진 전체를 보라고 한다', async ({
  page,
}) => {
  // 검사 금지 장면은 시작 화면에서 검사를 열 수 없다. 한 장씩 확인은 위치만 약한 장면으로 연다.
  await inspectFromServerFolder(page, 'sample-detection', 'dense-moderate');
  await expect(page.locator('.whole-photo-note')).toHaveCount(0);
  await inspectFromServerFolder(page, 'sample-segmentation', 'dense-moderate');
  await expect(page.locator('.whole-photo-note')).toHaveCount(0);
});

test('검사 금지인 모델은 검사 시작 화면에서 시작하지 못한다', async ({ page }) => {
  await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-poor');
  await expect(
    page
      .getByRole('status')
      .filter({ hasText: '불량 위치를 충분히 찾지 못한 모델이라 검사를 시작할 수 없습니다' }),
  ).toBeVisible();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeDisabled();
  // 실시간 검사 입구도 두지 않는다
  await expect(page.getByRole('button', { name: /실시간 검사/ })).toHaveCount(0);
  await page.goto('/p/sample-detection/operate/inspect/watch?fake=fast&record=dense-poor');
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await expect(page.getByText('이 모델로는 검사를 시작할 수 없습니다')).toBeVisible();
  await expect(page.getByRole('button', { name: '실시간 검사 시작' })).toBeDisabled();
  // 승인된 사전 학습 파일 없이 학습한 모델도 같다 (분할)
  await page.goto('/p/sample-segmentation/operate/inspect?fake=fast&record=dense-scratch');
  await expect(
    page.getByRole('status').filter({
      hasText: '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다.',
    }),
  ).toBeVisible();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeDisabled();
  // 위치만 약한 모델은 시작할 수 있다
  await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-moderate');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeEnabled();
});

test('검출·분할 설정: 목표 미검률과 표본 비율이 보이고, 먼저 허용은 서버가 받는 사유에만', async ({
  page,
}) => {
  await page.goto('/p/sample-detection/settings?fake=fast&record=dense-moderate&role=manager');
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(card.getByRole('spinbutton', { name: '목표 미검률 (%)' })).toBeVisible();
  await expect(card.getByRole('spinbutton', { name: '표본 확인 비율 (%)' })).toBeVisible();
  // 근거 부족(miss_bound_exceeded)은 검출에서 먼저 허용을 받지 않는다
  await expect(card.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await expect(card).toContainText(
    '불량을 놓칠 위험이 목표 이내라고 확인되지 않은 모델은 담당자가 먼저 허용할 수 없습니다',
  );
});
