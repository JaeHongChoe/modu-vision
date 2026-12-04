import { expect, test, type Locator, type Page } from '@playwright/test';

/** 한 장씩 확인에서 점수가 없는 사진(처리 실패, 몇 장인지는 처리 시점에 따라 다르다)을 지나 목표 번호까지 넘긴다 */
async function stepTo(page: Page, heading: Locator, no: string) {
  for (let i = 0; i < 4 && !(await heading.innerText()).includes(no); i++)
    await page.keyboard.press('ArrowRight');
  await expect(heading).toContainText(no);
}

// 확인과 결과 읽기를 안전하고 일정하게: 한 장씩 확인의 단추 고정·초점·되돌리기, 판정의 모양,
// 검사 실행 화면의 순서, 결과 화면의 현장 적용 줄, 도우미 승인 카드와 시트. 가짜 어댑터 위에서 돈다.

/** 샘플로 시작해 학습을 마친 결과 화면까지 (검증 사진 40장 중 38장 정답) */
async function sampleResult(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.getByText('모든 사진에 이름표가 있습니다.')).toBeVisible();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '검증 사진 40장 중 38장 정답',
  );
}

/** 자동 합격이 열린 장면에서 검사한다 (보류면 합격 후보도 모두 재검이 되어 숫자가 달라진다) */
async function startRun(page: Page) {
  await page.goto('/p/recent-screw/result/inspect?fake=fast&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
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
}

test.describe('한 장씩 확인', () => {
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

    await pass.click();
    await expect(page.locator('.review-last')).toContainText(
      '합격으로 확정해 서버에 기록했습니다.',
    );
    const after = await page
      .getByRole('button', { name: '합격으로 확정', exact: true })
      .boundingBox();
    expect(after?.y).toBe(before?.y);
    expect(after?.x).toBe(before?.x);
    // 단추가 꺼져도 초점은 body가 아니라 검토 영역에 있다
    await expect(page.getByLabel('한 장씩 확인')).toBeFocused();
    // 키 안내는 다음 확정도 같은 자리에서 받는다
    await page.keyboard.press('f');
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
    await page.keyboard.press('p');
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
    await page.keyboard.press('Control+z');
    await expect(
      page.getByText(/확정을 되돌렸습니다\. 이 사진은 다시 재검 대기이며/).first(),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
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
    await page.keyboard.press('p');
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
  test('자동 합격 보류면 권하는 일은 자동 합격 블록의 불량 사진 추가 하나이고, 나머지 작업은 한 접힘에 있다', async ({
    page,
  }) => {
    await sampleResult(page);
    const bar = page.locator('.usebar');
    await expect(bar).toContainText('자동 합격 보류 중이므로');
    await expect(bar).toContainText(/놓친 불량이 \d+개 있습니다/);
    // 화면 전체에 주 단추는 하나다
    await expect(page.locator('#main .btn.primary')).toHaveCount(1);
    await expect(
      page.getByRole('region', { name: '자동 합격' }).getByRole('link', { name: '불량 사진 추가' }),
    ).toHaveClass(/primary/);
    await expect(bar.getByRole('button', { name: '폴더 검사 시작' })).not.toHaveClass(/primary/);
    await expect(bar.getByRole('button', { name: '사진 추가 후 다시 학습' })).toHaveCount(0);
    // 보고서·모델 패키지·검사 영향 확인은 접힘 안
    const fold = bar.locator('details.other-actions');
    await expect(fold).not.toHaveAttribute('open', '');
    await expect(bar.getByRole('button', { name: '모델 패키지' })).toBeHidden();
    await fold.locator('summary').click();
    await expect(bar.getByRole('button', { name: '모델 패키지' })).toBeVisible();
    await expect(bar.getByRole('button', { name: '검사 영향 확인' })).toBeVisible();
    await expect(bar.getByRole('button', { name: /보고서/ }).first()).toBeVisible();
  });

  test('자동 합격이 열려 있고 놓친 불량이 없으면 주 단추는 폴더 검사 하나다', async ({ page }) => {
    await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
    const bar = page.locator('.usebar');
    await expect(page.locator('#main .btn.primary')).toHaveCount(1);
    await expect(bar.getByRole('button', { name: '폴더 검사 시작' })).toHaveClass(/primary/);
  });

  test('오판정 사진의 조치는 이름표 바꾸기 하나이고, 이유와 함께 보인다', async ({ page }) => {
    await sampleResult(page);
    const first = page.locator('article.wrong').first();
    await expect(first.locator('.why').first()).not.toBeEmpty();
    await expect(first.getByRole('button')).toHaveCount(2); // 크게 보기 + 이름표 바꾸기
    await expect(first.getByRole('button', { name: '이름표 바꾸기' })).toBeVisible();
  });

  test('정답·오판정은 색 없이도 칸마다 글자로 말한다 (혼동 행렬)', async ({ page }) => {
    await sampleResult(page);
    const cm = page.locator('table.cm');
    await expect(cm.locator('td.hit .cm-tag').first()).toHaveText('정답');
    await expect(cm.locator('td.miss .cm-tag').first()).toHaveText('오판정');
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
      .getByRole('radio', { name: /회전 박스 탐지/ })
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
      '요청을 적으면 도우미가 대신 진행합니다. 삭제는 승인 뒤에만 실행합니다.',
    );
    const more = panel.locator('details.ap-more');
    await expect(more).not.toHaveAttribute('open', '');
    await expect(panel.getByText(/하는 일은 모두 아래에 표시되며/)).toBeHidden();
    await more.locator('summary').click();
    await expect(panel.getByText(/하는 일은 모두 아래에 표시되며/)).toBeVisible();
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
