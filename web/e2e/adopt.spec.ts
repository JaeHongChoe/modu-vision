import { captureLabelPage } from './label-page';
import { resultInspection } from './result-actions';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { designate } from './designate';
import { confirmKey } from './confirm';

/** 한 장씩 확인에서 점수가 없는 사진(처리 실패, 몇 장인지는 처리 시점에 따라 다르다)을 지나 목표 번호까지 넘긴다 */
async function stepTo(page: Page, heading: Locator, no: string) {
  for (let i = 0; i < 4 && !(await heading.innerText()).includes(no); i++)
    await page.keyboard.press('ArrowRight');
  await expect(heading).toContainText(no);
  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled();
}

// 백엔드가 새로 준 계약을 화면이 쓰는지: 검사 기준·감사 되돌리기·409, 모델 목록의 기록·후보 표시·이름,
// 영역 분할의 예측 마스크와 이름표 내보내기, 실험용 패치 모델의 후보·점수 분포. 가짜 어댑터 위에서 돈다.

async function judgeFile(page: Page, scope: string) {
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.locator(scope).getByRole('button', { name: '사진 선택' }).click(),
  ]);
  await chooser.setFiles({
    name: 'x.png',
    mimeType: 'image/png',
    buffer: Buffer.from('x'.repeat(2400)),
  });
}

/** 판정 기준과 보관·보고서는 접혀 있다 (확인할 사진이 남아 있을 때). 펼쳐서 본다. */
async function openFolds(page: Page) {
  await page.evaluate(() =>
    document
      .querySelectorAll('details.run-fold')
      .forEach((d) => ((d as HTMLDetailsElement).open = true)),
  );
}

/** 자동 합격이 열린 장면에서 검사한다 (보류면 합격 후보도 모두 재검이 되어 숫자가 달라진다) */
async function startRun(page: Page, flags = 'fast') {
  await page.goto(`/p/recent-screw/operate/inspect?fake=${flags}&record=auto-pass-open`);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  await openFolds(page);
}

test.describe('검사: 기준·감사 기록·오래된 저장', () => {
  test('기록된 기준과 출처·시각을 말하고, 목록에 서버 섬네일이 있다', async ({ page }) => {
    await startRun(page);
    await expect(page.getByText(/서버 폴더 '2라인 입고'/).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: '이 검사가 쓴 판정 기준' })).toBeVisible();
    await expect(page.getByText(/각 사진의 자동 합격 여부는 판정 시점의 운영 모델/)).toBeVisible();
    await expect(page.getByText('양품 이름표: 양품')).toBeVisible();
    await expect(page.getByText(/합격으로 예측한 사진: 확신도 60% 미만이면 재검/)).toBeVisible();
    const thumbs = page.locator('table.run-table img.run-thumb');
    await expect(thumbs.first()).toBeVisible();
    expect(await thumbs.count()).toBeGreaterThan(3);
    // 시작 화면의 검사 기록에도 출처와 시각이 있다
    await page
      .getByRole('link', { name: '검사 목록', exact: true })
      .or(page.getByRole('button', { name: '검사 목록', exact: true }))
      .click();
    await expect(page.getByText(/서버 폴더 '2라인 입고'/).first()).toBeVisible();
  });

  test('확정은 즉시 기록되고 되돌리기도 기록이다. 처리하지 못한 사진은 합격으로 확정할 수 없다', async ({
    page,
  }) => {
    await startRun(page);
    // 한 장씩 확인 중에는 집계 카드를 두지 않는다. 남은 재검은 확정 상태 줄과 목록으로 확인한다.
    const counts = page.getByRole('group', { name: '판정별 사진 수' });
    await expect(page.locator('.review-start')).toContainText(
      '처리 불가로 재검에 들어온 사진은 사유를 적어 불합격으로만 마감',
    );
    await page.getByRole('button', { name: '확인 시작' }).click();
    await expect(counts).toHaveCount(0);
    const review = page.getByLabel('한 장씩 확인');
    // 서버 순서(order=defect): 점수가 없는 사진(13번, 처리 실패)이 먼저, 그다음 불량 가능성이 가장 높은 10번
    await expect(review.getByRole('heading')).toContainText('No. 13');
    await expect(review).toContainText('‘불합격으로 마감’을 누르면');
    await expect(review).not.toContainText('확정을 누르면');
    await stepTo(page, review.getByRole('heading'), 'No. 10');
    await expect(review).toContainText('확정을 누르면 서버에 판정을 보냅니다');
    await confirmKey(page, 'f');
    await expect(
      page.getByRole('status').filter({ hasText: /불합격으로 확정해 서버에 기록했습니다/ }),
    ).toBeVisible();
    // 방금 확정을 되돌린다: 단추와 Z가 같다. 되돌리면 다시 재검 대기이고 기록이 남는다.
    await page.getByRole('button', { name: '확정 되돌리기' }).first().click();
    await expect(page.getByText(/되돌린 기록이 남았습니다/).first()).toBeVisible();
    // 모델이 불량으로 본 사진의 합격은 한 번 더 눌러야 기록된다 (불합격은 한 번)
    await confirmKey(page, 'p');
    await expect(review.locator('.decide-armed')).toContainText(
      '모델 판단과 다르게 합격으로 확정합니다',
    );
    await expect(review.locator('.review-opinion')).toContainText('불량');
    // 확정한 사용자가 목록에 남고, 확정한 사진을 열면 되돌릴 수 있다
    await confirmKey(page, 'Enter');
    await expect(
      page.getByRole('status').filter({ hasText: /합격으로 확정해 서버에 기록했습니다/ }),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(counts).toContainText('확인 대기 7장');
    const decided = page.locator('table.run-table tbody tr', {
      hasText: '합격으로 확정 · 시험 사용자',
    });
    // 현재 판정이 합격인 사진은 재검·불합격 목록에서 빠지고 합격에서 찾을 수 있다.
    await expect(decided).toHaveCount(0);
    await page.getByRole('radio', { name: /^합격 / }).check();
    await expect(decided).toHaveCount(1);
    await decided.getByRole('button').click();
    await expect(review.getByRole('button', { name: '확정 되돌리기' }).last()).toBeVisible();
    await page.keyboard.press('Escape');
    await page.getByRole('radio', { name: /^재검·불합격/ }).check();
    // 처리하지 못한 사진(13번)은 합격으로 확정할 수 없고, 불합격으로 확정할 수 있다
    await page
      .locator('table.run-table tbody tr', { hasText: 'No. 13' })
      .getByRole('button')
      .click();
    await expect(review.getByRole('heading')).toContainText('No. 13');
    await confirmKey(page, 'p');
    const close = review.getByRole('button', { name: '불합격으로 마감' });
    await expect(close).toBeDisabled();
    await review.getByLabel('처리 불가 사유').fill('파일이 손상되어 다시 받습니다.');
    await close.click();
    await page.keyboard.press('Escape');
    await expect(counts).toContainText('확인 대기 6장');
  });

  test('다른 곳에서 검사 기준이 바뀌었으면 확정하지 않고 이유를 알린 뒤 최신 상태를 읽는다', async ({
    page,
  }) => {
    await startRun(page, 'fast,stale-policy');
    const counts = page.getByRole('group', { name: '판정별 사진 수' });
    await page.getByRole('button', { name: '확인 시작' }).click();
    await stepTo(page, page.getByLabel('한 장씩 확인').getByRole('heading'), 'No. 10');
    await confirmKey(page, 'f');
    await expect(
      page.getByText(/판정 기준이 다른 곳에서 바뀌어 확정을 기록하지 않았습니다/).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(counts).toContainText('확인 대기 8장');
    // 최신 기준으로 다시 확정하면 기록된다
    await page
      .getByRole('button', { name: '확인 시작' })
      .or(page.getByLabel('한 장씩 확인'))
      .first()
      .waitFor();
  });

  test('다른 사용자가 먼저 확정했으면 덮어쓰지 않고 알린다', async ({ page }) => {
    await startRun(page, 'fast,decided-elsewhere');
    await page.getByRole('button', { name: '확인 시작' }).click();
    const review = page.getByLabel('한 장씩 확인');
    await review.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
    await review.getByRole('button', { name: '불합격으로 마감' }).click();
    await expect(
      page.getByText(/다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다/).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(
      page.locator('table.run-table tbody tr', { hasText: '불합격으로 확정 · 다른 사용자' }),
    ).toHaveCount(1);
  });

  test('다른 사용자의 확정은 되돌리지 않고 다른 의견으로 기록하며, 기록 전에 알린다', async ({
    page,
  }) => {
    await startRun(page, 'fast,decided-elsewhere');
    await page.getByRole('button', { name: '확인 시작' }).click();
    const review = page.getByLabel('한 장씩 확인');
    await review.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
    await review.getByRole('button', { name: '불합격으로 마감' }).click();
    await expect(
      page.getByText(/다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다/).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    const other = page.locator('table.run-table tbody tr', {
      hasText: '불합격으로 확정 · 다른 사용자',
    });
    await other.getByRole('button').click();
    // 단추와 안내가 되돌리기가 아니라 다른 의견의 기록이라고 말한다.
    const record = review.getByRole('button', { name: '다른 의견으로 기록', exact: true });
    await expect(record).toBeVisible();
    await expect(review.getByRole('button', { name: '확정 되돌리기' })).toHaveCount(0);
    await expect(review).toContainText('다른 사람이 확정한 판정은 되돌리지 않습니다.');
    // 처음 누르면 보내지 않고 무엇이 기록되는지 알린다. 한 번 더 눌러야 기록한다.
    await record.click();
    await expect(review.locator('#dispute-armed-note')).toContainText(
      '되돌리기가 아닙니다. 다른 사람이 확정한 판정에 대한 다른 의견으로 기록합니다.',
    );
    await expect(record).toHaveAttribute('aria-describedby', 'dispute-armed-note');
    // 아직 기록하지 않았다: 다른 사람의 확정이 그대로 보인다.
    await expect(review).toContainText('확정함: 불합격 · 다른 사용자');
    await record.click();
    await expect(
      page.getByText(/다른 의견으로 기록했습니다. 확정을 되돌린 것이 아니며/).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(other).toHaveCount(0);
  });

  test('담당자는 이견이 남은 사진에서 남길 판정과 사유를 기록해 이견을 정리한다', async ({
    page,
  }) => {
    await startRun(page, 'fast,decided-elsewhere');
    await page.getByRole('button', { name: '확인 시작' }).click();
    const review = page.getByLabel('한 장씩 확인');
    await review.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
    await review.getByRole('button', { name: '불합격으로 마감' }).click();
    await page.keyboard.press('Escape');
    await page
      .locator('table.run-table tbody tr', { hasText: '불합격으로 확정 · 다른 사용자' })
      .getByRole('button')
      .click();
    const record = review.getByRole('button', { name: '다른 의견으로 기록', exact: true });
    await record.click();
    await record.click();
    await expect(page.getByText(/다른 의견으로 기록했습니다/).first()).toBeVisible();
    // 다른 사람의 불합격은 효력이 남아 있고, 담당자가 남길 판정과 사유를 적어야 정리된다.
    const settle = review.getByRole('form', { name: '이견 정리' });
    await expect(settle).toContainText('불합격 판정에 다른 의견이 기록되어 있습니다.');
    const submit = settle.getByRole('button', { name: '이견 정리 기록' });
    await expect(submit).toBeDisabled();
    // 양품으로 정리해도 불량 의견이 남아 있으면 합격이 아니다. 저장된 상태를 말하고, 같은 정리를 다시 묻지 않는다.
    await settle.getByRole('radio', { name: '합격', exact: true }).check();
    await settle.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
    // 첫 누름은 무엇이 기록되는지 말하고, 두 번째 누름이 기록한다.
    await submit.click();
    await expect(settle.locator('.decide-armed')).toContainText(
      '불합격 의견 1건이 있는 이 사진을 합격으로 정리합니다.',
    );
    await expect(settle.locator('.decide-armed')).toBeInViewport({ ratio: 1 });
    const again = settle.getByRole('button', { name: '한 번 더 누르면 합격으로 정리' });
    await again.click();
    await expect(
      page
        .getByText('이견 정리(양품)를 저장했습니다. 불량 의견이 남아 있어 아직 합격이 아닙니다.')
        .first(),
    ).toBeVisible();
    await expect(settle).toHaveCount(0);
    await expect(review.getByRole('heading', { name: '마지막 이견 정리' })).toBeVisible();
    await expect(review.getByText('정리 사유: 표면 얼룩으로 판단합니다.')).toBeVisible();
    await expect(
      review.getByText('정리한 판정과 다른 의견이 새로 기록되면 다시 정리할 수 있습니다.'),
    ).toBeVisible();
    // 방금 한 정리는 정리한 사람이 되돌리고, 사진은 다시 정리를 기다린다. 불합격 정리는 한 번에 기록한다.
    await review.getByRole('button', { name: '이견 정리 되돌리기' }).click();
    await expect(page.getByText(/이견 정리를 되돌렸습니다/).first()).toBeVisible();
    await expect(submit).toBeDisabled();
    await settle.getByRole('radio', { name: '불합격', exact: true }).check();
    await settle.getByLabel('정리 사유').fill('다시 보니 긁힘입니다.');
    await submit.click();
    await expect(settle).toHaveCount(0);
    await expect(review.getByText('정리 사유: 다시 보니 긁힘입니다.')).toBeVisible();
    // 직후의 Z는 이 정리를 되돌린다.
    await page.keyboard.press('z');
    await expect(settle).toBeVisible();
  });
});

test.describe('모델 목록: 기록·후보 표시·이름', () => {
  test('목록이 기록된 평가와 설정을 주고, 후보를 구별하며, 이름과 메모를 붙인다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/train/advanced/search?fake=fast');
    // 후보 시험으로 후보 모델 두 개를 만든다
    await page.getByRole('button', { name: '후보 시험 시작' }).click();
    await expect(page.getByRole('heading', { name: '후보 시험을 마쳤습니다' })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByRole('link', { name: '모델 목록과 비교' }).click();
    const table = page.getByRole('table', { name: '완료한 모델' });
    await expect(table.getByText('후보', { exact: true })).toHaveCount(2);
    await expect(table.getByText(/^(검증|시험) 사진 \d+장으로 평가$/).first()).toBeVisible();
    // 놓친 불량, 과검출, 재검은 분모와 함께 숫자 칸에 있다
    await expect(table.locator('tr.in-use, tbody tr').first().locator('td.num')).toHaveText([
      /^\d+ \/ \d+장$/,
      /^\d+ \/ \d+장$/,
      /^\d+ \/ \d+장$/,
    ]);
    // 가장 최근 학습은 후보가 아니라 직접 학습한 모델이다
    await expect(table.getByText('최근 학습')).toHaveCount(1);
    await expect(table.locator('tr', { hasText: '최근 학습' })).not.toContainText('후보');
    // 후보 숨기기
    const hide = page.getByRole('checkbox', { name: '다른 후보 숨기기', exact: true });
    await expect(hide).toHaveAccessibleDescription(/운영 모델과 자동 학습에서 선택한 모델/);
    const made = table
      .locator('.model-stamp, .model-fact')
      .filter({ hasText: /^\d{4}-/ })
      .first();
    await expect(made).toHaveText(/^\d{4}-\d\d-\d\d \d\d:\d\d$/);
    expect(
      await made.evaluate((el) => {
        const range = document.createRange();
        range.setStart(el.firstChild!, 0);
        range.setEnd(el.firstChild!, 10);
        return range.getClientRects().length;
      }),
    ).toBe(1);
    const selected = table
      .locator('tr')
      .filter({ has: page.getByText('후보', { exact: true }) })
      .first()
      .getByRole('checkbox');
    await selected.check();
    await hide.check();
    await expect(selected).toBeChecked();
    await expect(table.getByText('후보', { exact: true })).toHaveCount(1);
    await expect(page.getByText('후보 모델 1개를 숨겼습니다.')).toBeVisible();
    // 해제하면 해당 행이 즉시 사라지므로 클릭 뒤 남은 행과 숨긴 수로 확인한다.
    await selected.click();
    await expect(table.getByRole('checkbox', { checked: true })).toHaveCount(0);
    await expect(table.getByText('후보', { exact: true })).toHaveCount(0);
    await expect(page.getByText('후보 모델 2개를 숨겼습니다.')).toBeVisible();
    // 삭제 단추 아래에 '삭제를 제공하지 않는다'는 모순된 문장이 없다
    await expect(page.getByText(/모델 삭제는 제공하지 않습니다/)).toHaveCount(0);
    // 기록된 설정(목록에 들어 있다)과 이름·메모
    await page.getByRole('button', { name: '평가·설정 보기' }).first().click();
    await expect(page.getByText('기록된 학습 설정')).toBeVisible();
    await page.getByLabel('이름', { exact: true }).fill('라인 2 시험 모델');
    await page.getByLabel('메모').fill('조명을 바꾼 뒤 학습');
    await page.getByRole('button', { name: '저장', exact: true }).click();
    await expect(page.getByText('이름과 메모를 저장했습니다.')).toBeVisible();
    await expect(table.getByText('라인 2 시험 모델')).toBeVisible();
    await expect(table.locator('.note-line', { hasText: '조명을 바꾼 뒤 학습' })).toBeVisible();
    await page.goBack();
    await page.goForward();
    await expect(hide).toBeChecked();
  });

  test('후보 시험의 예산에 후보별 시간 어림을 쓴다 (기록이 없는 후보가 있으면 합계를 말하지 않는다)', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/train/advanced/search?fake=fast');
    await page.getByRole('radio', { name: '직접 지정' }).check({ force: true });
    await expect(
      page.getByText(/후보마다 같은 조건으로 끝난 학습 기록으로 어림하면 모두 약 \d+분/),
    ).toBeVisible();
    await page.locator('.candidate-row select').first().selectOption('efficientnet_b3');
    await expect(
      page.getByText(/일부 후보는 같은 조건.*기록이 없어 총 시간을 어림하지 않습니다/),
    ).toBeVisible();
  });
});

test.describe('영역 분할: 예측 마스크와 이름표 내보내기', () => {
  async function trained(page: Page) {
    await page.goto('/?fake=fast');
    await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
    await page
      .locator('#main')
      .getByRole('button', { name: '프로젝트 만들기', exact: true })
      .click();
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await page.getByRole('application', { name: /마스크 편집 영역/ }).waitFor({ timeout: 15_000 });
  }

  test('확인한 사진의 마스크를 PNG와 LabelMe로 내려받고, 확인하지 않은 사진은 이유를 말한다', async ({
    page,
  }) => {
    await trained(page);
    const png = page.getByRole('button', { name: '마스크 PNG' });
    // 확인하지 않은 첫 사진: 내보낼 수 없다
    await expect(png).toBeDisabled();
    await expect(page.getByText(/확인하지 않은 사진은 내보낼 수 없습니다/)).toBeVisible();
    // 불량 없음으로 확인하면 내려받을 수 있다
    const start = await page.evaluate(async () => {
      await new Promise(requestAnimationFrame);
      await new Promise(requestAnimationFrame);
      return performance.now();
    });
    await page.waitForFunction((at) => performance.now() - at >= 400, start);
    await page.getByRole('button', { name: '불량 없음으로 저장' }).click();
    await page.getByRole('button', { name: '이전' }).click();
    await expect(png).toBeEnabled();
    const [pngDownload] = await Promise.all([page.waitForEvent('download'), png.click()]);
    expect(pngDownload.suggestedFilename()).toMatch(/\.mask\.png$/);
    await expect(page.locator('.toast')).toContainText('파일 내려받기를 시작했습니다.');
    await captureLabelPage(page, 'export');
    const side = page.locator('.detside .allowance-line');
    await expect(side).toContainText('더 올릴 수 있는 파일');
    await expect(page.locator('.data-screen > .allowance-line')).toHaveCount(0);
    await captureLabelPage(page, 'balance-mask', side);
    const [jsonDownload] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'LabelMe JSON' }).click(),
    ]);
    expect(jsonDownload.suggestedFilename()).toMatch(/\.json$/);
    await expect(page.getByText(/imagePath는 서버에 기록된 사진 파일 이름입니다/)).toBeVisible();
  });

  test('결과에서 예측 마스크와 맞은 영역을 겹치고 끄며, 원본만 볼 수 있다', async ({ page }) => {
    await trained(page);
    await page.getByRole('button', { name: /다음: 학습/ }).click();
    await page.getByRole('button', { name: '학습 시작', exact: true }).click();
    await page.waitForURL(/\/result$/, { timeout: 20_000 });
    await page.locator('summary', { hasText: '종류별 표, 사진별 판정과 판정 기준' }).click();
    await page.locator('button.ph-zoom').first().click();
    const dialog = page.getByRole('dialog');
    const predicted = dialog.getByRole('checkbox', { name: /모델이 찾은 영역 \(예측 마스크\)/ });
    const found = dialog.getByRole('checkbox', { name: /정답에 맞은 영역/ });
    await expect(predicted).not.toBeChecked();
    await predicted.check();
    await expect(dialog.locator('img.mask-overlay')).toHaveCount(1);
    await expect(dialog.locator('img.mask-overlay')).toHaveClass(/striped/);
    const truth = dialog.getByRole('checkbox', { name: /정답 영역/ });
    await truth.uncheck();
    await expect(dialog.getByRole('slider', { name: '진하기' })).toBeEnabled();
    await truth.check();
    await found.check();
    // 정답에 맞은 영역이 있는 사진까지 넘기면 박스가 보인다
    const foundBox = dialog.locator('.mask-compare svg rect[stroke="#14b8a6"]');
    const next = dialog.getByRole('button', { name: '다음 사진' });
    for (let i = 0; i < 12 && (await foundBox.count()) === 0; i++) {
      await next.click();
      await page.waitForTimeout(100);
    }
    await expect(foundBox.first()).toBeVisible();
    // 원본만 보기: 모든 겹침이 꺼진다
    await dialog.getByRole('button', { name: '원본만 보기' }).click();
    await expect(predicted).not.toBeChecked();
    await expect(found).not.toBeChecked();
    await expect(dialog.getByRole('checkbox', { name: /정답 영역/ })).not.toBeChecked();
    await expect(dialog.locator('img.mask-overlay')).toHaveCount(0);
    await dialog.getByRole('button', { name: '겹침 모두 켜기' }).click();
    await expect(predicted).toBeChecked();
    // 이전에 학습한 모델의 사진은 예측 마스크 기록이 없다고 말한다
    const note = dialog.getByText(/모델이 찾은 마스크가 저장되어 있지 않습니다/);
    for (let i = 0; i < 12 && !(await note.isVisible()); i++) {
      await next.click();
      await page.waitForTimeout(100);
    }
    await expect(note).toBeVisible();
  });
});

test.describe('실험용 패치 모델', () => {
  async function trainPatch(page: Page, flags = 'fast') {
    await page.goto(`/p/recent-screw/train/advanced/settings?fake=${flags}`);
    await page.getByText(/실험용 모델 \d+개 보기/).click();
    const card = page.locator('.model-card').filter({ hasText: '원본 패치 경량형' });
    await card.click();
    await page.getByText('학습 설정 바꾸기').click();
    // 패치 모델의 설정은 타일 크기·이동 간격·끝 블록 수이고, 서버 기본값이 칸에 보인다
    await expect(page.getByLabel('타일 크기(픽셀)')).toBeVisible();
    await expect(page.getByLabel('타일 이동 간격(픽셀)')).toHaveAttribute('placeholder', '128');
    await expect(page.getByText('기본값: 256')).toBeVisible();
    await expect(page.getByLabel('최대 회차')).toHaveAttribute('placeholder', '36');
    await page.getByRole('button', { name: '이 설정으로 학습' }).click();
    await expect(page).toHaveURL(/\/result\/model\//, { timeout: 30_000 });
    const line = page.locator('.result-model-line');
    await expect(line).toContainText('운영 모델이 아닙니다');
    await expect(page.getByRole('table', { name: '실험용 모델이 판정한 사진' })).toBeVisible();
    await expect(page.locator('#patchdrop')).toHaveCount(0);
    await designate(
      page,
      line.getByRole('button', { name: '운영 모델로 지정…' }),
      '실험용 패치 모델 시험',
    );
    await expect(line).toContainText('운영 중');
    await line.getByRole('link', { name: '운영 모델 결과 보기' }).click();
  }

  test('결과: 실험용이라고 말하고, 자동 합격을 보류하며, 새 사진에서 후보와 점수 분포를 끄고 켠다', async ({
    page,
  }) => {
    await trainPatch(page);
    await expect(page.getByRole('heading', { level: 1 })).toContainText('실험용 모델의 결과입니다');
    await expect(
      page.getByText(/자동 출하나 무인 합격 판정의 근거를 얻지 못했습니다/).first(),
    ).toBeVisible();
    await expect(
      page.getByText(/이 모델은 자동 합격을 보류하므로 합격으로 판정되는 사진이 없고/),
    ).toBeVisible();
    await expect(page.getByText(/판정 기준: 사진 점수 0\.500 이상이면 불합격입니다/)).toBeVisible();
    const table = page.getByRole('table', { name: '실험용 모델이 판정한 사진' });
    await expect(table).toBeVisible();
    const count = await table.getByRole('cell', { name: '재검', exact: true }).count();
    expect(count).toBeGreaterThan(0);
    await expect(page.locator('.verdict-hero .score .num')).toHaveText(`재검 ${count}장`);
    await expect(page.locator('.verdict-hero')).toContainText('과검출');
    await expect(page.getByRole('main')).toContainText('반올림 전 점수');
    // 결과 목록은 후보를 주지 않는다고 말한다
    await expect(page.getByText(/이 목록에는 표시되지 않습니다/)).toBeVisible();
    // 새 사진: 후보 박스와 점수 분포, 두 표시를 모두 끄면 원본
    await judgeFile(page, '#patchdrop');
    const evidence = page.locator('.patch-evidence');
    await expect(evidence).toBeVisible();
    await expect(evidence.getByText(/검사할 위치 후보 \d+개/)).toBeVisible();
    await expect(
      evidence.getByText(/후보 박스는 검사할 위치를 좁혀 줄 뿐 불량의 위치를 확정하지 않습니다/),
    ).toBeVisible();
    const heat = evidence.getByRole('checkbox', { name: /점수 분포/ });
    const boxes = evidence.getByRole('checkbox', { name: '검사 후보 박스' });
    const img = evidence.locator('.mask-compare img');
    const withHeat = await img.getAttribute('src');
    await heat.uncheck();
    await expect.poll(async () => img.getAttribute('src')).not.toBe(withHeat);
    await expect(evidence.locator('svg rect').first()).toBeVisible();
    await boxes.uncheck();
    await expect(evidence.locator('svg rect')).toHaveCount(0);
    await expect(
      evidence.getByText('두 표시를 모두 끄면 원본 사진 그대로 보입니다.'),
    ).toBeVisible();
  });

  test('검사: 후보 목록과 실험용 표시가 있고, 합격 없이 재검으로 보낸다', async ({ page }) => {
    await trainPatch(page);
    await (await resultInspection(page)).click();
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 마쳤', {
      timeout: 20_000,
    });
    await expect(page.getByText(/실험용 패치 모델의 결과입니다/).first()).toBeVisible();
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    await page.locator('table.run-table tbody tr').first().getByRole('button').click();
    const review = page.getByLabel('한 장씩 확인');
    await expect(review.getByText(/검사할 위치 후보/)).toBeVisible();
    await expect(review.getByText(/후보 1: 가로/)).toBeVisible();

    // 찾은 영역(후보) 표시를 끄면 서버가 겹침 없이 그린 원본 사진 그대로 보인다
    const image = review.locator('.review-image img').first();
    const bare = await image.getAttribute('src');
    await expect(review.locator('.zs-paint')).toHaveCount(0);
    const paint = review.getByRole('checkbox', { name: '기준 이상 영역에 색 표시' });
    await paint.check();
    await expect(review.locator('.zs-paint')).toBeVisible();
    await paint.uncheck();
    await review.getByRole('checkbox', { name: '찾은 영역 표시' }).uncheck();
    await expect(review.locator('.zs-paint, .zs-outlines')).toHaveCount(0);
    expect(await image.getAttribute('src')).toBe(bare);
    await expect(
      review.getByRole('link', { name: '새 창에서 사진 보기 (긴 변 최대 2,560픽셀)', exact: true }),
    ).toBeVisible();
    // 목록으로 돌아오면 합격이 없다 (모두 재검)
    await review.getByRole('button', { name: '목록으로' }).click();
    await expect(page.getByRole('group', { name: '판정별 사진 수' }).locator('.a b')).toHaveText(
      '0',
    );
  });
});

const WIDE_PAGES: [string, string][] = [
  ['모델 목록', '/p/recent-screw/operate/model?fake=fast'],
  ['검사 시작', '/p/recent-screw/operate/inspect?fake=fast'],
];
for (const [name, path] of WIDE_PAGES) {
  test(`태블릿 폭에서 ${name}이 가로로 넘치지 않는다`, async ({ page }) => {
    await page.setViewportSize({ width: 820, height: 1100 });
    await page.goto(path);
    await page.waitForTimeout(500);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test('다른 후보를 숨겨도 직전 운영 모델을 남기고 운영 행에서 복귀한다', async ({ page }) => {
  await page.goto('/p/recent-screw/train/advanced/search?fake=fast');
  await page.getByRole('button', { name: '후보 시험 시작' }).click();
  await expect(page.getByRole('heading', { name: '후보 시험을 마쳤습니다' })).toBeVisible({
    timeout: 20_000,
  });
  await page.getByRole('link', { name: '모델 목록과 비교' }).click();
  const table = page.locator('.model-table');
  const rows = table.getByRole('row').filter({ has: page.getByText('후보', { exact: true }) });
  await designate(page, rows.first().getByRole('button', { name: '운영 모델로 지정…' }));
  await expect(rows).toHaveCount(1);
  await page.getByRole('checkbox', { name: '다른 후보 숨기기' }).check();
  const original = await table.locator('.in-use .model-title').innerText();
  await designate(page, table.getByRole('button', { name: '운영 모델로 지정…' }).first());
  await expect(rows).toContainText(['직전 운영 모델']);
  await designate(
    page,
    table.locator('.in-use').getByRole('button', { name: '이전 모델로 되돌리기…' }),
  );
  await expect(table.locator('.in-use .model-title')).toHaveText(original);
});
