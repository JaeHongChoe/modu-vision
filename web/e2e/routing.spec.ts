import { expect, test, type Page } from '@playwright/test';

// 첫날 판정 경로: 결과 확인과 운영 모델 지정에서 "사람이 확인할 양"과 남은 근거를 보인다 (가짜 어댑터).

const forecast = (page: Page) => page.getByTestId('routing-forecast');

test('결과 확인의 자동 합격 카드는 펼치면 하루에 사람이 확인할 양과 남은 근거, 가장 빠른 방법을 보인다', async ({
  page,
}) => {
  for (const [width, theme] of [
    [1366, 'light'],
    [1920, 'dark'],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: theme });
    await page.goto('/p/recent-screw/result?fake=fast');
    const card = page.getByRole('region', { name: '자동 합격' });
    const workload = page.locator('[data-figure="review"]');
    await expect(workload).toContainText('운영 검사 예상');
    await expect(workload).toContainText(
      '시험 40장 중 사람이 확인할 사진 34장(재검 3 + 보류한 합격 후보 31) + 표본 약 0.3장',
    );
    const box = card.getByTestId('routing-forecast');
    await expect(box).toHaveCount(0);
    await card.getByRole('button', { name: /근거 보기/ }).click();
    await expect(card).toContainText(
      '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.',
    );
    await expect(box).toContainText(/하루 1,000장을 검사할 때 약 \d+장을 사람이 확인합니다\./);
    // 하루에 확인할 양은 남고, 여는 데 필요한 수와 방법은 없다
    await expect(card).not.toContainText(/필요 30장|부품 120개|가장 빠른 방법|아직 필요한 근거/);
    await expect(box).toContainText('시험 사진 40장의 판정');
    await expect(box).toContainText('불합격 6장');
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(overflow).toBe(false);
  }
});

// 자동 합격을 여는 조건에 관한 시험이므로 그 기능을 연 서버로 돈다
test('현장 확인 전에 저장 평가가 모자라면 불량 사진부터 보강한다', async ({ page }) => {
  await page.goto('/p/sample-detection/result?fake=fast,opened&record=dense-moderate');
  const card = page.getByRole('region', { name: '자동 합격' });
  const open = () => card.getByRole('button', { name: /근거 보기/ }).click();
  await open();
  await expect(card).toContainText('저장 평가에 쓸 불량 사진이 없습니다.');
  await expect(card).not.toContainText('놓친 불량 0장');
  await page.goto(
    '/p/sample-detection/result?fake=fast,opened&record=dense-moderate,saved-evaluation',
  );
  await open();
  await expect(card).toContainText('검증 불량 사진 19장 / 필요 30장');
  await expect(card).toContainText('독립 시험 사진만 세며 검증 사진은 포함하지 않습니다');
  await expect(card).toContainText('위치를 찾지 못한 불량 사진 3장');
  await expect(card).toContainText('다시 학습하면 새 모델의 현장 근거는 처음부터 모읍니다.');
  await expect(card).not.toContainText('하나도 놓치지 않으면 자동 합격이 열립니다');
  await expect(card.getByRole('link', { name: /검사 결과 확인/ })).toHaveCount(0);
  const add = card.getByRole('link', { name: '불량 사진 추가' });
  await expect(add).toBeVisible();
  await expect(card.getByTestId('routing-forecast')).toContainText(
    '비교한 불량 사진 19장 / 필요 30장',
  );
  await expect(card.getByTestId('routing-forecast')).toContainText(
    '위치를 찾지 못한 불량 사진 3장',
  );
  await add.click();
  await expect(page).toHaveURL(/\/p\/sample-detection\/data$/);
  await page.goto(
    '/p/sample-detection/result?fake=fast,opened&record=dense-moderate,saved-evaluation&role=inspector',
  );
  await expect(card.getByText('보류', { exact: true })).toBeVisible();
  await expect(card.getByRole('link', { name: '불량 사진 추가' })).toHaveCount(0);
});

test('운영 모델 지정 대화상자에도 지금 설정의 재검 양과 자동 합격의 상태가 나온다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const models = page.getByRole('table', { name: '완료한 모델' });
  await models.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByTestId('designation-pass-after')).toHaveText(
    '지정 후 자동 합격: 보류 이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.',
  );
  const workload = dialog.getByTestId('designation-daily');
  await expect(workload).toContainText(
    '시험 40장 중 사람이 확인할 사진 34장(재검 3 + 보류한 합격 후보 31) + 표본 약 0.3장',
  );
  await expect(workload).toContainText(
    '비운영 검사에서는 사람이 확인할 사진을 합격·불합격 후보 중에서 따로 뽑지 않습니다.',
  );
  expect((await workload.boundingBox())!.width).toBeGreaterThanOrEqual(228);
  await expect(dialog.getByRole('button', { name: '취소' })).toBeInViewport({ ratio: 1 });
  const box = dialog.getByTestId('routing-forecast');
  await expect(box).toContainText(/약 \d+장을 사람이 확인합니다/);
  await expect(box).not.toContainText(/아직 필요한 근거|시험 사진 40장의 판정/);
});

test('자동 합격이 열린 결과는 재검과 무작위 확인 표본을 사람이 본다고 말하고 남은 근거를 보이지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
  await page
    .getByRole('region', { name: '자동 합격' })
    .getByRole('button', { name: /근거 보기/ })
    .click();
  const box = forecast(page);
  await expect(page.locator('[data-figure="review"]')).toContainText(
    '시험 160장 중 재검 4장 + 표본 약 7.8장',
  );
  await expect(box).toContainText('재검 4장');
  await expect(box).toContainText('재검 사진은 모두 사람이 확인합니다');
  await expect(box).toContainText('무작위 확인 표본만 사람이 확인합니다');
  await expect(box).not.toContainText('자동 합격에 아직 필요한 근거');
});
