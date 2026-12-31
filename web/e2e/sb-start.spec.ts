import { expect, test, type Page } from '@playwright/test';

async function capture(page: Page, name: string) {
  if (!process.env.SB_SHOTS) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.waitForTimeout(200);
      await page.screenshot({
        path: `${process.env.SB_SHOTS}/${name}-${width}-${colorScheme}.png`,
      });
    }
  }
}

test('이 컴퓨터의 사진을 고르기 전에는 시작 단추 곁에서 이유를 읽습니다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  const bar = page.locator('.start-bar');
  await expect(bar).toContainText('이 컴퓨터에서 검사할 사진');
  await expect(bar.getByRole('button', { name: '검사 시작' })).toBeDisabled();
  await page.getByRole('button', { name: '사진 선택', exact: true }).focus();
  await page.keyboard.press('Tab');
  await expect(page.locator(':focus')).toBeInViewport({ ratio: 0.999 });
  await capture(page, 'upload');
});

for (const role of ['inspector', 'labeller']) {
  test(`실시간 검사 권한이 없어도 프로젝트와 운영 탭을 확인합니다 (${role})`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto(`/p/recent-screw/operate/inspect/watch?fake=fast&role=${role}`);
    const card = page.locator('.notice[role=alert]');
    await expect(card).toContainText('실시간 검사를 시작할 권한이 없습니다');
    await expect(page.locator('.op-area .eyebrow')).toContainText('2라인 나사 검사');
    await expect(page.locator('.op-tabs [aria-current=page]')).toHaveText('검사');
    await page.locator('.op-tabs a').last().focus();
    await page.keyboard.press('Tab');
    await expect(card.getByRole('link')).toBeFocused();
    await expect(card.getByRole('link')).toBeInViewport({ ratio: 1 });
    if (role === 'inspector') await capture(page, 'denied');
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(/\/operate\/inspect$/);
  });
}

test('사전 학습 파일의 이름과 크기는 올리거나 근거를 적기 전에 확인합니다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/pretrained?fake=fast,no-pretrained');
  const upload = page
    .locator('.pretrained-card')
    .filter({ hasText: 'yolox_tiny_8x8.pth' })
    .locator('.upload-block');
  const pick = upload.locator('input[type=file]');
  for (const [name, size, why] of [
    ['other.pth', 2048, '승인 대상 파일 이름'],
    ['yolox_tiny_8x8.pth', 11, '1 KiB'],
  ] as const) {
    await pick.setInputFiles({
      name,
      mimeType: 'application/octet-stream',
      buffer: Buffer.alloc(size),
    });
    await expect(upload.getByRole('alert')).toContainText(why);
    await expect(upload.getByLabel('라이선스와 승인 근거')).toHaveCount(0);
    await expect(upload.getByRole('progressbar')).toHaveCount(0);
  }
  const choose = upload.getByRole('button', { name: '파일 선택', exact: true });
  await choose.focus();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Shift+Tab');
  await expect(choose).toBeInViewport({ ratio: 1 });
  await choose.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await capture(page, 'file');
});

test('이름은 한 줄로 적고 수신 주소 거절은 주소 칸에서 읽습니다', async ({ page }) => {
  for (const [route, selector, name] of [
    ['folders', '#folder-name', 'foldername'],
    ['line-keys', '.line-key-input', 'keyname'],
  ] as const) {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto(`/admin/${route}?fake=fast,opened`);
    const field = page.locator(selector).first();
    await expect(field).toHaveCSS('resize', 'none');
    await expect(field).toHaveAttribute('rows', '1');
    await field.fill('촬영 위치');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Shift+Tab');
    await expect(field).toBeFocused();
    await expect(field).toBeInViewport({ ratio: 1 });
    await field.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await capture(page, name);
  }
  await page.setViewportSize({ width: 1366, height: 768 });
  const receiver = page.locator('#webhook-url');
  await receiver.fill('http://' + new URL(page.url()).host);
  await page.keyboard.press('Tab');
  await expect(page.locator(':focus')).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Enter');
  await expect(receiver).toHaveAccessibleDescription(/HTTPS/);
  await expect(page.locator('.field #webhook-error.form-error')).toBeVisible();
  await receiver.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await capture(page, 'receiver');
});

test('도우미가 열려도 단축키와 도움말을 구별하고 사진 번호를 한 줄로 읽습니다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&assistant=idle');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await page.locator('.assistant-toggle').click();
  await expect(page.locator('[data-assistant-panel]')).toBeVisible();
  await page.locator('.help-btn').focus();
  await page.keyboard.press('Shift+Tab');
  const shortcuts = page.locator('.shortcut-btn');
  await expect(shortcuts).toBeFocused();
  await expect(shortcuts.locator('svg')).toBeInViewport({ ratio: 1 });
  const number = page.locator('.review-head h2 .mono');
  await expect(number).toHaveCSS('white-space', 'nowrap');
  expect(await number.evaluate((el) => el.getClientRects().length)).toBe(1);
  await capture(page, 'head');
});

test('넓은 창에서는 본문 폭이 달라도 머리글이 같은 곳에서 시작합니다', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const positions: number[] = [];
  for (const path of [
    '/',
    '/p/recent-screw/data',
    '/p/recent-screw/train',
    '/p/recent-screw/result',
    '/p/recent-screw/operate',
    '/admin/folders',
  ]) {
    await page.goto(path + '?fake=fast');
    await expect(page.locator('#main h1').first()).toBeVisible();
    positions.push((await page.locator('header .brand').boundingBox())!.x);
  }
  expect(new Set(positions).size).toBe(1);
});

test('프로젝트 설정에서 진행 단계로 돌아간다', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast');
  const steps = page.getByRole('navigation', { name: '진행 단계' });
  await expect(steps).toBeVisible();
  await expect(steps.locator('[aria-current]')).toHaveCount(0);
  await steps.getByRole('button', { name: '사진과 이름표' }).click();
  await expect(page).toHaveURL(/\/data$/);
});
