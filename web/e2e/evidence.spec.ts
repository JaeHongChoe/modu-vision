import { expect, test, type Page } from '@playwright/test';

// 자동 합격(결과 확인), 놓친 불량 비율 목표·먼저 허용(프로젝트 설정), 보류 한 줄과 재검 순서, 두 단계 멈춤, 샘플 표지. 가짜 어댑터 위에서 돈다.
// 가짜 양품/불량 결과: 검증 불량 7장 중 1장 놓침(보류). ?record=auto-pass-open 이면 60장 모두 막음(허용).

const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });
const LOCKED = '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';
const noPromise = async (page: Page) => {
  // `칸을 누르면 그 사진이 열립니다.`는 사진을 여는 말이다. 자동 합격이 언제 열리는지 말하는 문장만 찾는다
  for (const words of [
    '더 확인하고',
    '남은 조건',
    '예상 시점',
    '허용 후',
    '이후 버전',
    '다음 버전',
    /(자동 합격|합격 후보)[^.]*(열립니다|열 수 있습니다)/,
    /때까지 (자동 합격|합격 후보)|전까지 자동 합격|자동 합격을 위해/,
  ])
    await expect(page.locator('#main')).not.toContainText(words);
};
/** MV_CAPTURE_DIR가 있으면 화면을 그 폴더에 남긴다 (저장소 밖) */
const capture = async (page: Page, name: string) => {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir) await page.screenshot({ path: `${dir}/locked-${name}.png` });
};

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

test('보류: 접힌 카드는 표시 하나이고, 까닭과 숫자와 순위는 근거 보기 안에만 있다 (자동 합격을 여는 서버)', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast,opened');
  const box = evidence(page);
  await expect(box).toBeVisible();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  // 접힌 카드는 표시 하나와 근거 보기뿐이다. 채운 단추는 맨 위 카드에만 있다
  await expect(box.getByRole('progressbar')).toHaveCount(0);
  await expect(box.locator('.btn')).toHaveCount(0);
  expect((await box.boundingBox())?.height ?? 999).toBeLessThan(90);
  await expect(page.locator('#main .btn.primary')).toHaveCount(1);
  // 같은 수는 한 번만 쓴다: 놓친 수는 문장에, 불량 전체와 그 놓친 수는 바로 아래 근거 한 줄에 있다
  await expect(page.locator('.usebar')).toContainText('불량 1장을 놓쳤습니다.');
  const summary = page.getByTestId('stored-summary');
  await expect(summary).toBeVisible();
  await expect(summary).toHaveText('시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출');
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText(
    '현장에서 확인한 결과만으로는 놓친 불량이 목표 범위 안에 있다고 판단할 수 없어 자동 합격을 보류합니다.',
  );
  await expect(box).toContainText(
    '불량 부품 120개를 더 확인하고 하나도 놓치지 않으면 자동 합격이 열립니다',
  );
  await expect(box.getByRole('progressbar')).toHaveAttribute(
    'aria-label',
    '자동 합격에 필요한 불량 부품 127개 중 7개 확인',
  );
  // 근거 부족 보류는 다시 학습이 아니라 현장에서 확인한 검사 결과로 풀린다
  await expect(box.getByRole('link', { name: '검사 결과 확인', exact: true })).toHaveAttribute(
    'href',
    /\/operate\/inspect$/,
  );
  await expect(box.getByRole('link', { name: '불량 사진 추가' })).toHaveCount(0);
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

for (const [name, query, checked] of [
  ['열린 적이 없는 프로젝트', 'fake=fast', '부품 7개 (6개 막음 · 1개 놓침)'],
  [
    '업그레이드 전에 자동 합격이 있던 프로젝트',
    'fake=fast,closed&record=auto-pass-open',
    '부품 97개 (모두 막음)',
  ],
] as const)
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const)
    test(`자동 합격을 열지 않는 버전: ${name}의 결과와 기준은 여는 조건을 말하지 않는다 (${width})`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height });
      await page.goto(`/p/recent-screw/result?${query}`);
      const box = evidence(page);
      await expect(box.getByText('보류', { exact: true })).toBeVisible();
      await expect(box).toContainText(LOCKED);
      await capture(page, `result-${query.length}-${width}`);
      await box.getByRole('button', { name: /근거 보기/ }).click();
      // 확인한 불량과 놓친 불량의 수는 잠긴 뒤에도 남는다
      await expect(box.locator('.evidence-details')).toContainText('따로 확인한 불량' + checked);
      await expect(box.getByRole('progressbar')).toHaveCount(0);
      await noPromise(page);
      await box.scrollIntoViewIfNeeded();
      await capture(page, `evidence-${query.length}-${width}`);
      await page.goto(`/p/recent-screw/settings?${query}&role=manager#pass-targets`);
      const card = page.getByRole('region', { name: '자동 합격 기준' });
      await expect(card).toContainText(LOCKED);
      await expect(card.getByLabel('놓친 불량 비율 목표 (%)')).toBeVisible();
      await expect(card.locator('.hint')).toHaveCount(0);
      await expect(card.locator('p.small')).toHaveCount(2);
      await noPromise(page);
      await capture(page, `criteria-${query.length}-${width}`);
      await page.goto(`/p/recent-screw/operate?${query}`);
      // 서버가 합격 기준을 보내지 않은 현황에는 기준 카드가 없다: 잠금 문장은 상태 카드의 자동 합격 칸에 한 번만 있고,
      // 그 칸에는 근거로 가는 길 하나뿐이다. 기준 카드의 문장은 e2e-http의 region과 operation-reentry가 본다.
      await expect(page.getByText(LOCKED)).toHaveCount(1);
      const held = page
        .getByRole('region', { name: '상태', exact: true })
        .locator('dt:text-is("자동 합격") + dd');
      await expect(held).toContainText(LOCKED);
      await expect(held.getByRole('link')).toHaveText(['근거 보기']);
      await expect(held).not.toContainText(/\d+장 이상|\d+[개장]|오분류/);
      await noPromise(page);
      await capture(page, `overview-${query.length}-${width}`);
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

test('근거가 모자란 보류는 어떤 담당자 허용으로도 풀 수 없고, 결과와 설정이 같은 이유와 풀리는 길을 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast,opened&role=manager');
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
  // 불량을 놓칠 위험이 목표 이내라고 확인되지 않은 결과는 담당자가 풀 수 없다. 어디에도 허용 단추가 없다.
  await expect(card.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await expect(card).toContainText(
    '불량을 놓칠 위험이 목표 이내라고 확인되지 않은 모델은 담당자가 먼저 허용할 수 없습니다',
  );
  await page.locator('.page-over').getByRole('link', { name: '결과 확인' }).click();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
});

test('담당자가 놓친 불량 비율 목표를 바꾸면 허용 여부와 필요한 불량 수만 다시 판단한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast,opened&role=manager#pass-evidence');
  await evidence(page)
    .getByRole('link', { name: /자동 합격 기준/ })
    .click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(card).toBeVisible();
  const field = card.getByLabel('놓친 불량 비율 목표 (%)');
  await expect(field).toHaveValue('5');
  // 칸 아래의 회색 글은 고칠 값이 있을 때만 나온다. 항목의 뜻은 설명서에 있다.
  await expect(card.locator('.hint')).toHaveCount(0);
  await expect(card.getByLabel('확인으로 보낼 양품 비율 (%)')).toHaveCount(0);
  await field.fill('0.19');
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  await expect(card).toContainText('0.1% 단위로 입력하십시오.');
  await expect(card.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await field.fill('60');
  await expect(card.getByText('0.1 이상 5 이하로 입력하십시오.')).toBeVisible();
  await expect(card.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await field.fill('3');
  await card.getByRole('button', { name: '저장', exact: true }).click();
  await expect(card.getByText('저장했습니다: 놓친 불량 비율 목표.')).toBeVisible();
  await expect(card.getByText('지금 목표 3%')).toBeVisible();
  // 같은 근거, 새 목표: 상한은 그대로이고 필요한 불량 수만 달라진다
  await page.getByRole('link', { name: '결과 확인으로 이동' }).click();
  const box = evidence(page);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText(
    '불량 부품 207개를 더 확인하고 하나도 놓치지 않으면 자동 합격이 열립니다',
  );
  await expect(box).toContainText('60.6% 이하라고만 말할 수 있습니다 (목표 3% 이하)');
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
});

test('보류 중에는 폴더 검사도 합격 후보를 재검으로 보내고, 검사 결과·한 장씩 확인·오늘이 한 줄로 말한다. 목록은 불량 가능성을 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  // 서버처럼 합격이 없다 (모두 재검 또는 불합격)
  await expect(page.locator('.run-counts > div').first()).toContainText('0');
  await expect(page.locator('.held-note')).toContainText('자동 합격 보류');
  // 재검의 몫을 말한다: 전부가 보류 때문이 아니면 ‘가운데’, 전부이면 ‘모두’
  await expect(page.locator('.held-note')).toContainText(
    /재검 [0-9,]+장(은 모두| 가운데 [0-9,]+장은) 자동 합격 보류로 보낸 합격 후보입니다/,
  );
  // 순서를 만든 값이 열로 보인다
  await expect(page.locator('table.run-table thead')).toContainText('확인 우선순위');
  // 점수가 없는 사진(처리 실패)이 먼저이고 사람이 꼭 본다고 말한다. 그다음은 불량 가능성 높음부터
  await expect(page.locator('table.run-table tbody tr').first()).toContainText('점수 없음');
  await expect(page.locator('table.run-table tbody')).toContainText('높음');
  await page
    .getByRole('button', { name: /확인 시작/ })
    .first()
    .click();
  await expect(page.locator('.review .order-note')).toContainText('확인 대기 순서');
  await expect(page.locator('.review .order-note')).toContainText('표본과 점수 없는 사진부터');
  await expect(page.locator('.review .order-note')).toContainText('불량 가능성이 높은 순서');
  await expect(page.locator('.review .order-note')).not.toContainText('보류하는 동안');
  await expect(page.locator('.review .held-note')).toBeVisible();
  await expect(page.locator('.review-side .suspicion')).toContainText('확인 우선순위');
  // 한 장씩 확인에서는 집계 카드를 두지 않는다
  await expect(page.locator('.run-counts')).toHaveCount(0);
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.locator('#home-review')).toHaveText('재검 확인');
  // 보류는 줄마다 되풀이하지 않고 목록 위에 한 번 적는다
  await expect(page.locator('.queue-row', { hasText: '자동 합격 보류' })).toHaveCount(0);
  const held = page.locator('.queue-held');
  await expect(held).toHaveCount(1);
  await expect(held).toContainText('자동 합격 보류');
  await held.getByRole('link', { name: /근거 보기/ }).click();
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
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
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
  // 시험 표의 기준은 사진별 결과와 함께 접혀 있다. 근거 보기 안의 수치가 펼치기 전에 중복 노출되지 않아야 한다.
  const caption = page.locator('.verdict-hero .cm caption');
  await expect(caption).toHaveText(/^시험 사진, 기준 \d/);
  const thresholdLine = evidence(page).getByText(/^시험 사진, 기준 \d/);
  await expect(thresholdLine).toHaveCount(0);
  await evidence(page)
    .getByRole('button', { name: /근거 보기/ })
    .click();
  await expect(thresholdLine).toBeVisible();
  await page.locator('summary', { hasText: '사진별 판정과 판정 기준' }).click();
  await expect(caption).toBeVisible();
  await expect(thresholdLine).toHaveText(await caption.innerText());
  // 양품만으로 정한 모델은 기본으로 검증될 때까지 보류이고, 검증된 것처럼 보이지 않는다
  const box = evidence(page);
  const unchecked = '평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.';
  await page.goto('/p/sample-anomaly/result?fake=fast&record=anomaly-good-only&role=manager');
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(box).toContainText(LOCKED);
  await expect(page.locator('.usebar')).toContainText(unchecked);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await noPromise(page);
  // 현장 확인으로 가는 길과 그것만으로는 모자란다는 말은 자동 합격을 여는 서버에만 있다
  await page.goto(
    '/p/sample-anomaly/result?fake=fast,opened&record=anomaly-good-only&role=manager',
  );
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(page.locator('#main .btn.primary')).toHaveCount(1);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box.getByRole('link', { name: '검사 결과 확인' })).toBeVisible();
  await expect(page.locator('.usebar')).toContainText(unchecked);
  await expect(box).toContainText('현장 확인만으로는 저장 평가 기준을 충족할 수 없습니다.');
  await expect(box).not.toContainText('하나도 놓치지 않으면 자동 합격이 열립니다');
  // 이상 영역에는 담당자 예외가 없다: 설정에 불량 검증 없이 합격하는 시작 방식이 없다
  await box.getByRole('link', { name: /자동 합격 기준/ }).click();
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(card.getByRole('radio', { name: /불량 검증 없음/ })).toHaveCount(0);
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

  // 오늘의 목록에 샘플 표지가 붙는다. 운영 중인 프로젝트가 먼저라 맨 윗줄은 아니다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await expect(page.locator('.recent-row').getByText('샘플', { exact: true })).toBeVisible();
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
  // 걸린 시간은 그 모델의 학습 기록 안에 있다
  await page.getByRole('button', { name: '평가·설정 보기', exact: true }).first().click();
  await expect(page.getByText(/학습에 걸린 시간 12\.4초/).first()).toBeVisible();
  // 모델 목록은 운영 → 모델에 있다. 화면 안에서 고급 학습으로 돌아간다.
  await page.goBack();
  await page.getByRole('link', { name: '설정해서 학습' }).click();
  await page.locator('summary', { hasText: '이어 학습' }).click();
  await expect(
    page.getByText('지금까지 만든 모델은 이어 학습을 지원하지 않습니다.', { exact: false }),
  ).toBeVisible();
});
