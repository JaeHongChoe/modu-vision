import { expect, test, type Page } from '@playwright/test';

// 자동 합격(결과 확인), 목표 미검률·먼저 허용(프로젝트 설정), 보류 한 줄과 재검 순서, 두 단계 멈춤, 샘플 표지. 가짜 어댑터 위에서 돈다.
// 가짜 양품/불량 결과: 검증 불량 7장 중 1장 놓침(보류). ?record=auto-pass-open 이면 60장 모두 막음(허용).

const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });

test('검사자의 근거 보기는 보류 근거를 펼치고 설정·학습 단추를 노출하지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=inspector#pass-evidence');
  const box = evidence(page);
  await expect(box).toBeInViewport();
  await expect(box.locator('.evidence-toggle')).toHaveAttribute('aria-expanded', 'true');
  await expect(box.locator('.evidence-details')).toBeVisible();
  await expect(box).toContainText('보류');
  await expect(box).toContainText('부품 7개 (6개 막음 · 1개 놓침)');
  await expect(box.locator('a[href*="/settings"], a[href$="/train"]')).toHaveCount(0);
});

test('보류: 상태 낱말·한 문장·진행 한 줄·주 단추 하나, 숫자와 순위는 근거 보기 안에만 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  const box = evidence(page);
  await expect(box).toBeVisible();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(box).toContainText(
    '합격 후보도 사람이 확인하십시오. 현장에서 확인한 결과만으로는 놓친 불량이 목표 범위 안에 있다고 판단할 수 없습니다.',
  );
  await expect(box).toContainText(
    '불량 부품 120개를 더 확인하고 하나도 놓치지 않으면 자동 합격이 열립니다',
  );
  await expect(box.getByRole('progressbar')).toHaveAttribute(
    'aria-label',
    '자동 합격에 필요한 불량 부품 127개 중 7개 확인',
  );
  // 근거 부족 보류는 다시 학습이 아니라 현장에서 확인한 검사 결과로 풀린다
  await expect(box.getByRole('link', { name: '검사 결과 확인' })).toHaveClass(/primary/);
  await expect(box.getByRole('link', { name: '검사 결과 확인', exact: true })).toHaveAttribute(
    'href',
    /\/operate\/inspect$/,
  );
  await expect(box.getByRole('link', { name: '불량 사진 추가' })).toHaveCount(0);
  // 상한·95%·순위는 첫 화면에 없다
  await expect(box).not.toContainText('60.6%');
  await expect(box).not.toContainText('95%');
  await expect(box.getByRole('table')).toHaveCount(0);
  // 짧은 상태 표시 (지난번 710 px)
  const height = (await box.boundingBox())?.height ?? 999;
  expect(height).toBeLessThan(240);
  // 현장 적용은 다른 주 단추를 권하지 않는다: 폴더 검사는 보조 단추
  await expect(page.locator('.usebar .btn.primary')).toHaveCount(0);
  await expect(page.locator('.usebar')).toContainText('평가 사진에서 놓친 불량');

  await box.getByRole('button', { name: /근거 보기/ }).click();
  // 숫자끼리 맞는다: 결과의 불량 7장 중 6장 검출 ↔ 근거의 7개 중 6개 막음·1개 놓침
  await expect(page.locator('.facts')).toContainText('불량 7장 중 6장 검출');
  await expect(box).toContainText('부품 7개 (6개 막음 · 1개 놓침)');
  await expect(box).toContainText('지금 근거로는 60.6% 이하라고만 말할 수 있습니다 (목표 5% 이하)');
  await expect(box).toContainText('불량 부품 120개 더');
  await expect(box).toContainText('95% 신뢰 수준에서 말할 수 있는 최댓값입니다');
  await expect(box).toContainText('상위 10%(4장)만 보아도 목록에 있던 불량 2장 중 2장');
  await box.locator('summary', { hasText: '구간별 표' }).click();
  const table = box.getByRole('table');
  await expect(table.locator('caption')).toContainText(
    '자동 불합격으로 먼저 빠진 불량은 이 표에 없습니다',
  );
  await expect(table.getByRole('row')).toHaveCount(5);
  await expect(table.getByRole('row', { name: /상위 5%/ })).toContainText('2 / 34장');
});

test('허용: 무엇을 확인했는지와 애매한 사진은 계속 재검이라는 것을 말하고, 보증으로 읽히지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
  const box = evidence(page);
  await expect(box.getByText('허용', { exact: true })).toBeVisible();
  await expect(page.locator('.facts')).toContainText('불량 60장 중 60장 검출');
  await expect(box).toContainText(
    '현장에서 확인한 불량 부품 97개로 놓친 불량이 목표 범위 안에 있음을 확인했습니다',
  );
  await expect(box).toContainText('무작위 표본은 사람이 확인하며');
  await expect(box.getByRole('progressbar')).toHaveCount(0);
  await expect(box.getByRole('link', { name: '불량 사진 추가' })).toHaveCount(0);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText('부품 97개 (모두 막음)');
  await expect(box).toContainText('5% 이하 (목표 5% 이하 · 충족)');
  await expect(box.getByRole('table')).toHaveCount(0);
  await expect(page.locator('.usebar .btn.primary')).toHaveText('폴더 검사 시작');
});

test('먼저 허용은 프로젝트 설정의 자동 합격 기준에만 있고, 근거를 다시 보이고 문구를 그대로 입력해야 하며, 결과로 돌아가는 길이 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=manager');
  const box = evidence(page);
  await expect(box.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await box.getByRole('link', { name: /자동 합격 기준/ }).click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  // 고정 머리글에 제목이 가리지 않는다
  const top = (await card.getByRole('heading', { name: '자동 합격 기준' }).boundingBox())?.y ?? 0;
  const header = (await page.locator('header').first().boundingBox())?.height ?? 0;
  expect(top).toBeGreaterThanOrEqual(header);
  await card.getByRole('button', { name: /먼저 허용/ }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('불량이 그대로 통과할 수 있습니다');
  await expect(dialog.getByRole('row', { name: /따로 확인한 불량/ })).toContainText(
    '7개 (놓침 1개)',
  );
  await expect(dialog.getByRole('row', { name: /놓칠 수 있는 비율/ })).toContainText('최대 60.6%');
  const needed = dialog.getByRole('row', { name: /목표까지 더 필요한 불량/ });
  await expect(needed).toContainText('이후 놓치는 불량이 없을 때');
  await expect(needed.getByRole('cell')).toHaveText('120개');
  const input = dialog.getByLabel(/‘자동 합격 허용’을 그대로 입력하십시오/);
  await expect(input).toBeFocused();
  await input.fill('허용');
  await dialog.getByRole('button', { name: '허용', exact: true }).click();
  await expect(dialog.getByText('입력한 문구가 다릅니다.')).toBeVisible();
  await expect(input).toHaveAttribute('aria-invalid', 'true');
  await input.fill('자동 합격 허용');
  await dialog.getByLabel('자동 합격 예외 허용 사유').fill('평가 기록을 검토했습니다.');
  await dialog.getByRole('button', { name: '허용', exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(card).toContainText('계정이');
  await page.getByRole('link', { name: '결과 확인으로 돌아가기' }).click();
  await expect(box.getByText('담당자 허용', { exact: true })).toBeVisible();
  await expect(box).toContainText('불량이 통과할 수 있습니다');
  await page.goBack();
  await card.getByRole('button', { name: '허용 해제' }).click();
  await page.getByRole('link', { name: '결과 확인으로 돌아가기' }).click();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
});

test('담당자가 목표 미검률을 바꾸면 허용 여부와 필요한 불량 수만 다시 판단한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=manager#pass-evidence');
  await evidence(page)
    .getByRole('link', { name: /자동 합격 기준/ })
    .click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(card).toBeVisible();
  const field = card.getByLabel('목표 미검률 (%)');
  await expect(field).toHaveValue('5');
  await expect(card).toContainText('불량 100개 중 합격으로 빠져나갈 수 있는 수를 5개 이하로');
  await expect(card).toContainText('진행 중인 검사의 남은 사진에도 새 목표를 적용하며');
  await expect(card.getByLabel('확인으로 보낼 양품 비율 (%)')).toHaveCount(0);
  await field.fill('0.1');
  await expect(card).toContainText('불량 1,000개 중 합격으로 빠져나갈 수 있는 수를 1개 이하로');
  await field.fill('2.5');
  await expect(card).toContainText('불량 1,000개 중 합격으로 빠져나갈 수 있는 수를 25개 이하로');
  await field.fill('0.19');
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  await expect(card).toContainText('0.1% 단위로 입력하십시오.');
  await expect(card.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await field.fill('60');
  await expect(card.getByText('0.1 이상 50 이하로 입력하십시오.')).toBeVisible();
  await expect(card.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await field.fill('10');
  await expect(card).toContainText('수를 10개 이하로');
  await card.getByRole('button', { name: '저장', exact: true }).click();
  await expect(card.getByText('저장했습니다: 목표 미검률.')).toBeVisible();
  await expect(card.getByText('지금 목표 10%')).toBeVisible();
  // 같은 근거, 새 목표: 상한은 그대로이고 필요한 불량 수만 달라진다
  await page.getByRole('link', { name: '결과 확인으로 이동' }).click();
  const box = evidence(page);
  await expect(box).toContainText(
    '불량 부품 55개를 더 확인하고 하나도 놓치지 않으면 자동 합격이 열립니다',
  );
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText('60.6% 이하라고만 말할 수 있습니다 (목표 10% 이하)');
});

test('담당자가 아니면 근거는 보이지만 기준으로 가는 길은 없고 담당자가 정한다고 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=team');
  const box = evidence(page);
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(page.getByTestId('decision-strip')).not.toContainText('지정할 수 있');
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box.getByRole('link', { name: /자동 합격 기준/ })).toHaveCount(0);
  await expect(box).toContainText('담당자가 프로젝트 설정에서 정합니다');
  await expect(box).toContainText(
    '자동 합격의 예외 허용은 운영 권한이 있는 프로젝트 소유자와 관리자만',
  );
});

test('보류 중에는 폴더 검사도 합격 후보를 재검으로 보내고, 검사 결과·한 장씩 확인·오늘이 한 줄로 말한다. 목록은 불량 가능성을 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  // 서버처럼 합격이 없다 (모두 재검 또는 불합격)
  await expect(page.locator('.run-counts > div').first()).toContainText('0');
  await expect(page.locator('.held-note')).toContainText('자동 합격 보류 중');
  // 순서를 만든 값이 열로 보인다
  await expect(page.locator('table.run-table thead')).toContainText('불량 가능성');
  // 점수가 없는 사진(처리 실패)이 먼저이고 사람이 꼭 본다고 말한다. 그다음은 불량 가능성 높음부터
  await expect(page.locator('table.run-table tbody tr').first()).toContainText('점수 없음');
  await expect(page.locator('table.run-table tbody')).toContainText('높음');
  await page
    .getByRole('button', { name: /확인 시작/ })
    .first()
    .click();
  await expect(page.locator('.review .order-note')).toContainText('재검 대기 순서');
  await expect(page.locator('.review .order-note')).toContainText('표본과 점수 없는 사진부터');
  await expect(page.locator('.review .order-note')).toContainText('불량 가능성이 높은 순서');
  await expect(page.locator('.review .order-note')).not.toContainText('보류하는 동안');
  await expect(page.locator('.review .held-note')).toBeVisible();
  await expect(page.locator('.review-side .suspicion')).toBeVisible();
  // 한 장씩 확인에서는 집계 카드를 두지 않는다
  await expect(page.locator('.run-counts')).toHaveCount(0);
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.locator('#home-review')).toHaveText('재검 확인');
  await expect(page.locator('.queue-row .held-note').first()).toContainText('자동 합격 보류 중');
  await page
    .locator('.queue-row .held-note')
    .first()
    .getByRole('link', { name: '근거 보기' })
    .click();
  await expect(evidence(page).getByRole('button', { name: /근거 보기/ })).toHaveAttribute(
    'aria-expanded',
    'true',
  );
});

test('이상 영역: 점수를 매기지 못한 재검은 실제 점수를 표시하지 않고 먼저 확인한다', async ({
  page,
}) => {
  await page.goto('/p/sample-anomaly/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  const table = page.locator('table.run-table');
  await expect(table.locator('th[aria-sort="other"]')).toContainText('이상 점수');
  await expect(table.locator('tbody tr').first()).toContainText('점수 없음');
  await expect(table).toContainText('0.5000');
  await expect(table).not.toContainText(/Infinity|NaN/);
  await expect(page.locator('.run-table-wrap .section-lead')).toContainText(
    '표본과 점수 없는 사진부터',
  );
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await expect(page.locator('.review .order-note')).toContainText(
    '표본과 점수 없는 사진부터, 나머지는 이상 점수가 높은 순서',
  );
  await expect(page.getByLabel('처리 불가 사유')).toBeVisible();
});

test('이상 영역: 긴 소수 기준과 시험 수가 넓은 화면에서 잘리지 않고 재검과 구분된다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('/p/sample-anomaly/result?fake=fast');
  await page.locator('summary', { hasText: '사진별 판정과 판정 기준' }).click();
  const input = page.getByRole('spinbutton', { name: '판정 기준 값' });
  await input.fill('0.8934000000234556');
  expect(
    await input.evaluate(
      (el: HTMLInputElement) => el.checkValidity() && el.scrollWidth <= el.clientWidth,
    ),
  ).toBe(true);
  const preview = page.locator('.threshold-preview');
  await expect(preview).toContainText('기준 이상입니다.');
  await expect(preview).not.toContainText('불합격으로 판정');
  const width = (await preview.boundingBox())!.width;
  expect((await preview.locator('p').first().boundingBox())!.width).toBeGreaterThan(width * 0.9);
  await input.press('ArrowUp');
  expect(Number(await input.inputValue())).toBeGreaterThan(0.8934);
  await expect(input).toHaveValue('0.8944000000234556');
  await input.press('ArrowDown');
  await expect(input).toHaveValue('0.8934000000234556');
  const slider = page.getByRole('slider', { name: '판정 기준', exact: true });
  await input.fill('0.89779');
  await expect(slider).toHaveValue('0.89779');
  await expect(slider).toHaveAttribute('aria-valuetext', '0.89779');
  await slider.press('ArrowRight');
  await expect(input).toHaveValue('0.89879');
  await slider.press('ArrowLeft');
  await expect(input).toHaveValue('0.89779');
  await input.fill('1.01');
  await expect(preview).toContainText('0 이상 1 이하');
  await input.fill('0');
  await expect(preview).toContainText('막대 범위를 벗어났습니다.');
});

test('이상 영역: 보류 근거와, 양품만으로 정한 모델의 불량 검증 없음', async ({ page }) => {
  await page.goto('/p/sample-anomaly/result?fake=fast');
  await expect(evidence(page).getByText('보류', { exact: true })).toBeVisible();
  // 시험 표의 기준은 항상 보인다. 근거 보기 안의 수치가 펼치기 전에 중복 노출되지 않아야 한다.
  const caption = page.locator('.verdict-hero .cm caption');
  await expect(caption).toHaveText(/^시험 사진, 기준 \d/);
  const thresholdLine = evidence(page).getByText(/^시험 사진, 기준 \d/);
  await expect(thresholdLine).toHaveCount(0);
  await evidence(page)
    .getByRole('button', { name: /근거 보기/ })
    .click();
  await expect(thresholdLine).toBeVisible();
  await expect(thresholdLine).toHaveText(await caption.innerText());
  // 양품만으로 정한 모델은 기본으로 검증될 때까지 보류이고, 검증된 것처럼 보이지 않는다
  await page.goto('/p/sample-anomaly/result?fake=fast&record=anomaly-good-only&role=manager');
  const box = evidence(page);
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(box.getByRole('link', { name: '검사 결과 확인' })).toHaveClass(/primary/);
  await expect(page.locator('.usebar .btn.primary')).toHaveCount(0);
  await expect(page.locator('.usebar')).toContainText('불량 검증 없음');
  await expect(box).toContainText('현장 확인만으로는 저장 평가 기준을 충족할 수 없습니다.');
  await expect(box).not.toContainText('하나도 놓치지 않으면 자동 합격이 열립니다');
  // 담당자가 불량 검증 없이 합격하도록 바꾸면 한 낱말(불량 검증 없음)로 보이고 주 행동은 불량 사진 추가다
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await box.getByRole('link', { name: /자동 합격 기준/ }).click();
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await card.getByRole('radio', { name: /불량 검증 없음/ }).check({ force: true });
  await card.getByRole('button', { name: '저장', exact: true }).click();
  await expect(card).toContainText('저장했습니다: 양품만으로 학습한 모델의 시작.');
  await page.getByRole('link', { name: '결과 확인으로 이동' }).click();
  await expect(box.getByText('불량 검증 없음 · 합격 허용', { exact: true })).toBeVisible();
  await expect(box).toContainText('담당자가 불량 검증 없이 합격하도록 정해');
  await expect(box.getByText('허용', { exact: true })).toHaveCount(0);
  await expect(page.locator('.usebar')).toContainText(
    '불량 검증 없음: 이 모델이 불량을 얼마나 놓치는지는 확인하지 않았습니다',
  );
  await expect(page.locator('.usebar .btn.primary')).toHaveCount(0);
});

test('만들기의 중지는 접수(중지하는 중) 뒤 서버 확인이 와야 중지됨이 되고, 빠른 분류 기록을 보인다', async ({
  page,
}) => {
  await page.goto('/');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await page.getByRole('button', { name: '학습 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지하는 중');
  await expect(page.locator('.lead')).toContainText('중지를 접수했습니다');
  await expect(page.getByRole('button', { name: '중지하는 중…' })).toBeDisabled();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다', {
    timeout: 10_000,
  });
  await expect(page.locator('.lead')).toContainText('장치 반납을 확인했습니다');

  // 오늘의 목록에 샘플 표지가 붙는다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await expect(
    page.locator('.recent-row').first().getByText('샘플', { exact: true }),
  ).toBeVisible();
});

test('기본 학습은 빠른 분류로 기록되고 걸린 시간을 보이며, 이어 학습할 수 없는 모델은 고르는 목록에서 빠진다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.locator('.result-sample')).toBeVisible({ timeout: 20_000 });
  await expect(evidence(page).getByText('보류', { exact: true })).toBeVisible();
  // 주소를 새로 열면 가짜 서버가 비워지므로 화면 안에서 고급 → 모델 목록으로 간다
  await page.getByRole('button', { name: '고급', exact: true }).click();
  await page.getByRole('link', { name: '모델 목록과 비교' }).click();
  await expect(page.getByText(/학습에 걸린 시간 12\.4초/).first()).toBeVisible();
  // 모델 목록은 운영 → 모델에 있다. 화면 안에서 고급 학습으로 돌아간다.
  await page.goBack();
  await page.getByRole('link', { name: '설정해서 학습' }).click();
  await page.locator('summary', { hasText: '이어 학습' }).click();
  await expect(
    page.getByText('지금까지 만든 모델은 이어 학습을 지원하지 않습니다.', { exact: false }),
  ).toBeVisible();
});

test('허용과 해제를 마친 뒤 다시 허용하려면 확인 문구와 사유를 새로 입력해야 한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager#pass-targets');
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  const open = card.getByRole('button', { name: /먼저 허용/ });
  await open.click();
  const dialog = page.getByRole('alertdialog');
  const phrase = dialog.getByLabel(/그대로 입력하십시오/);
  const reason = dialog.getByLabel('자동 합격 예외 허용 사유');
  await reason.fill('시험 자료를 비교했습니다.');
  await phrase.fill('자동 합격 허용');
  await dialog.getByRole('button', { name: '허용', exact: true }).click();
  await expect(dialog).toBeHidden();
  await card.getByRole('button', { name: '허용 해제' }).click();
  await open.click();
  await expect(phrase).toHaveValue('');
  await expect(reason).toHaveValue('');
  await phrase.press('Enter');
  await expect(phrase).toHaveAttribute('aria-invalid', 'true');
  await phrase.fill('자동 합격 허용');
  await phrase.press('Enter');
  await expect(dialog.getByRole('alert')).toContainText('사유를 입력하십시오');
  await reason.fill('보류 중인 초안');
  await page.keyboard.press('Escape');
  await open.click();
  await expect(phrase).toHaveValue('');
  await expect(reason).toHaveValue('');
  await expect(dialog.getByRole('alert')).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(open).toBeFocused();
});
