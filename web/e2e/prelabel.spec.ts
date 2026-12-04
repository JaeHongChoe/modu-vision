import { expect, test, type Page } from '@playwright/test';

// 사전 박스: 예산 선택, 진행, 편집기 검수와 키보드. 가짜 어댑터 위에서 돈다.

async function trainedLocation(page: Page, flags = 'fast') {
  await page.goto(`/p/recent-bracket/data?fake=${flags}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
  await page.getByRole('button', { name: /사진과 이름표/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
}

async function makeProposals(page: Page) {
  await page.getByRole('button', { name: '예산 계산', exact: true }).click();
  // 권장 개수 한 단추 (다른 개수는 접힘 안)
  const start = page.getByRole('button', {
    name: /^사전 박스 만들기 \(잘못된 박스 사진당 3개 이하 · 권장\)/,
  });
  await expect(start).toBeVisible({ timeout: 20_000 });
  await start.click();
  await expect(page.getByText(/사전 박스: 사진 \d+장에 만들었습니다/)).toBeVisible({
    timeout: 20_000,
  });
}

test('예산을 계산하고 사진당 잘못된 박스 수를 골라 사전 박스를 만든다', async ({ page }) => {
  await trainedLocation(page);
  const panel = page.getByRole('region', { name: '사전 박스' }).or(page.locator('.prelabel-panel'));
  await expect(panel).toContainText('아직 검증 사진으로 예산을 계산하지 않았습니다');
  await page.getByRole('button', { name: '예산 계산', exact: true }).click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  const three = page.getByRole('radio', { name: /사진당 잘못된 박스 3개/ });
  await expect(
    page.getByRole('button', { name: /사전 박스 만들기 \(잘못된 박스 사진당 3개 이하 · 권장\)/ }),
  ).toBeVisible({ timeout: 20_000 });
  // 통계는 한 문장으로
  await expect(panel).toContainText('검증 사진에서 결함 10개 중 약 6개를 미리 찾았습니다');
  await expect(panel).not.toContainText('박스 겹침 0.5');
  await expect(three).toBeHidden();
  await page.getByText('다른 개수 선택').click();
  await expect(three).toBeChecked();
  await expect(page.getByRole('radio', { name: /사진당 잘못된 박스 10개/ })).toBeEnabled();
  await page.getByRole('radio', { name: /사진당 잘못된 박스 5개/ }).check();
  await page
    .getByRole('button', { name: /사전 박스 만들기 \(잘못된 박스 사진당 5개 이하\)/ })
    .click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  // 만든 뒤에는 한 줄 막대로 접힌다
  await expect(page.getByText(/사전 박스: 사진 \d+장에 만들었습니다/)).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByRole('radio', { name: /사진당 잘못된 박스 5개/ })).toBeHidden();
});

test('검증 사진이 부족하면 만들 수 없다고 장수와 함께 말한다', async ({ page }) => {
  await trainedLocation(page, 'fast,prelabel-insufficient');
  await expect(page.locator('.prelabel-panel')).toContainText(
    '검증 사진 12장(최소 20장), 결함이 있는 검증 사진 3장(최소 5장)',
  );
  await expect(page.getByRole('button', { name: '사전 박스 만들기' })).toHaveCount(0);
});

test('만드는 중에 중지할 수 있다', async ({ page }) => {
  await trainedLocation(page, 'fast');
  await page.getByRole('button', { name: '예산 계산', exact: true }).click();
  const start = page.getByRole('button', { name: /^사전 박스 만들기/ });
  await expect(start).toBeVisible({ timeout: 20_000 });
  await start.click();
  await page.getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByText(/사전 박스 만들기를 중지했습니다/)).toBeVisible({ timeout: 10_000 });
});

test('편집기: 제안은 점선으로 사람 박스와 구분하고 이름표로 세지 않으며 키보드로 검수한다', async ({
  page,
}) => {
  await trainedLocation(page);
  await makeProposals(page);
  const proposals = page.locator('.box.proposal');
  // 첫 사진: 제안이 있고, 사람이 그린 박스 수는 그대로다
  await expect(proposals.first()).toBeVisible();
  await expect(proposals.first()).toHaveCSS('border-top-style', 'dashed');
  await expect(page.locator('.box.proposal .bl').first()).toContainText(/확실|애매/);
  const humanCount = await page.locator('.boxlist li button[data-key^="bs-"]').count();
  await expect(page.locator('.proposal-side')).toContainText(
    '채택하기 전까지 이름표로 세지 않습니다.',
  );

  // 측면의 제안 단추는 채택·제외·수정 후 채택 세 개. 사진 확인 완료는 대기 제안을 모두 정한 뒤에 나온다.
  const pending = await proposals.count();
  await expect(page.locator('.proposal-side .row button')).toHaveCount(3);
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toHaveCount(0);

  // A: 채택 → 사람 박스가 하나 늘고 제안이 하나 줄어든다
  await page.keyboard.press('a');
  await expect(proposals).toHaveCount(pending - 1);
  await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount + 1);

  // N: 다음 제안, E: 수정 후 채택 (화살표로 옮기고 Enter)
  if ((await proposals.count()) > 1) await page.keyboard.press('n');
  await page.keyboard.press('e');
  await expect(page.getByText(/수정 중입니다/)).toBeVisible();
  const before = await page.locator('.box.proposal.sel').boundingBox();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  const after = await page.locator('.box.proposal.sel').boundingBox();
  expect(after!.x).toBeGreaterThan(before!.x);
  await page.keyboard.press('Enter');
  await expect(page.getByText(/수정 중입니다/)).toHaveCount(0);
  await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount + 2);

  // R: 제외하면 사람 박스는 늘지 않는다
  const remaining = await proposals.count();
  if (remaining > 0) {
    await page.keyboard.press('r');
    await expect(proposals).toHaveCount(remaining - 1);
    await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount + 2);
  }
  // 남은 제안을 모두 제외한 뒤 사진 확인 완료
  while ((await proposals.count()) > 0) {
    const n = await proposals.count();
    await page.keyboard.press('r');
    await expect(proposals).toHaveCount(n - 1);
  }
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toBeVisible();
  await page.keyboard.press('c');
  await expect(page.getByText('worker님이 확인을 완료했습니다.')).toBeVisible();
  await page.getByText('검수 기록').click();
  await expect(page.getByText(/채택 2\(수정 1\) · 제외 \d+ · 직접 추가 0/)).toBeVisible();
  await expect(page.getByText(/활성 검수 시간 \d+초/)).toBeVisible();
  // ]: 다음 사진으로
  await page.keyboard.press(']');
  await expect(page.locator('.strip button[aria-pressed="true"]')).toHaveAttribute(
    'aria-label',
    /IMG_/,
  );
});

test('서버가 오래된 사진이라고 거절하면 최신 상태를 다시 읽고 이유를 알린다', async ({ page }) => {
  await trainedLocation(page, 'fast,prelabel-stale');
  await makeProposals(page);
  await expect(page.locator('.box.proposal').first()).toBeVisible();
  await page.keyboard.press('a');
  await expect(page.getByText(/사진이나 이름표가 다른 곳에서 바뀌었습니다/).first()).toBeVisible();
  // 다시 읽은 뒤에는 같은 동작이 통한다
  const before = await page.locator('.box.proposal').count();
  await page.keyboard.press('a');
  await expect(page.locator('.box.proposal')).toHaveCount(before - 1);
});

test('모서리를 끌어 사람 박스의 크기를 바꾼다', async ({ page }) => {
  await trainedLocation(page);
  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  const box = page.locator('.stage button.box:not(.proposal)').last();
  await expect(box).toHaveClass(/sel/);
  const handle = box.locator('.corner-handle.nw');
  await expect(handle).toBeVisible();
  const b0 = (await box.boundingBox())!;
  const h = (await handle.boundingBox())!;
  await page.mouse.move(h.x + 6, h.y + 6);
  await page.mouse.down();
  await page.mouse.move(h.x + 18, h.y + 14, { steps: 4 });
  await page.mouse.up();
  await expect.poll(async () => (await box.boundingBox())!.width).toBeLessThan(b0.width - 5);
  const b1 = (await box.boundingBox())!;
  expect(b1.x).toBeGreaterThan(b0.x);
  expect(b1.x + b1.width).toBeCloseTo(b0.x + b0.width, 0);
});
