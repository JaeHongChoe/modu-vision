import { expect, test, type Page } from '@playwright/test';

// 운영 → 모델 → 검사 실행 가속 (가짜 어댑터). 장면은 ?accel= 로 고른다 (api/fake/acceleration.ts).

// 가속은 ‘고급 설정’에 접혀 있다
const enter = async (page: Page) => {
  await page.locator('summary').filter({ hasText: '고급 설정' }).click();
  await page.getByRole('link', { name: '검사 실행 가속' }).click();
};
const open = async (page: Page, query = '') => {
  await page.goto(`/p/recent-screw/operate/model?fake=fast${query}`);
  await enter(page);
  await expect(page).toHaveURL(/\/operate\/model\/acceleration/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 실행 가속');
};
const runtimes = (page: Page) =>
  page.getByRole('table', { name: '이 서버에서 측정할 수 있는 실행 방식' });
const row = (page: Page, name: string) => runtimes(page).getByRole('row').filter({ hasText: name });

test('동등성 확인은 측정 기록만 남기고 판정은 기준 실행으로 유지한다', async ({ page }) => {
  await open(page);
  await expect(page.getByText(/측정 결과는 판정에 쓰지 않습니다/).first()).toBeVisible();
  // 운영 묶음의 '모델'이 선택된 채로 있다
  await expect(
    page.getByRole('navigation', { name: '운영 묶음' }).getByRole('link', { name: '모델' }),
  ).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
    '모든 사진을 기준 실행으로 판정합니다.',
  );
  await expect(row(page, 'TensorRT')).toContainText('서버에 설치되지 않음');
  await expect(row(page, 'TensorRT').getByRole('button', { name: '동등성 확인' })).toBeDisabled();
  await expect(row(page, 'OpenVINO')).toContainText('동등성 확인 가능');
  await expect(row(page, 'OpenVINO')).toContainText('확인 기록 없음');
  await expect(row(page, 'OpenVINO')).not.toContainText('기준 충족');
  await expect(row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' })).toBeEnabled();
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  await expect(page.getByText(/평가 사진 48장 중 \d+장 비교/).first()).toBeVisible();

  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('기준 충족', { timeout: 20_000 });
  await expect(report).toContainText('불합격이 재검이나 합격으로 바뀐 사진이 없고');
  const compare = report.getByRole('table', { name: '판정 비교' });
  await expect(compare.getByRole('row', { name: /완화된 사진/ })).toContainText('0');
  await expect(compare.getByRole('row', { name: /엄격해진 사진/ })).toContainText('허용');
  const speed = report.getByRole('table', { name: '사진 한 장 처리 시간' });
  await expect(speed.getByRole('row', { name: /한 장 처리 \(중앙값\)/ })).toContainText('184 ms');
  await expect(report).toContainText('기준 실행 대비 1.90배');
  await expect(report).toContainText('2448 × 2048');

  await expect(report).toContainText('측정 기록이며 판정에는 쓰지 않습니다');
  await expect(report).toContainText('part-0218.png');
  await expect(page.getByRole('button', { name: /적용/ })).toHaveCount(0);
  const current = page.getByRole('region', { name: '현재 실행 방식' });
  await expect(current).toContainText('모든 사진을 기준 실행으로 판정합니다.');
  await expect(current).toContainText('한 번 준비한 모델로 여러 사진을 이어서 판정합니다');
  await expect(page.getByRole('table', { name: '이전 버전의 적용 이력' })).toHaveCount(0);
  if (process.env.MV_E2E_SHOTS)
    await page.screenshot({ path: `${process.env.MV_E2E_SHOTS}/measured.png`, fullPage: true });
});

test('이전 버전에서 적용한 가속 실행은 쓰지 않는 이유를 알리고 기록을 지울 수 있다', async ({
  page,
}) => {
  await open(page, '&accel=earlier');
  const current = page.getByRole('region', { name: '현재 실행 방식' });
  await expect(current).toContainText('이전 버전에서 적용한 가속 실행은 쓰지 않습니다');
  await expect(current).toContainText('이전에 적용한 OpenVINO 대신 기준 실행으로 판정합니다');
  await expect(current).toContainText('acc_seed01');
  if (process.env.MV_E2E_SHOTS)
    await page.screenshot({ path: `${process.env.MV_E2E_SHOTS}/earlier.png`, fullPage: true });
  await current.getByRole('button', { name: '이전 적용 기록 지우기' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('판정 방식은 바뀌지 않습니다.');
  await dialog.getByRole('button', { name: '지우기' }).click();
  await expect(current).not.toContainText('이전 버전에서 적용한');
  await expect(page.getByRole('table', { name: '이전 버전의 적용 이력' })).toContainText(
    '기준 실행으로 되돌림',
  );
});

test('구조로 확인하지 못한 모델은 연산 이름과 함께 사진마다 새로 준비한다고 알린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&accel=unshown');
  const note = /확인되지 않은 연산\(RandomNormalLike\).*사진마다 모델을 새로 준비해 판정합니다/;
  // 운영 모델의 펼친 칸에 있다
  const models = page.getByRole('table', { name: '완료한 모델' });
  await models.locator('tr.in-use').getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(models.locator('.recorded')).toContainText(note);
  await enter(page);
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(note);
});

test('이어서 판정하면 결과가 달라지는 모델은 모델 목록과 실행 방식에 사진마다 새로 준비한다고 알린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&accel=stateful');
  const note = '사진마다 모델을 새로 준비해 판정합니다';
  // 운영 모델의 펼친 칸에 있다
  const models = page.getByRole('table', { name: '완료한 모델' });
  await models.locator('tr.in-use').getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(models.locator('.recorded')).toContainText(note);
  await enter(page);
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(note);
  if (process.env.MV_E2E_SHOTS)
    await page.screenshot({ path: `${process.env.MV_E2E_SHOTS}/stateful.png`, fullPage: true });
});

test('기준을 충족해도 느려진 실행은 결과에 알린다', async ({ page }) => {
  await open(page, '&accel=slow');
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('기준 충족', { timeout: 20000 });
  await expect(report).toContainText('기준 실행 대비 0.82배');
  await expect(report).toContainText('기준 실행보다 느렸습니다');
  await expect(report).toContainText('가속 실행의 중앙값으로 나눈 값');
  await expect(report).toContainText('판정 기준(양품 확신도)50%');
  await expect(report).toContainText('불합격 기준(불량 확신도)60%');
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
    '모든 사진을 기준 실행으로 판정합니다',
  );
});

test('불합격이 재검으로 바뀐 사진이 있으면 기준 미충족으로 적고 그 사진을 보여 준다', async ({
  page,
}) => {
  await open(page, '&accel=refuse');
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('기준 미충족', { timeout: 20_000 });
  await expect(report.getByRole('listitem')).toHaveText([
    '불합격이 재검·합격으로, 또는 재검이 합격으로 바뀐 사진이 있습니다.',
    '불량 점수가 허용 오차보다 합격 쪽으로 움직인 사진이 있습니다.',
  ]);
  const examples = report.getByRole('table', { name: '판정이나 점수가 달라진 사진' });
  const changed = examples.getByRole('row', { name: /part-0131\.png/ });
  await expect(changed).toContainText('불합격');
  await expect(changed).toContainText('재검');
  await expect(changed).toContainText('완화');
});

test('측정한 뒤 판정 기준이 바뀌면 이전 측정이라고 알린다', async ({ page }) => {
  await open(page, '&accel=stale');
  await expect(row(page, 'OpenVINO')).toContainText('이전 측정 · 조건 변경');
  await expect(page.getByRole('region', { name: '확인 기록' })).toContainText(
    '이전 측정 · 조건 변경',
  );
  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('이전 측정 · 조건 변경');
  await expect(report).toContainText('지금의 결과를 보려면 다시 확인하십시오');
});

test('확인 번호와 초를 대조하고 이력을 선택하면 결과 제목에 초점이 간다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page, '&accel=earlier');
  const log = page.getByRole('table', { name: '최근 동등성 확인' });
  await expect(log.getByRole('columnheader', { name: '확인 번호' })).toBeVisible();
  const saved = log.getByRole('row').filter({ hasText: 'acc_seed01' });
  await expect(saved).toContainText(/\d{2}:\d{2}:\d{2}/);
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  await saved.getByRole('button', { name: '보기' }).click({ timeout: 20000 });
  const heading = page.getByRole('heading', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' })).toContainText(
    'acc_seed01',
  );
  const tabs = await page.getByRole('navigation', { name: '운영 묶음' }).boundingBox();
  expect((await heading.boundingBox())!.y).toBeGreaterThanOrEqual(tabs!.y + tabs!.height);
});

test('GPU가 있는 서버에서는 TensorRT도 확인할 수 있다', async ({ page }) => {
  await open(page, '&accel=gpu');
  await expect(row(page, 'TensorRT')).toContainText('GPU 0');
  await row(page, 'TensorRT').getByRole('button', { name: '동등성 확인' }).click();
  const report = page.getByRole('region', { name: 'TensorRT 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('기준 충족', { timeout: 20_000 });
  await expect(report).toContainText('기준 실행 대비 4.65배');
});

test('운영 권한만 있으면 동등성을 확인할 수 있고 이전 적용 기록은 담당자가 지운다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&role=team&accel=earlier');
  await expect(row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' })).toBeEnabled();
  await expect(page.getByRole('button', { name: '이전 적용 기록 지우기' })).toHaveCount(0);
});

test('보기 전용 역할은 결과만 보고 단추가 없다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&role=viewer&accel=earlier');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 실행 가속');
  await expect(page.getByText(/보기 전용입니다/)).toBeVisible();
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
    '이전 버전에서 적용한 가속 실행은 쓰지 않습니다',
  );
  await expect(page.getByRole('button', { name: '동등성 확인' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '이전 적용 기록 지우기' })).toHaveCount(0);
});
