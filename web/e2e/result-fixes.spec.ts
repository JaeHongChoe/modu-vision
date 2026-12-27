import { expect, test, type Page } from '@playwright/test';

// 결과 화면, 지정 창, 모델 비교의 작은 보완: 화면에서 보이는 것만 확인한다.

const strip = (page: Page) => page.getByTestId('decision-strip');

test('놓친 불량은 0장이고 위치만 못 찾으면 두 수가 같은 크기이고 빨간색은 위치 수에만 있다', async ({
  page,
}) => {
  const figure = strip(page).locator('[data-figure="miss"]');
  const missed = figure.locator('.decision-num');
  const places = figure.locator('[data-figure="locations"] strong');
  const look = (el: Element) => {
    const { fontSize, color } = getComputedStyle(el);
    return { fontSize, color };
  };
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-moderate,saved-evaluation');
  await expect(missed).toHaveText('0 / 19장');
  await expect(places).toHaveText('3장');
  await expect(figure).toHaveClass(/is-bad/);
  const [zero, bad] = [await missed.evaluate(look), await places.evaluate(look)];
  expect(bad.fontSize).toBe(zero.fontSize);
  // 수가 먼저, 이름이 그 아래다 (놓친 불량 수와 같은 차례)
  const name = await figure.getByText('위치를 찾지 못한').evaluate((el) => {
    const text = document.createRange();
    text.selectNode(el.firstChild!);
    return text.getBoundingClientRect().top;
  });
  expect(name).toBeGreaterThan((await places.boundingBox())!.y);
  expect(bad.color).not.toBe(zero.color);
  expect(zero.color).toBe(
    await strip(page)
      .locator('[data-figure="review"]')
      .evaluate((el) => getComputedStyle(el).color),
  );

  // 놓친 불량이 있으면 그 수가 나쁜 수이고 위치 수는 한 줄 설명이다
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-poor,saved-evaluation');
  await expect(missed).toHaveText('1 / 19장');
  await expect(places).toHaveCount(0);
  expect((await missed.evaluate(look)).color).toBe(bad.color);
});

test('판정 기준 막대는 그림의 기준선과 같은 점수 자리에서 움직인다', async ({ page }) => {
  await page.goto('/p/recent-bracket/result?fake=fast');
  const card = page.getByTestId('threshold-preview');
  const slider = card.getByRole('slider', { name: '판정 기준' });
  const value = async () => Number.parseFloat(await card.getByTestId('tp-value').innerText()) / 100;
  await slider.scrollIntoViewIfNeeded();
  const box = (await slider.boundingBox())!;
  const seen = new Set<number>();
  for (const at of [0.35, 0.5, 0.75]) {
    // 막대의 그 자리를 누르면 같은 점수에서 가장 가까운 기준값이 된다 (축은 0~100%)
    await slider.click({ position: { x: box.width * at, y: box.height / 2 } });
    const chosen = await value();
    seen.add(chosen);
    expect(Math.abs(chosen - at)).toBeLessThan(0.06);
    expect(Math.abs(Number(await slider.inputValue()) - chosen)).toBeLessThan(0.006);
  }
  expect(seen.size).toBe(3);
});

test('이상 영역: 합격이 쉬워지는 기준은 늘어나는 합격 후보를 말하고 한 번 더 묻는다', async ({
  page,
}) => {
  await page.goto('/p/sample-anomaly/result?fake=fast');
  await page.getByText('사진별 판정과 판정 기준', { exact: true }).click();
  const card = page.locator('.threshold-card');
  const input = card.getByRole('spinbutton');
  const dialog = page.getByRole('alertdialog');
  const apply = card.getByRole('button', { name: '기준 적용' });
  const applied = page.getByText('판정 기준을 적용했습니다.');
  await expect(input).toHaveValue('0.62');

  // 엄격한 쪽은 이전과 같이 바로 저장한다
  await input.fill('0.5');
  await apply.click();
  await expect(applied).toBeVisible();
  await expect(dialog).toHaveCount(0);
  await expect(applied).toHaveCount(0, { timeout: 15_000 });

  // 취소하면 저장하지 않는다. 0.74 미만의 사진 다섯 장(불량 1장)이 새로 합격 후보가 된다
  await input.fill('0.74');
  await apply.click();
  await expect(dialog).toContainText('합격이 쉬워지는 기준을 적용하시겠습니까?');
  await expect(dialog).toContainText('판정 기준: 0.620 → 0.740.');
  await expect(dialog).toContainText('저장된 시험·검증 사진 20장 중 합격 후보가 5장 늘어납니다.');
  await expect(dialog).toContainText('불량 사진이 1장 있습니다.');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(applied).toHaveCount(0);

  // Enter로 보내도 묻고, 확인하면 저장한다
  await input.press('Enter');
  await dialog.getByRole('button', { name: '변경한 기준 적용' }).click();
  await expect(applied).toBeVisible();
});

test('모델 비교 표의 이름 칸은 도우미를 연 1366 화면에서도 제 폭을 지킨다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  // 도우미 창은 고른 적이 없으면 닫힌 채로 시작한다. 이 검사는 창을 연 좁은 본문을 잰다.
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const picks = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await picks.first().check();
  await picks.last().check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).press('Enter');
  const name = page.locator('.comparison-summary tbody th').first();
  await expect(name).toBeVisible();
  await expect(page.getByRole('textbox', { name: '도우미에게 요청' })).toBeVisible();
  const em = await name.evaluate(
    (el) => el.clientWidth / Number.parseFloat(getComputedStyle(el).fontSize),
  );
  expect(em).toBeGreaterThanOrEqual(13.9);
  const choose = page
    .locator('.comparison-summary')
    .getByRole('button', { name: '운영 모델로 지정…' })
    .first();
  await expect(choose).toBeVisible();
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await expect(choose).toBeInViewport({ ratio: 1 });
    expect(await choose.evaluate((el) => el.closest('.table-scroll')!.scrollLeft)).toBe(0);
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({ path: process.env.MV_CAPTURE_DIR + '/' + width + '-compare.png' });
  }
  await name.getByRole('link').first().click();
  await expect(page).toHaveURL(/\/result\/model\//);
});
