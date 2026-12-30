import { expect, test } from '@playwright/test';
import { api, confirmScratchStart, seedDetection } from './site-helpers';

test('첫 검출 학습 전에 시험 사진을 따로 둘 수 있고 비워 둔 칸을 0으로 보내지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id } = await seedDetection('시험 사진 분리', 40, 20);
  await page.goto(`/p/${id}/train`);
  await confirmScratchStart(page);
  await expect(page.getByRole('button', { name: '학습 시작', exact: true })).toBeEnabled();
  await expect(page.locator('.recap')).toContainText('장 · 불량 종류');
  const setup = page.locator('details.train-details');
  await setup.locator('> summary').click();
  await expect(setup).toContainText('확인한 사진이 30장 이상이면 시험 사진도 따로 둡니다');
  await setup.getByRole('link', { name: '학습·검증·시험 비율 정하기' }).click();
  const train = page.locator('#adv-split-0');
  await expect(train).toBeFocused();
  await expect(train).toBeInViewport();
  const sends: unknown[] = [];
  page.on('request', (r) => {
    if (r.url().endsWith('/training/preflight')) sends.push(r.postDataJSON().advanced);
  });
  await train.fill('75');
  await page.locator('#adv-split-1').fill('25');
  const check = page.getByRole('button', { name: '시작 전 점검', exact: true });
  await check.click();
  await expect(page.getByText(/시험에 0을 입력하십시오/)).toBeVisible();
  expect(sends).toEqual([]);
  await train.fill('60');
  await page.locator('#adv-split-1').fill('20');
  await page.locator('#adv-split-2').fill('20');
  await check.click();
  await expect(page.getByText('시작 전 점검 결과')).toBeVisible();
  expect(sends).toMatchObject([{ splitRatios: [0.6, 0.2, 0.2] }]);
  await expect(page.getByText('학습·검증·시험 비율 60% / 20% / 20%')).toBeVisible();
  await expect(train.locator('../../..')).not.toContainText('자동으로 정함');
  await page.locator('.page-over').getByRole('link', { name: '학습', exact: true }).click();
  // 이동이 끝나기 전의 고급 화면에 있는 확인 상자를 누르지 않도록 기다린다
  await expect(page).toHaveURL(/\/train$/);
  await confirmScratchStart(page);
  await expect(page.getByRole('button', { name: '학습 시작', exact: true })).toBeEnabled();
});

test('검출 타일을 줄이면 기본 겹침만 맞추고 직접 입력한 폭은 그대로 검증한다', async ({ page }) => {
  const { id } = await seedDetection('타일 점검', 12, 5);
  await page.goto(`/p/${id}/train/advanced/settings`);
  await confirmScratchStart(page);
  const tiles = page.locator('details.adv').filter({ hasText: '작은 불량용 타일 학습' });
  await tiles.locator('summary').click();
  await tiles.getByLabel('사진을 타일로 나눠 학습').check();
  const size = tiles.getByLabel('타일 크기(원본 픽셀)');
  const overlap = tiles.getByLabel('겹침 폭(원본 픽셀)');
  await expect(size).toHaveValue('1024');
  await expect(overlap).toHaveValue('256');
  await size.selectOption('256');
  await expect(overlap).toHaveValue('64');
  const requests: unknown[] = [];
  page.on('request', (r) => {
    if (r.url().endsWith('/training/preflight')) requests.push(r.postDataJSON().advanced);
  });
  const check = page.getByRole('button', { name: '시작 전 점검', exact: true });
  await check.click();
  await expect(page.getByText('시작 전 점검 결과')).toBeVisible();
  expect(requests).toMatchObject([{ tileSize: 256, tileOverlap: 64 }]);
  await size.selectOption('512');
  await expect(overlap).toHaveValue('128');
  await overlap.fill('256');
  await size.selectOption('256');
  await expect(overlap).toHaveValue('256');
  await expect(overlap).toHaveAttribute('aria-invalid', 'true');
  await check.click();
  await expect(tiles.getByRole('alert')).toContainText('0 ~ 255 사이로 입력하십시오.');
  expect(requests).toHaveLength(1);
  await overlap.fill('0');
  await size.selectOption('512');
  await expect(overlap).toHaveValue('0');
  await check.click();
  await expect(page.getByText('시작 전 점검 결과')).toBeVisible();
  expect(requests).toMatchObject([
    { tileSize: 256, tileOverlap: 64 },
    { tileSize: 512, tileOverlap: 0 },
  ]);
});

test('위치 검출의 위·아래 학습 단추는 함께 열리며 저장이 실패하면 편집기를 지킨다', async ({
  page,
}) => {
  const { id } = await seedDetection('학습 이동', 12, 5);
  await page.goto(`/p/${id}/data`);
  const next = page.getByRole('button', { name: '다음: 학습', exact: true });
  const train = page
    .getByRole('navigation', { name: '진행 단계' })
    .getByRole('button', { name: '학습', exact: true });
  await expect(next).toBeEnabled();
  await expect(train).toBeEnabled();
  const box = page.locator('.boxlist li button[data-key^="bs-"]').first();
  const selected = page.locator('.stage .box.sel');
  await box.click();
  await expect(selected).toBeFocused();
  const initialX = (await selected.boundingBox())!.x;
  await box.click();
  await expect(selected).toBeFocused();
  const path = '**/photos/*/annotation';
  await page.route(path, (r) => r.abort('connectionreset'));
  await page.keyboard.press('Shift+ArrowRight');
  expect((await selected.boundingBox())!.x - initialX).toBeCloseTo(10, 0);
  await train.click();
  await expect(page.getByRole('button', { name: '다시 저장', exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/data$/);
  await expect(page.locator('.footbar')).toContainText('저장하지 못한 박스가 있습니다.');
  await page.unroute(path);
  await train.click();
  await expect(page).toHaveURL(/\/train$/);
  const photos = await api<{ items: { revision: number; name: string }[] }>(
    `/projects/${id}/photos`,
  );
  expect(photos.items.find((p) => p.name === 'part-000.png')?.revision).toBe(2);
});

test('저장 실패 뒤 오늘과 뒤로 가기에서 박스를 지키고 저장 후 이동한다', async ({ page }) => {
  const { id } = await seedDetection('저장 확인', 12, 5);
  await page.goto(`/p/${id}/train`);
  await page.getByRole('button', { name: '사진과 이름표', exact: true }).click();
  await page.locator('.boxlist li button[data-key^="bs-"]').first().click();
  const path = '**/photos/*/annotation';
  let attempts = 0;
  await page.route(path, (r) => {
    attempts++;
    return r.abort('connectionreset');
  });
  await page.keyboard.press('Shift+ArrowRight');
  const home = page.getByRole('button', { name: '오늘', exact: true });
  const dialog = page.getByRole('alertdialog', { name: '저장하지 못한 박스가 있습니다.' });
  await home.click();
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('button', { name: '편집 계속' })).toBeFocused();
  const firstAttempt = attempts;
  expect(firstAttempt).toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(page).toHaveURL(/\/data$/);
  expect(attempts).toBe(firstAttempt);
  await page.goBack();
  await expect(dialog).toBeVisible();
  expect(attempts).toBe(firstAttempt + 1);
  await dialog.getByRole('button', { name: '편집 계속' }).click();
  await expect(dialog).toHaveCount(0);
  expect(attempts).toBe(firstAttempt + 1);
  await expect(page).toHaveURL(/\/data$/);
  await page.unroute(path);
  await home.click();
  await expect(page).toHaveURL('/');
  const photos = await api<{ items: { revision: number; name: string }[] }>(
    `/projects/${id}/photos`,
  );
  expect(photos.items.find((p) => p.name === 'part-000.png')?.revision).toBe(2);
});

test('저장되지 않은 박스를 버리기로 결정한 뒤에는 다시 보내지 않는다', async ({ page }) => {
  const { id } = await seedDetection('변경 취소', 12, 5);
  await page.goto(`/p/${id}/data`);
  await page.locator('.boxlist li button[data-key^="bs-"]').first().click();
  let attempts = 0;
  await page.route('**/photos/*/annotation', (r) => {
    attempts++;
    return r.abort('connectionreset');
  });
  await page.keyboard.press('Shift+ArrowRight');
  await page
    .getByRole('link', { name: /모두비전/ })
    .first()
    .click();
  const discard = page.getByRole('alertdialog').getByRole('button', { name: '변경을 버리고 이동' });
  await expect(discard).toBeVisible();
  const before = attempts;
  expect(before).toBeGreaterThan(0);
  await discard.click();
  await expect(page).toHaveURL('/');
  await expect(page.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
  expect(attempts).toBe(before);
});

test('고급 화면에서 돌아오면 새 학습 조건을 기다리고 장치가 복구되면 다시 시작할 수 있다', async ({
  page,
}) => {
  const { id } = await seedDetection('학습 장치 재확인', 16, 12);
  await page.clock.install();
  await page.goto(`/p/${id}/train/advanced/settings`);
  await confirmScratchStart(page);
  await expect(page.locator('.start-confirm input')).toBeChecked();

  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  let recovered = false;
  await page.route('**/training/estimate?*', async (route) => {
    if (recovered) return route.continue();
    const response = await route.fetch();
    await wait;
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        trainingDevice: {
          state: 'unchecked',
          preference: 'cuda',
          message: '학습 장치를 확인하지 못했습니다.',
          action: '장치 상태를 확인하십시오.',
        },
      },
    });
  });
  const start = page.getByRole('button', { name: '학습 시작', exact: true });
  try {
    await page.locator('.page-over').getByRole('link', { name: '학습', exact: true }).click();
    await expect(page).toHaveURL(/\/train$/);
    // 읽는 동안에는 세 줄이 제자리에서 확인하는 중이라고 말한다.
    const recap = page.locator('.recap[aria-busy="true"]');
    await expect(recap).toBeVisible();
    await expect(recap.getByText('확인하는 중', { exact: true })).toHaveCount(3);
    await expect(start).toBeDisabled();
  } finally {
    release();
  }
  await expect(page.locator('.device-note')).toContainText('학습 장치를 확인하지 못했습니다.');
  await page.locator('.start-confirm input').check();
  await expect(start).toBeDisabled();
  await expect(page.getByRole('button', { name: '학습 조건 다시 확인' })).toBeEnabled();
  recovered = true;
  await page.clock.fastForward(61_000);
  await expect(page.locator('.device-note')).toHaveCount(0);
  await expect(start).toBeEnabled();
});
