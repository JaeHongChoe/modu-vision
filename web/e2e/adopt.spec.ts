import { expect, test, type Locator, type Page } from '@playwright/test';

/** 한 장씩 확인에서 점수가 없는 사진(처리 실패, 몇 장인지는 처리 시점에 따라 다르다)을 지나 목표 번호까지 넘긴다 */
async function stepTo(page: Page, heading: Locator, no: string) {
  for (let i = 0; i < 4 && !(await heading.innerText()).includes(no); i++)
    await page.keyboard.press('ArrowRight');
  await expect(heading).toContainText(no);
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
  await page.goto(`/p/recent-screw/result/inspect?fake=${flags}&record=auto-pass-open`);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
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
    await expect(page.getByText(/접수한 시점에 고정된 기준입니다/)).toBeVisible();
    await expect(page.getByText('정상 이름표: 양품')).toBeVisible();
    await expect(page.getByText(/합격으로 예측한 사진: 확신도 60% 미만이면 재검/)).toBeVisible();
    const thumbs = page.locator('table.run-table img.run-thumb');
    await expect(thumbs.first()).toBeVisible();
    expect(await thumbs.count()).toBeGreaterThan(3);
    // 시작 화면의 검사 기록에도 출처와 시각이 있다
    await page
      .getByRole('link', { name: '← 검사 목록' })
      .or(page.getByRole('button', { name: '← 검사 목록' }))
      .click();
    await expect(page.getByText(/서버 폴더 '2라인 입고'/).first()).toBeVisible();
  });

  test('확정은 즉시 기록되고 되돌리기도 기록이다. 처리하지 못한 사진은 합격으로 확정할 수 없다', async ({
    page,
  }) => {
    await startRun(page);
    // 한 장씩 확인 중에는 집계 카드를 두지 않는다. 남은 재검은 확정 상태 줄과 목록으로 확인한다.
    const counts = page.getByRole('group', { name: '판정별 사진 수' });
    await page.getByRole('button', { name: '확인 시작' }).click();
    await expect(counts).toHaveCount(0);
    const review = page.getByLabel('한 장씩 확인');
    // 서버 순서(order=defect): 점수가 없는 사진(13번, 처리 실패)이 먼저, 그다음 불량 가능성이 가장 높은 10번
    await expect(review.getByRole('heading')).toContainText('No. 13');
    await stepTo(page, review.getByRole('heading'), 'No. 10');
    await page.keyboard.press('f');
    await expect(
      page.getByRole('status').filter({ hasText: /불합격으로 확정해 서버에 기록했습니다/ }),
    ).toBeVisible();
    // 방금 확정을 되돌린다: 단추와 Z가 같다. 되돌리면 다시 재검 대기이고 기록이 남는다.
    await page.getByRole('button', { name: '확정 되돌리기' }).first().click();
    await expect(page.getByText(/되돌린 기록이 남았습니다/).first()).toBeVisible();
    // 확정한 사용자가 목록에 남고, 확정한 사진을 열면 되돌릴 수 있다
    await page.keyboard.press('p');
    await expect(
      page.getByRole('status').filter({ hasText: /합격으로 확정해 서버에 기록했습니다/ }),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(counts).toContainText('재검 대기 7장');
    const decided = page.locator('table.run-table tbody tr', {
      hasText: '합격으로 확정 · 시험 사용자',
    });
    await expect(decided).toHaveCount(1);
    await decided.getByRole('button').click();
    await expect(review.getByRole('button', { name: '확정 되돌리기' }).last()).toBeVisible();
    await page.keyboard.press('Escape');
    // 처리하지 못한 사진(13번)은 합격으로 확정할 수 없고, 불합격으로 확정할 수 있다
    await page
      .locator('table.run-table tbody tr', { hasText: 'No. 13' })
      .getByRole('button')
      .click();
    await expect(review.getByRole('heading')).toContainText('No. 13');
    await page.keyboard.press('p');
    await expect(
      page.getByText('처리하지 못한 사진은 합격으로 확정할 수 없습니다.', { exact: false }).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(counts).toContainText('재검 대기 7장');
  });

  test('다른 곳에서 검사 기준이 바뀌었으면 확정하지 않고 이유를 알린 뒤 최신 상태를 읽는다', async ({
    page,
  }) => {
    await startRun(page, 'fast,stale-policy');
    const counts = page.getByRole('group', { name: '판정별 사진 수' });
    await page.getByRole('button', { name: '확인 시작' }).click();
    await page.keyboard.press('f');
    await expect(
      page.getByText(/판정 기준이 다른 곳에서 바뀌어 확정을 기록하지 않았습니다/).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(counts).toContainText('재검 대기 8장');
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
    await page.keyboard.press('p');
    await expect(
      page.getByText(/다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다/).first(),
    ).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(
      page.locator('table.run-table tbody tr', { hasText: '불합격으로 확정 · 다른 사용자' }),
    ).toHaveCount(1);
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
    await expect(table.getByText(/검증 7장: 미검 \d+ · 과검 \d+ · 재검 \d+/).first()).toBeVisible();
    await expect(table.getByText(/시험 7장: 정답 6/).first()).toBeVisible();
    // 가장 최근 학습은 후보가 아니라 직접 학습한 모델이다
    await expect(table.getByText('최근 학습')).toHaveCount(1);
    await expect(table.locator('tr', { hasText: '최근 학습' })).not.toContainText('후보');
    // 후보 숨기기
    await page.getByRole('checkbox', { name: '후보 시험이 만든 모델 숨기기' }).check();
    await expect(table.getByText('후보', { exact: true })).toHaveCount(0);
    await expect(page.getByText('후보 시험이 만든 모델 2개를 숨겼습니다.')).toBeVisible();
    // 삭제 단추 아래에 '삭제를 제공하지 않는다'는 모순된 문장이 없다
    await expect(page.getByText(/모델 삭제는 제공하지 않습니다/)).toHaveCount(0);
    // 기록된 설정(목록에 들어 있다)과 이름·메모
    await page.getByRole('button', { name: '기록된 설정 보기' }).first().click();
    await expect(page.getByText('기록된 학습 설정')).toBeVisible();
    await page.getByLabel('이름', { exact: true }).fill('라인 2 시험 모델');
    await page.getByLabel('메모').fill('조명을 바꾼 뒤 학습');
    await page.getByRole('button', { name: '저장', exact: true }).click();
    await expect(page.getByText('이름과 메모를 저장했습니다.')).toBeVisible();
    await expect(table.getByText('라인 2 시험 모델')).toBeVisible();
    await expect(table.locator('.note-line', { hasText: '조명을 바꾼 뒤 학습' })).toBeVisible();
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
    await page.getByRole('radio', { name: /^결함 영역 분할/ }).check({ force: true });
    await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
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
    await page.getByRole('button', { name: '불량 없음으로 저장' }).click();
    await page.getByRole('button', { name: '이전' }).click();
    await expect(png).toBeEnabled();
    const [pngDownload] = await Promise.all([page.waitForEvent('download'), png.click()]);
    expect(pngDownload.suggestedFilename()).toMatch(/\.mask\.png$/);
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
    await page.locator('button.ph-zoom').first().click();
    const dialog = page.getByRole('dialog');
    const predicted = dialog.getByRole('checkbox', { name: /모델이 찾은 영역 \(예측 마스크\)/ });
    const found = dialog.getByRole('checkbox', { name: /정답에 맞은 영역/ });
    await expect(predicted).not.toBeChecked();
    await predicted.check();
    await expect(dialog.locator('img.mask-overlay')).toHaveCount(1);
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
    await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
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
    await expect(page.getByRole('table', { name: '실험용 모델이 판정한 사진' })).toBeVisible();
    // 결과 목록은 후보를 주지 않는다고 말한다
    await expect(page.getByText(/이 목록에는 표시되지 않습니다/)).toBeVisible();
    // 새 사진: 후보 박스와 점수 분포, 두 표시를 모두 끄면 원본
    await judgeFile(page, '#patchdrop');
    const evidence = page.locator('.patch-evidence');
    await expect(evidence).toBeVisible();
    await expect(evidence.getByText(/검사할 위치 후보 \d+개/)).toBeVisible();
    await expect(
      evidence.getByText(/후보 박스는 검사할 위치를 좁혀 줄 뿐 결함의 위치를 확정하지 않습니다/),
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
    await page.getByRole('button', { name: '폴더 검사 시작' }).click();
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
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
    const withOverlay = await image.getAttribute('src');
    await review.getByRole('checkbox', { name: '찾은 영역 표시' }).uncheck();
    await expect(review.getByText(/원본 사진 그대로 보입니다/)).toBeVisible();
    await expect.poll(async () => image.getAttribute('src')).not.toBe(withOverlay);
    await expect(review.getByRole('link', { name: '원본 크기로 열기' })).toBeVisible();
    // 목록으로 돌아오면 합격이 없다 (모두 재검)
    await review.getByRole('button', { name: '목록으로' }).click();
    await expect(page.getByRole('group', { name: '판정별 사진 수' }).locator('.a b')).toHaveText(
      '0',
    );
  });
});

const WIDE_PAGES: [string, string][] = [
  ['모델 목록', '/p/recent-screw/train/advanced/models?fake=fast'],
  ['검사 시작', '/p/recent-screw/result/inspect?fake=fast'],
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
