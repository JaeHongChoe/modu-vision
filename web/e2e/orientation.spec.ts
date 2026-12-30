import { expect, test, type Locator, type Page } from '@playwright/test';

/**
 * 이전 버전에서 방향 정보가 있는 사진을 그대로 읽은 모델 (가짜 어댑터의 record 장면).
 * turned-learned: 학습 사진만. 평가 수치는 검사 성능이지만 이 모델의 자동 합격은 보류한다.
 * turned-photos: 평가 사진만. 수치를 지금의 성능으로 보이지 않는다. turned-checking: 서버가 아직 확인하고 있다.
 */
const HOLD =
  '학습 사진 12장을 검사와 다른 방향으로 학습한 모델입니다. 평가 수치와 관계없이 이 모델의 자동 합격은 보류되며 합격 후보는 사람이 확인합니다. 다시 학습하십시오.';
const LEARNED =
  '이 모델은 학습 사진 중 12장의 방향 정보가 반영되지 않은 상태로 학습되었습니다. 검사에서는 방향을 바로잡은 사진을 봅니다. 다시 학습하십시오. 이 모델의 자동 합격은 보류됩니다.';

/** 창의 접힌 곳(다른 주의 사항, 자세히)을 모두 연다 */
async function openAll(dialog: Locator) {
  const folds = dialog.locator('summary');
  expect(await folds.count()).toBeGreaterThan(0);
  for (const fold of await folds.all()) await fold.click();
}

async function openDesignation(page: Page, record: string) {
  await page.goto(`/p/recent-screw/operate/model?fake=fast&record=${record}`);
  await page
    .getByRole('button', { name: /운영 모델로 지정/ })
    .first()
    .click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByLabel(/지정 사유/)).toBeVisible();
  return dialog;
}

test('지정 창: 학습 사진의 방향으로 인한 보류를 단추보다 먼저 알리고 기준 미충족이라고 하지 않는다', async ({
  page,
}) => {
  const dialog = await openDesignation(page, 'turned-learned');
  const reason = dialog.getByTestId('designation-learned');
  await expect(reason).toHaveText(HOLD);
  const button = dialog.getByRole('button', { name: '운영 모델로 지정', exact: true });
  expect((await reason.boundingBox())!.y).toBeLessThan((await button.boundingBox())!.y);
  await expect(reason).toBeInViewport({ ratio: 1 });
  await openAll(dialog);
  // 자동 합격을 열지 않는 버전에서는 지정 후의 상태를 한 줄로 말한다
  await expect(dialog.getByTestId('designation-pass-after')).toContainText('보류');
  await expect(dialog).not.toContainText('기준 미충족');
});

test('지정 창: 확인이 끝나지 않은 모델은 다시 평가가 아니라 확인 중이라고 알린다', async ({
  page,
}) => {
  const dialog = await openDesignation(page, 'turned-checking');
  await expect(dialog).toContainText('방향 확인 중');
  await expect(dialog).toContainText('확인은 자동으로 진행');
  await expect(dialog).not.toContainText('다시 평가');
  await openAll(dialog);
  await expect(dialog).not.toContainText(
    /평가 사진의 불량을 놓치지 않았습니다|평가에서 놓친 불량이 없습니다/,
  );
});

test('보기 전용 결과: 학습 사진만 돌아간 모델은 문장과 수치를 함께 보이고 단추는 없다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=viewer&record=turned-learned');
  const notice = page.getByTestId('evaluation-orientation');
  await expect(notice.getByRole('paragraph')).toHaveText([
    LEARNED.replace('다시 학습하십시오.', '담당자가 다시 학습해야 합니다.'),
  ]);
  await expect(notice.getByRole('button')).toHaveCount(0);
  // 놓친 불량은 누르지 않아도 보이고, 나머지 수치는 한 접힘에 있다
  await expect(page.locator('[data-figure="miss"]')).toBeInViewport();
  await expect(page.getByTestId('stored-summary')).toContainText(/불량 \d+장 중 \d+장 놓침/);
  await page.locator('.result-figures > summary').click();
  await expect(page.locator('#main .facts li').first()).toBeVisible();
});

test('보기 전용 결과: 평가 사진이 돌아간 모델은 수치도 다시 평가 단추도 보이지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=viewer');
  await expect(page.locator('[data-figure="miss"]')).toBeVisible();
  await expect(page.getByTestId('stored-summary')).toBeVisible();
  await page.locator('.result-figures > summary').click();
  await expect(page.locator('#main .lead')).toBeVisible();
  await page.goto('/p/recent-screw/result?fake=fast&role=viewer&record=turned-photos');
  const notice = page.getByTestId('evaluation-orientation');
  await expect(notice).toContainText('이 평가의 수치는 검사 성능을 나타내지 않습니다.');
  await expect(notice.getByRole('button')).toHaveCount(0);
  await expect(page.locator('[data-figure="miss"]')).toHaveCount(0);
  await expect(page.getByTestId('stored-summary')).toHaveCount(0);
  await expect(page.locator('#main .lead')).toHaveCount(0);
  await expect(page.locator('#main .facts li')).toHaveCount(0);
});

test('모델 목록: 검사 성능이 아닌 평가의 수치는 장수만 남기고 이유를 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=turned-photos');
  const main = page.locator('#main');
  await expect(main.getByText(/다시 평가 필요/).first()).toBeVisible();
  await expect(main.locator('.model-table .miss')).toHaveCount(0);
  await main.getByRole('button', { name: '평가·설정 보기' }).first().click();
  await expect(main.locator('.recorded')).toBeVisible();
  await expect(
    main.locator('.metric-line').filter({ hasText: /(놓친 불량|정답|오분류) \d/ }),
  ).toHaveCount(0);
});

for (const [scene, said] of [
  ['turned-checking', '방향 확인 중'],
  ['turned-learned', '다시 학습하십시오'],
  ['turned-photos', '다시 평가 필요'],
] as const) {
  test(`결과 확인에서 방향 때문에 보류한 모델은 현장 확인만으로 합격이 열린다고 하지 않는다 · ${scene}`, async ({
    page,
  }) => {
    await page.goto(`/p/recent-screw/result?fake=fast&record=${scene}`);
    const evidence = page.locator('.pass-evidence').first();
    await expect(page.getByTestId('evaluation-orientation')).toBeVisible();
    if (scene !== 'turned-learned')
      await expect(page.getByTestId('threshold-preview')).toContainText(said);
    await expect(evidence).not.toContainText('자동 합격이 열립니다');
    await expect(evidence.getByTestId('pass-progress-line')).toHaveCount(0);
    await evidence.getByRole('button', { name: /근거 보기/ }).click();
    await expect(evidence.getByTestId('routing-forecast')).toBeVisible();
    await expect(evidence).toContainText(said);
    await expect(evidence.locator('.routing-missing')).toHaveCount(0);
    await expect(evidence.getByTestId('pass-progress')).toHaveCount(0);
  });
}

test('평가 사진이나 확정한 이름표가 달라지면 결과와 목록은 이전 수치를 보류한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=changed-inputs');
  await expect(page.getByTestId('evaluation-orientation')).toContainText(
    '이전 평가 수치는 현재 검사 성능을 나타내지 않습니다.',
  );
  const history = page.getByTestId('previous-evaluation');
  await expect(history).toContainText(/이전 평가 기록.*2026.*현재 검사 성능 아님/);
  await expect(page.getByTestId('threshold-preview')).toContainText(
    '학습 당시 사진과 이름표로 계산한 수치입니다.',
  );
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=changed-inputs');
  await expect(page.locator('#main').getByText('다시 평가 필요').first()).toBeVisible();
  await page.getByRole('button', { name: '평가·설정 보기' }).first().click();
  await expect(page.locator('.recorded')).toBeVisible();
  await expect(
    page.locator('#main .metric-line').filter({ hasText: /(놓친 불량|정답|오분류) \d/ }),
  ).toHaveCount(0);
});

test('평가 도중 모델을 교체하면 수치 대신 저장하지 않은 이유를 알린다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=evaluation-files-changed');
  await expect(
    page.getByText(/평가 중 모델 파일이 바뀌어 결과를 저장하지 않았습니다/),
  ).toBeVisible();
  await expect(page.locator('#main .facts li')).toHaveCount(0);
});

test('모델 목록은 방향 확인 중에도 이전 평가에서 놓친 불량을 알린다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=turned-checking');
  await page.getByRole('button', { name: '평가·설정 보기' }).first().click();
  const lines = page.locator('#main .metric-line');
  await expect(lines.filter({ hasText: '방향 확인 중' }).first()).toBeVisible();
  const earlier = lines.filter({ hasText: '이전 평가 · 시험 4장 · 놓친 불량 2장' }).first();
  await expect(earlier).toBeVisible();
  if (process.env.MV_SHOTS) {
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await earlier.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${process.env.MV_SHOTS}/earlier-${width}.png` });
    }
  }
});
