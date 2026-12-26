import { expect, test } from '@playwright/test';

// 지난 시간·남은 시간·처리 속도 (r3-progress). 값은 서버가 재고 화면은 옮기기만 한다.
// 근거가 없으면 숫자를 지어내지 않고 "남은 시간 계산 중"이라고 말한다. 가짜 어댑터 위에서 돈다.

const LEFT = /약 \d+(시간( \d+분)?|분) 남음|1분 미만 남음/;

test('자동 학습: 전체 경과·남은 시간과 지금 후보의 시간을 보이고, 서버에서 이어진다고 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train?fake=');
  // 이미 모델이 있는 프로젝트라 '다시 학습'이 시작 단추다. 기본 강도 '보통'은 자동 학습이다.
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  const time = page.getByTestId('training-time');
  await expect(time).toContainText('전체 경과 시간');
  // 처음에는 근거가 없어 숫자를 말하지 않거나, 진행 속도 기준으로 말한다 (지어낸 숫자는 없다)
  await expect(time).toContainText(/남은 시간 계산 중|지금까지의 진행 속도 기준/);
  await expect(page.getByTestId('candidate-time')).toContainText(/지금 후보 경과 시간 \d\d:\d\d/);
  // 진행이 쌓이면 진행 속도 기준의 숫자가 나온다
  await expect(time).toContainText(LEFT, { timeout: 20_000 });
  await expect(time).toContainText('지금까지의 진행 속도 기준');
  await expect(
    page.getByText(
      '이 화면을 닫거나 서버가 다시 시작되어도 자동 학습은 서버에서 남은 후보를 이어서 학습합니다.',
    ),
  ).toBeVisible();
});

test('후보 시험: 전체 경과와 남은 시간, 후보별 경과를 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/train/advanced/search?fake=');
  const search = page.locator('#main').getByRole('region', { name: '후보 시험' });
  await search.getByRole('button', { name: '후보 시험 시작' }).click();
  await expect(search.getByRole('heading', { name: '후보 시험 진행 중' })).toBeVisible();
  const time = search.getByTestId('search-time');
  await expect(time).toContainText(/전체 경과 시간 \d\d:\d\d/);
  await expect(time).toContainText(/남은 시간 계산 중|약 \d+분 남음|1분 미만 남음/);
  await expect(search.locator('.candidate').first()).toContainText(/경과 시간 \d\d:\d\d/);
  await expect(time).toContainText(LEFT, { timeout: 20_000 });
});

test('폴더 검사: 처리 속도와 남은 시간을 서버가 잰 대로 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  const pace = page.getByTestId('inspection-pace');
  await expect(pace).toContainText(/처리 속도와 남은 시간 계산 중|처리 속도: 분당 [\d.,]+장/);
  await expect(pace).toContainText(/분당 [\d.,]+장 · (약 \d+분 남음|1분 미만 남음)/);
});

test('실시간 검사: 들어오는 속도를 재기 전에는 계산 중이라고 말한다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect/watch?fake=');
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  const pace = page.getByTestId('inspection-pace');
  await expect(pace).toHaveText('처리 속도와 남은 시간 계산 중');
  await expect(pace).toContainText(/분당 120장/, { timeout: 15_000 });
});
