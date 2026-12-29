import { expect, test, type Locator, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

/** 한 장씩 확인에서 점수가 없는 사진(처리 실패, 몇 장인지는 처리 시점에 따라 다르다)을 지나 목표 번호까지 넘긴다 */
async function stepTo(page: Page, heading: Locator, no: string) {
  for (let i = 0; i < 4 && !(await heading.innerText()).includes(no); i++)
    await page.keyboard.press('ArrowRight');
  await expect(heading).toContainText(no);
}

// 확인과 결과 읽기를 안전하고 일정하게: 한 장씩 확인의 단추 고정·초점·되돌리기, 판정의 모양,
// 검사 실행 화면의 순서, 결과 화면의 현장 적용 줄, 도우미 승인 카드와 시트. 가짜 어댑터 위에서 돈다.

/** 샘플로 시작해 학습을 마친 결과 화면까지 (시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출) */
async function sampleResult(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.getByText('모든 사진에 이름표가 있습니다.')).toBeVisible();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
  );
}

/** 자동 합격이 열린 장면에서 검사한다 (보류면 합격 후보도 모두 재검이 되어 숫자가 달라진다) */
async function startRun(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
}

async function startReview(page: Page) {
  await startRun(page);
  await page.getByRole('button', { name: '확인 시작' }).click();
  // 서버 순서(order=defect): 점수가 없는 사진(처리 실패 13·26번)이 먼저, 그다음 불량 가능성이 가장 높은 10번
  const heading = page.getByLabel('한 장씩 확인').getByRole('heading');
  await expect(heading).toContainText('No. 13');
  await stepTo(page, heading, 'No. 10');
  await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
}

test.describe('한 장씩 확인', () => {
  test('화면에 맞는 사진을 볼 때 빈 여백으로 스크롤해 사진 번호와 남은 수가 사라지지 않는다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await startReview(page);
    await expect(
      page.locator('.review-opinion').getByText('100%여도 틀릴 수 있습니다.'),
    ).toBeInViewport({ ratio: 1 });
    // 키는 단축키 창에만 있다: 옆 칸에 같은 말의 접기를 두지 않는다
    await expect(page.getByText('확인 단축키 보기')).toHaveCount(0);
    await page.keyboard.press('?');
    const keys = page.getByRole('dialog');
    await expect(keys).toContainText('합격으로 확정 (모델이 양품으로 본 사진은 한 번');
    await expect(keys).toContainText('불합격으로 확정');
    await expect(keys).toContainText('방금 확정한 것 되돌리기');
    await page.keyboard.press('Escape');
    // 사진이 창 높이의 60% 이상을 쓴다
    const photo = (await page.locator('.review .zs-viewport').boundingBox())!;
    expect(photo.height).toBeGreaterThanOrEqual(0.6 * 768);
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollHeight - innerHeight))
      .toBeLessThanOrEqual(1);
    await page.mouse.move(12, 320);
    await page.mouse.wheel(0, 500);
    await expect(page.getByLabel('한 장씩 확인').getByRole('heading')).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('button', { name: '목록으로' })).toBeInViewport({ ratio: 1 });
  });

  test('확정 단추는 확정 전후에 제자리에 있고, 단추로 확정해도 초점이 검토 영역에 남는다', async ({
    page,
  }) => {
    await startReview(page);
    const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
    const fail = page.getByRole('button', { name: '불합격으로 확정' });
    const before = await pass.boundingBox();
    expect(before).not.toBeNull();
    // 합격과 불합격은 같은 크기(46 px)의 단추이고 단축키가 함께 보인다
    const failBox = await fail.boundingBox();
    expect(before?.height).toBeGreaterThanOrEqual(46);
    expect(failBox?.height).toBe(before?.height);
    await expect(pass).toContainText('P');
    await expect(fail).toContainText('F');

    // 모델이 불량으로 본 사진: 첫 누름은 확인을 묻고 단추는 제자리에 있다, 두 번째 누름이 기록한다
    await pass.click();
    await expect(page.locator('.decide-armed')).toBeVisible();
    expect((await pass.boundingBox())?.y).toBe(before?.y);
    await pass.click();
    await expect(page.locator('.review-last')).toContainText(
      '합격으로 확정해 서버에 기록했습니다.',
    );
    const after = await page
      .getByRole('button', { name: '합격으로 확정', exact: true })
      .boundingBox();
    expect(after?.y).toBe(before?.y);
    expect(after?.x).toBe(before?.x);
    const undo = page.getByRole('button', { name: '확정 되돌리기', exact: true });
    await expect(undo.locator('kbd')).toHaveText('Z');
    // 단추가 꺼져도 초점은 body가 아니라 검토 영역의 사진에 있다 (화살표·확대 키를 바로 받는다)
    await expect(page.getByLabel('한 장씩 확인').locator('.zs-viewport')).toBeFocused();
    // 키 안내는 다음 확정도 같은 자리에서 받는다
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText(
      '불합격으로 확정해 서버에 기록했습니다.',
    );
    const again = await page
      .getByRole('button', { name: '합격으로 확정', exact: true })
      .boundingBox();
    expect(again?.y).toBe(before?.y);
    // 방금 확정 줄의 높이는 비어 있을 때와 같다
  });

  test('확정한 사진은 꺼진 단추와 누가·언제를 보이고, Ctrl+Z로도 되돌린다', async ({ page }) => {
    await startReview(page);
    await confirmKey(page, 'p');
    await confirmKey(page, 'Enter');
    await expect(page.locator('.review-last')).toContainText('합격으로 확정해');
    // 확정한 사진으로 돌아가면 단추는 숨지 않고 꺼진다
    // (확정한 재검은 목록 뒤쪽으로 옮겨 가므로 확정 문장이 나올 때까지 넘긴다)
    const status = page.locator('.decide-status');
    const heading = page.getByLabel('한 장씩 확인').getByRole('heading');
    for (let i = 0; i < 12 && !/확정함/.test(await status.innerText()); i++) {
      const was = await heading.innerText();
      await page.keyboard.press('ArrowRight');
      await expect(heading).not.toHaveText(was);
    }
    await expect(status).toContainText('확정함: 합격');
    await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeDisabled();
    await expect(page.getByRole('button', { name: '불합격으로 확정' })).toBeDisabled();
    await expect(page.locator('.decide-status')).toContainText(/^확정함: 합격 · .+ · \d{2}:\d{2}/);
    // Ctrl+Z (Z만이 아니라) 도 받는다
    const restoredNumber = await heading.locator('.mono').innerText();
    await page.keyboard.press('Control+z');
    await expect(
      page.getByText(`${restoredNumber} · 확정을 되돌렸습니다.`, { exact: false }),
    ).toBeVisible();
    await expect(
      page.getByText(/확정을 되돌렸습니다\. 이 사진은 다시 재검 대기이며/).first(),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText(`${restoredNumber} · 불합격으로 확정`);
    expect(await page.locator('.toast').count()).toBe(0);
  });

  test('누르고 있는 키는 한 장만 확정하고, 저장 표시와 목록의 판정 칸이 사람의 확정을 보인다', async ({
    page,
  }) => {
    await startReview(page);
    const review = page.getByLabel('한 장씩 확인');
    const heading = review.getByRole('heading');
    const no = (await heading.innerText()).match(/No\. \d+/)?.[0] ?? '';
    // 재검으로 온 이유는 파일 이름 바로 아래에, 모델 판단은 확정 단추 위에 있다
    await expect(review.locator('.review-top > .name + .review-why')).toContainText(
      '재검으로 온 이유',
    );
    await expect(review.locator('.review-opinion')).toContainText('모델 판단');
    const left = await review.locator('.review-remaining').innerText();
    // 키를 누르고 있어 반복 입력이 와도 한 장만 확정한다
    await page.keyboard.down('f');
    await page.keyboard.down('f');
    await page.keyboard.down('f');
    await page.keyboard.up('f');
    await expect(page.locator('.review-last')).toContainText(
      '불합격으로 확정해 서버에 기록했습니다.',
    );
    await expect(review.locator('.review-remaining')).not.toHaveText(left);
    await page.keyboard.press('Escape');
    const decided = page.locator('table.run-table tbody tr', { hasText: '불합격으로 확정 ·' });
    await expect(decided).toHaveCount(1);
    await expect(decided).toContainText(no);
    // 판정 칸은 사람의 확정이고, 자동 판정은 상태 칸에 따로 있다
    await expect(decided.locator('td').nth(2)).toHaveText('불합격');
    await expect(decided).toContainText('자동 판정 재검');
    // 확정한 사진을 다시 열면 저장 표시가 분명하다
    await decided.getByRole('button').click();
    await expect(review.locator('.saved-mark')).toHaveText('저장됨');
  });

  test('불합격 단추를 두 번 누른 한 동작으로 다음 사진까지 확정하지 않는다', async ({ page }) => {
    await startReview(page);
    const review = page.getByLabel('한 장씩 확인');
    const no = await review.getByRole('heading').locator('.mono').innerText();
    const button = review.getByRole('button', { name: '불합격으로 확정' });
    await button.dblclick({ delay: 60 });
    await expect(button).toBeEnabled();
    await expect(review.locator('.review-last')).toContainText(`${no} · 불합격으로 확정`);
    await page.keyboard.press('Escape');
    const decided = page.locator('table.run-table tbody tr', { hasText: '불합격으로 확정 ·' });
    await expect(decided).toHaveCount(1);
    await expect(decided).toContainText(no);
  });

  test('820 폭에서도 확정 단추가 스크롤 없이 보인다', async ({ page }) => {
    await page.setViewportSize({ width: 820, height: 900 });
    await startReview(page);
    const box = await page
      .getByRole('button', { name: '합격으로 확정', exact: true })
      .boundingBox();
    expect(box).not.toBeNull();
    expect((box?.y ?? 0) + (box?.height ?? 0)).toBeLessThanOrEqual(900);
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
  });

  test('알림은 오른쪽 아래에 떠서 위쪽 숫자를 가리지 않는다', async ({ page }) => {
    await startReview(page);
    // 확정은 '방금 확정' 줄이 말하므로 알림을 띄우지 않는다. 되돌리기는 알림으로 알린다.
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText('확정해 서버에 기록했습니다.');
    await expect(page.locator('.toast')).toHaveCount(0);
    await page.keyboard.press('z');
    const toast = page.locator('.toast').first();
    await expect(toast).toBeVisible();
    const box = await toast.boundingBox();
    const view = page.viewportSize();
    expect((box?.y ?? 0) > (view?.height ?? 0) / 2).toBe(true);
    expect((box?.x ?? 0) > (view?.width ?? 0) / 2).toBe(true);
  });
});

test.describe('검사 실행 화면', () => {
  test('요약과 확인 시작이 먼저, 목록, 접힌 판정 기준, 접힌 보관·보고서 순서다', async ({
    page,
  }) => {
    await startRun(page);
    // 이름은 시작한 날짜와 시각이다 (잘린 번호가 아니다)
    await expect(page.getByText(/\d{4}-\d{2}-\d{2} \d{2}:\d{2} 검사/).first()).toBeVisible();
    const order = await page.evaluate(() => {
      const top = (sel: string) => document.querySelector(sel)?.getBoundingClientRect().top ?? -1;
      return [
        top('.run-counts'),
        top('.review-start'),
        top('table.run-table'),
        top('details.run-fold:nth-of-type(1)'),
        top('details.run-fold:nth-of-type(2)'),
      ];
    });
    expect(order.every((y) => y >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    await expect(page.locator('.review-start')).toContainText('재검 8장');
    // 판정 기준과 보관·보고서는 접혀 있다
    const folds = page.locator('details.run-fold');
    await expect(folds).toHaveCount(2);
    await expect(folds.nth(0)).not.toHaveAttribute('open', '');
    await expect(folds.nth(1)).not.toHaveAttribute('open', '');
    await expect(page.getByRole('heading', { name: '이 검사가 쓴 판정 기준' })).toBeHidden();
    await folds.nth(0).locator('summary').click();
    // 모델은 표시 이름과 학습 시각으로 말하고, 잘린 작업 번호를 쓰지 않는다
    const policy = folds.nth(0);
    await expect(policy).toContainText(/모델 .+ · .+에 학습/);
    await expect(policy).not.toContainText(/job_/);
    await folds.nth(1).locator('summary').click();
    await expect(page.getByRole('link', { name: '결과 파일(CSV) 내려받기' })).toBeVisible();
  });

  test('요약 카드는 색과 함께 모양(✓ ✕ !)으로 판정을 말한다', async ({ page }) => {
    await startRun(page);
    const tiles = page.locator('.run-counts > div');
    await expect(tiles.nth(0).locator('svg.shape-ok')).toBeVisible();
    await expect(tiles.nth(1).locator('svg.shape-bad')).toBeVisible();
    await expect(tiles.nth(2).locator('svg.shape-recheck')).toBeVisible();
  });
});

test.describe('결과 화면', () => {
  test('자동 합격 보류면 권하는 일은 자동 합격 블록의 검사 결과 확인 하나이고, 나머지 작업은 한 접힘에 있다', async ({
    page,
  }) => {
    await sampleResult(page);
    const bar = page.locator('.usebar');
    await expect(bar.getByRole('status').first()).toContainText(/운영 모델|지정 전에 확인/);
    await expect(bar.getByRole('status').first()).toContainText(/놓친 불량|운영 모델/);
    await bar.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
    // 화면 전체에 주 단추는 하나다
    await expect(page.locator('#main .btn.primary')).toHaveCount(1);
    await expect(
      page.getByRole('region', { name: '자동 합격' }).getByRole('link', { name: '검사 결과 확인' }),
    ).toHaveClass(/primary/);
    await expect(bar.getByRole('button', { name: '폴더 검사 시작' })).not.toHaveClass(/primary/);
    // 지정 전이고 놓친 불량이 있으면 모델 개선이 지정보다 먼저 보인다. 주 단추는 여전히 위 블록 하나다
    const row = bar.locator('.model-note > .row').getByRole('button');
    await expect(row).toHaveText(['사진 추가 후 다시 학습', '운영 모델로 지정…']);
    await expect(row.first()).not.toHaveClass(/primary/);
    // 보고서·검사 영향 확인은 접힘 안. 모델 패키지는 운영 → 모델에 있다
    const fold = bar.locator('details.other-actions');
    await expect(fold).not.toHaveAttribute('open', '');
    await expect(bar.getByRole('button', { name: '검사 영향 확인' })).toBeHidden();
    await fold.locator('summary').click();
    await expect(bar.getByRole('button', { name: '모델 패키지' })).toHaveCount(0);
    await expect(bar.getByRole('button', { name: '검사 영향 확인' })).toBeVisible();
    await expect(bar.getByRole('button', { name: /보고서/ }).first()).toBeVisible();
  });

  test('자동 합격이 열려 있고 놓친 불량이 없으면 주 단추는 폴더 검사 하나다', async ({ page }) => {
    await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
    const bar = page.locator('.usebar');
    await expect(page.locator('#main .btn.primary')).toHaveCount(1);
    await expect(bar.getByRole('button', { name: '폴더 검사 시작' })).toHaveClass(/primary/);
  });

  test('놓친 불량의 조치는 확인 요청 하나이고, 이유와 함께 보인다', async ({ page }) => {
    await sampleResult(page);
    const first = page.locator('article.wrong').first();
    await expect(first.locator('.why').first()).not.toBeEmpty();
    await expect(first.locator('.acts').getByRole('button')).toHaveText(['이름표 확인 요청']);
    await expect(first.getByRole('button', { name: /크게 보기/ })).toBeVisible();
  });

  test('정답·오판정은 색 없이도 칸마다 글자로 말한다 (혼동 행렬)', async ({ page }) => {
    await sampleResult(page);
    const cm = page.locator('table.cm');
    await expect(cm.locator('td.hit .cm-tag').first()).toHaveText('정답');
    await expect(cm.locator('td.miss .cm-tag').first()).toHaveText('오판정');
    const gaps = await cm
      .locator('td .cm-tag')
      .evaluateAll((tags) =>
        tags.map((tag) => parseFloat(getComputedStyle(tag).marginInlineStart)),
      );
    expect(Math.min(...gaps)).toBeGreaterThanOrEqual(4);
  });

  test('회전 박스 검출 결과의 왼쪽 열은 한 묶음이라 단일 사진 판정이 아래로 밀리지 않는다', async ({
    page,
  }) => {
    await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast');
    // 회전 박스 모델은 실험용이라 접혀 있다
    await page
      .locator('#main')
      .getByText(/실험용 모델 \d+개 보기/)
      .click();
    await page
      .locator('#main')
      .getByRole('radio', { name: /회전 박스 검출/ })
      .check({ force: true });
    await page.locator('#main').getByRole('button', { name: '이 설정으로 학습' }).click();
    await expect(page).toHaveURL(/\/result$/, { timeout: 40_000 });
    await expect(page.locator('.s4-grid')).toBeVisible();
    expect(await page.locator('.s4-grid > *').count()).toBe(2);
    const cards = await page.evaluate(() => {
      const [a, b] = [...document.querySelectorAll('.s4-grid > *')].map((e) =>
        e.getBoundingClientRect(),
      );
      return { aTop: a?.top ?? 0, bTop: b?.top ?? 0 };
    });
    expect(Math.abs(cards.aTop - cards.bTop)).toBeLessThan(2);
  });
});

test.describe('도우미 패널', () => {
  async function openToggle(page: Page) {
    const toggle = page.locator('.assistant-toggle');
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
    return page.locator('[data-assistant-panel]');
  }
  async function openPanel(page: Page, project: string) {
    await page.goto(`/p/${project}/data?fake=fast&assistant=approval`);
    return openToggle(page);
  }

  test('처음에는 한 줄 안내와 접힌 자세히, 첨부는 클립 단추 뒤에 있다', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/?fake=fast&assistant=approval');
    const panel = await openToggle(page);
    await expect(panel).toContainText(
      '요청을 적으면 도우미가 대신 진행합니다. 자료나 설정을 바꾸는 작업은 건마다 승인을 받습니다.',
    );
    const more = panel.locator('details.ap-more');
    await expect(more).not.toHaveAttribute('open', '');
    await expect(panel.getByText(/하는 일은 모두 아래에 표시되며/)).toBeHidden();
    await more.locator('summary').click();
    await expect(panel.getByText(/하는 일은 모두 아래에 표시되며/)).toBeVisible();
    await expect(more).toContainText('사진이나 프로젝트를 삭제하는 작업');
    await expect(more).toContainText('학습을 시작하는 작업도 승인한 뒤에만 실행합니다.');
    await expect(more).toContainText('승인 카드에서 대상과 변경 내용을 확인하십시오.');
    // 첨부는 클립 단추를 눌러야 열린다
    await expect(panel.locator('.cmp-attach')).toHaveCount(0);
    const clip = panel.getByRole('button', { name: '사진 첨부' });
    await expect(clip).toHaveAttribute('aria-expanded', 'false');
    await clip.click();
    await expect(clip).toHaveAttribute('aria-expanded', 'true');
    await expect(panel.locator('.cmp-attach')).toBeVisible();
  });

  test('삭제 승인 카드는 대상 사진의 섬네일과 파일 이름을 보이고, 화면에서 보기로 선택해 준다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/?fake=fast&assistant=approval');
    await page.getByRole('button', { name: '샘플로 시작' }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
    const panel = await openToggle(page);
    await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
    await panel.getByRole('button', { name: '보내기', exact: true }).click();
    const card = panel.locator('[data-approval]');
    await expect(card).toBeVisible();
    const targets = card.locator('[data-approval-targets] li');
    await expect(targets).toHaveCount(3);
    await expect(targets.first().locator('img')).toBeVisible();
    await expect(targets.first()).toContainText(/IMG_\d+\.jpg/);
    await card.getByRole('button', { name: '화면에서 보기' }).click();
    await expect(page).toHaveURL(/\/data$/);
    await expect(page.locator('.thumb[aria-pressed="true"]')).toHaveCount(3);
    await expect(page.getByRole('region', { name: '선택한 사진' })).toContainText('3장 선택');
  });

  test('편집기가 열린 화면은 1100 px 미만에서 아래쪽 반 높이 시트로 열리고 보내기 단추가 잘리지 않는다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 820, height: 900 });
    const panel = await openPanel(page, 'recent-bracket');
    await expect(panel).toBeVisible();
    const box = await panel.boundingBox();
    expect(box?.y).toBeGreaterThanOrEqual(900 * 0.45);
    expect(box?.width).toBeGreaterThanOrEqual(800);
    expect(box?.height).toBeLessThanOrEqual(900 * 0.55);
    const send = await panel.getByRole('button', { name: '보내기', exact: true }).boundingBox();
    expect((send?.y ?? 0) + (send?.height ?? 0)).toBeLessThanOrEqual(900);
    // 막은 없다 (편집을 이어 간다)
    await expect(page.locator('.ap-scrim')).toBeHidden();
  });

  test('1180 px 미만의 일반 화면에서는 패널 뒤에 막이 있고 보내기 단추가 잘리지 않는다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 820, height: 700 });
    await page.goto('/?fake=fast&assistant=approval');
    const panel = await openToggle(page);
    await expect(page.locator('.ap-scrim')).toBeVisible();
    const send = await panel.getByRole('button', { name: '보내기', exact: true }).boundingBox();
    expect((send?.y ?? 0) + (send?.height ?? 0)).toBeLessThanOrEqual(700);
    await page.locator('.ap-scrim').click({ position: { x: 20, y: 200 } });
    await expect(panel).toHaveCount(0);
  });
});
