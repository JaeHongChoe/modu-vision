import { expect, test, type Page } from '@playwright/test';

// 운영 → 모델 → 검사 실행 가속 (가짜 어댑터). 장면은 ?accel= 로 고른다 (api/fake/acceleration.ts).

const open = async (page: Page, query = '') => {
  await page.goto(`/p/recent-screw/operate/model?fake=fast${query}`);
  await page.getByRole('link', { name: '검사 실행 가속' }).click();
  await expect(page).toHaveURL(/\/operate\/model\/acceleration/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 실행 가속');
};
const runtimes = (page: Page) =>
  page.getByRole('table', { name: '이 서버에서 쓸 수 있는 실행 방식' });
const row = (page: Page, name: string) => runtimes(page).getByRole('row').filter({ hasText: name });

test('동등성 확인을 통과한 실행 방식을 적용하고 기준 실행으로 되돌린다', async ({ page }) => {
  await open(page);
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
  await expect(row(page, 'OpenVINO')).not.toContainText('사용 가능');
  await expect(row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' })).toBeEnabled();
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  await expect(page.getByText(/평가 사진 48장 중 \d+장 비교/).first()).toBeVisible();

  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('사용 가능', { timeout: 20_000 });
  await expect(report).toContainText('불합격이 재검이나 합격으로 바뀐 사진이 없고');
  const compare = report.getByRole('table', { name: '판정 비교' });
  await expect(compare.getByRole('row', { name: /완화된 사진/ })).toContainText('0');
  await expect(compare.getByRole('row', { name: /엄격해진 사진/ })).toContainText('허용');
  const speed = report.getByRole('table', { name: '사진 한 장 처리 시간' });
  await expect(speed.getByRole('row', { name: /한 장 처리 \(중앙값\)/ })).toContainText('184 ms');
  await expect(report).toContainText('기준 실행 대비 1.90배');
  await expect(report).toContainText('2448 × 2048');

  await report.getByRole('button', { name: '이 실행 방식 적용…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('OpenVINO로 판정합니다');
  await dialog.getByRole('button', { name: '적용' }).click();
  const current = page.getByRole('region', { name: '현재 실행 방식' });
  await expect(current).toContainText('가속 실행 적용 중');
  await expect(row(page, 'OpenVINO')).toContainText('적용 중');
  await expect(report).toContainText('적용 중인 확인입니다.');
  const history = page.getByRole('region', { name: '확인 기록' });
  await expect(history.getByRole('table', { name: '적용 이력' })).toContainText(
    'OpenVINO 적용 · 엄격해진 사진 2장',
  );
  // 엄격해진 판정은 허용하지만, 적용한 뒤에도 몇 장인지와 어느 사진인지 보인다.
  await expect(current).toContainText('엄격하게 판정한 평가 사진이 2장');
  await current.getByText('엄격하게 판정한 사진 보기').click();
  await expect(current.getByRole('listitem')).toHaveText([
    'part-0218.png · 재검 → 불합격',
    'part-0244.png · 합격 → 재검',
  ]);
  await expect(current).toContainText('한 번 준비한 모델로 여러 사진을 이어서 판정합니다');

  await current.getByRole('button', { name: '기준 실행으로 되돌리기' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '되돌리기' }).click();
  await expect(current).toContainText('모든 사진을 기준 실행으로 판정합니다.');
  await expect(history.getByRole('table', { name: '적용 이력' })).toContainText(
    '기준 실행으로 되돌림',
  );
});

test('이어서 판정하면 결과가 달라지는 모델은 모델 목록과 실행 방식에 사진마다 새로 준비한다고 알린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&accel=stateful');
  const note = '사진마다 모델을 새로 준비해 판정합니다';
  await expect(page.locator('.in-use').first()).toContainText(note);
  await page.getByRole('link', { name: '검사 실행 가속' }).click();
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(note);
  if (process.env.MV_E2E_SHOTS)
    await page.screenshot({ path: `${process.env.MV_E2E_SHOTS}/stateful.png`, fullPage: true });
});

test('동등성을 통과해도 느려진 실행은 결과와 적용 전에 모두 알린다', async ({ page }) => {
  await open(page, '&accel=slow');
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('사용 가능', { timeout: 20000 });
  await expect(report).toContainText('기준 실행 대비 0.82배');
  await expect(report).toContainText('기준 실행보다 느렸습니다');
  await expect(report).toContainText('가속 실행의 중앙값으로 나눈 값');
  await expect(report).toContainText('판정 기준(양품 확신도)50%');
  await expect(report).toContainText('불합격 기준(불량 확신도)60%');
  await report.getByRole('button', { name: '이 실행 방식 적용…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('기준 실행보다 느렸습니다');
  await expect(dialog).toContainText('기준 실행 대비 0.82배');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
    '모든 사진을 기준 실행으로 판정합니다',
  );
});

test('불합격이 재검으로 바뀐 사진이 있으면 사용을 거절하고 그 사진을 보여 준다', async ({
  page,
}) => {
  await open(page, '&accel=refuse');
  await row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' }).click();
  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('사용 거절', { timeout: 20_000 });
  await expect(report.getByRole('listitem')).toHaveText([
    '불합격이 재검·합격으로, 또는 재검이 합격으로 바뀐 사진이 있습니다.',
    '불량 점수가 허용 오차보다 합격 쪽으로 움직인 사진이 있습니다.',
  ]);
  const examples = report.getByRole('table', { name: '판정이나 점수가 달라진 사진' });
  const changed = examples.getByRole('row', { name: /part-0131\.png/ });
  await expect(changed).toContainText('불합격');
  await expect(changed).toContainText('재검');
  await expect(changed).toContainText('완화');
  await expect(report.getByRole('button', { name: '이 실행 방식 적용…' })).toHaveCount(0);
});

test('판정 기준이 바뀌면 적용한 가속 실행 대신 기준 실행으로 판정 중임을 알린다', async ({
  page,
}) => {
  await open(page, '&accel=stale');
  const current = page.getByRole('region', { name: '현재 실행 방식' });
  await expect(current).toContainText('적용했지만 기준 실행으로 판정 중');
  await expect(current).toContainText('확인한 뒤 판정 기준(기준값·양품 이름표)이 바뀌었습니다.');
  await expect(current).toContainText('가속 실행 1,204회, 기준 실행 37회');
  await expect(page.getByText('이 결과는 적용할 수 없습니다', { exact: false })).toBeVisible();
  await expect(row(page, 'OpenVINO')).toContainText('이전 통과 · 재확인 필요');
  await expect(page.getByRole('region', { name: '확인 기록' })).toContainText(
    '이전 통과 · 재확인 필요',
  );
  const report = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  await expect(report.locator('[data-state]')).toHaveText('이전 통과 · 재확인 필요');
  await expect(report.getByRole('button', { name: /적용/ })).toHaveCount(0);
  await expect(current.getByText(/확인한 뒤 판정 기준/)).toHaveCount(1);
});

test('확인 번호와 초를 대조하고 이력을 선택하면 결과 제목에 초점이 간다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page, '&accel=applied');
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
  await expect(report.locator('[data-state]')).toHaveText('사용 가능', { timeout: 20_000 });
  await expect(report).toContainText('기준 실행 대비 4.65배');
});

test('운영 권한만 있으면 동등성을 확인할 수 있고 적용은 담당자가 한다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&role=team&accel=applied');
  await expect(page.getByText(/적용과 해제는 프로젝트 담당자에게 요청하십시오/)).toBeVisible();
  await expect(row(page, 'OpenVINO').getByRole('button', { name: '동등성 확인' })).toBeEnabled();
  await expect(page.getByRole('button', { name: '기준 실행으로 되돌리기' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '이 실행 방식 적용…' })).toHaveCount(0);
});

test('보기 전용 역할은 결과만 보고 확인·적용 단추가 없다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&role=viewer&accel=applied');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 실행 가속');
  await expect(page.getByText(/보기 전용입니다/)).toBeVisible();
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
    '가속 실행 적용 중',
  );
  await expect(page.getByRole('button', { name: '동등성 확인' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '기준 실행으로 되돌리기' })).toHaveCount(0);
});
