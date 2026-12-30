import { expect, test, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { png } from './images';

// 문자 읽기 영역 초안 (r3-editor, 실제 서버): 영역과 규칙은 서버에 저장되어 다시 불러오거나 다른 기기(다른 브라우저)에서
// 열어도 보인다. 두 곳에서 같이 고치면 어느 쪽도 버리지 않고 사람이 고른다.
// 읽기 모델이 설치된(또는 설치된 것으로 알리는) 서버에서만 돈다. 영역 그리기에는 모델을 쓰지 않는다.

const stage = (page: Page) => page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
const line = (page: Page) => page.locator('.reading-bar .save-line');

async function drag(page: Page, from: [number, number], to: [number, number]) {
  const box = (await stage(page).boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 5 });
  await page.mouse.up();
}

/** MV_CAPTURE_DIR에 폴더를 주면 두 화면 크기로 그림을 남긴다 */
async function capture(page: Page, name: string) {
  const folder = process.env.MV_CAPTURE_DIR;
  if (!folder) return;
  const before = page.viewportSize()!;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${folder}/${name}-${width}.png` });
  }
  await page.setViewportSize(before);
}

test.use({ viewport: { width: 1600, height: 900 } });

test('영역 초안은 다시 불러와도, 이 브라우저의 사본을 지워도, 다른 브라우저에서도 이어진다', async ({
  page,
  browser,
}) => {
  test.setTimeout(120_000);
  const caps = await api<{ unavailableTasks: Record<string, string> }>('/capabilities');
  test.skip(Boolean(caps.unavailableTasks.text_reading), '문자 읽기 모델이 없는 서버');
  const { id } = await api<{ id: string }>('/projects', {
    task: 'text_reading',
    name: '초안 이어 쓰기',
  });
  const plate = png(
    320,
    (x, y) => (y > 30 && y < 90 && x > 20 && x < 300 ? [40, 40, 40] : [230, 228, 220]),
    120,
  );
  await upload(id, [{ name: 'plate.png', buffer: plate }]);
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await page.goto(`/p/${id}/data`);
  await expect(stage(page)).toBeVisible({ timeout: 20_000 });
  await drag(page, [0.05, 0.2], [0.95, 0.8]);
  await page.getByLabel('형식', { exact: true }).fill('KA-######');
  await expect(line(page)).toContainText('서버에 저장됨');

  await page.reload();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible({ timeout: 20_000 });
  await page.evaluate((p) => localStorage.removeItem(`mv-reading-draft:${p}`), id);
  // 서버 초안이 사진 목록보다 늦게 와도(부하가 걸린 서버) 첫 사진을 참조 사진으로 정한 변경이 서버 초안을 덮지 않는다
  await page.route(/\/ocr\/region-draft$/, async (route) => {
    if (route.request().method() === 'GET') await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.reload();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KA-######');
  await page.unrouteAll({ behavior: 'wait' });
  const kept = await api<{ draft: { regions: unknown[] } | null }>(
    `/projects/${id}/ocr/region-draft`,
  );
  expect(kept.draft?.regions).toHaveLength(1);

  // 다른 기기: 같은 서버, 다른 브라우저 저장소
  const other = await browser.newContext({ viewport: { width: 1600, height: 900 } });
  const second = await other.newPage();
  await second.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await second.goto(page.url());
  await expect(second.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible({
    timeout: 20_000,
  });
  await expect(second.getByLabel('형식', { exact: true })).toHaveValue('KA-######');
  // 다른 기기에서 먼저 바꾸면, 이쪽의 다음 변경을 저장하지 않고 어느 초안을 쓸지 묻는다
  await second.getByLabel('형식', { exact: true }).fill('KB-######');
  await expect(line(second)).toContainText('서버에 저장됨');
  await page.getByLabel('형식', { exact: true }).fill('KC-######');
  await expect(line(page)).toContainText('사용할 초안을 선택하십시오');
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KC-######');
  await capture(page, 'choose');
  await page.reload();
  await expect(line(page)).toContainText('사용할 초안을 선택하십시오');
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KC-######');
  await line(page).getByRole('button', { name: '서버의 초안 사용' }).click();
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KB-######');
  await expect(line(page)).toContainText('같은 계정으로 다른 PC에서');
  await other.close();
});

test('서버를 읽지 못한 동안 그린 영역은 남고, 어디에도 저장하지 못하면 그렇게 알린다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const caps = await api<{ unavailableTasks: Record<string, string> }>('/capabilities');
  test.skip(Boolean(caps.unavailableTasks.text_reading), '문자 읽기 모델이 없는 서버');
  const { id } = await api<{ id: string }>('/projects', {
    task: 'text_reading',
    name: '초안 끊김',
  });
  await upload(id, [{ name: 'plate.png', buffer: png(320, () => [230, 228, 220], 120) }]);
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  const regions = async () =>
    (await api<{ draft: { regions: unknown[] } | null }>(`/projects/${id}/ocr/region-draft`)).draft
      ?.regions.length;
  await page.goto(`/p/${id}/data`);
  await expect(stage(page)).toBeVisible({ timeout: 20_000 });
  await drag(page, [0.05, 0.1], [0.4, 0.4]);
  await expect(line(page)).toContainText('서버에 저장됨');
  expect(await regions()).toBe(1);

  const down = /\/ocr\/region-draft$/;
  await page.route(down, (route) => route.abort());
  await page.reload();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible({ timeout: 20_000 });
  await drag(page, [0.5, 0.5], [0.9, 0.9]);
  await expect(line(page)).toContainText('이 브라우저에만 저장됨');
  await capture(page, 'local');
  await page.unroute(down);
  await page.reload();
  await expect(page.getByRole('button', { name: /^영역 2 왼쪽/ })).toBeVisible({ timeout: 20_000 });
  await expect.poll(regions).toBe(2);

  // 브라우저의 저장 공간도 쓸 수 없다
  await page.route(down, (route) => route.abort());
  await page.reload();
  await expect(page.getByRole('button', { name: /^영역 2 왼쪽/ })).toBeVisible({ timeout: 20_000 });
  await page.evaluate(() => {
    Storage.prototype.setItem = () => {
      throw new DOMException('full', 'QuotaExceededError');
    };
  });
  await drag(page, [0.5, 0.05], [0.9, 0.35]);
  await expect(line(page)).toContainText('이 화면을 떠나면 바꾼 내용이 사라집니다');
  await expect(line(page)).not.toContainText('저장됨');
  await capture(page, 'lost');
  await page.unroute(down);
  await line(page).getByRole('button', { name: '다시 저장' }).click();
  await expect.poll(regions).toBe(3);
});

/** 사진 한 장과 서버에 저장된 영역 하나가 있는 문자 읽기 프로젝트를 연다 */
async function started(page: Page, name: string) {
  const caps = await api<{ unavailableTasks: Record<string, string> }>('/capabilities');
  test.skip(Boolean(caps.unavailableTasks.text_reading), '문자 읽기 모델이 없는 서버');
  const { id } = await api<{ id: string }>('/projects', { task: 'text_reading', name });
  await upload(id, [{ name: 'plate.png', buffer: png(320, () => [230, 228, 220], 120) }]);
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await page.goto(`/p/${id}/data`);
  await expect(stage(page)).toBeVisible({ timeout: 20_000 });
  await drag(page, [0.05, 0.05], [0.3, 0.3]);
  await expect(line(page)).toContainText('서버에 저장됨');
  const saved = async () =>
    (
      await api<{ draft: { regions: { box: number[] }[] } | null }>(
        `/projects/${id}/ocr/region-draft`,
      )
    ).draft?.regions.map((r) => r.box[0]! > 160);
  expect(await saved()).toEqual([false]);
  return { id, saved };
}

test('Q13 연결이 끊긴 동안 두 창에서 그린 영역은 둘 다 남고, 사람이 고른 초안만 저장된다', async ({
  page,
  context,
}) => {
  test.setTimeout(120_000);
  const { saved } = await started(page, '두 창 초안');
  const second = await context.newPage();
  await second.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await second.goto(page.url());
  await expect(second.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible({
    timeout: 20_000,
  });

  await context.setOffline(true);
  // 첫째 창은 왼쪽 아래에 하나, 둘째 창은 오른쪽에 둘을 그린다
  await page.bringToFront();
  await drag(page, [0.05, 0.6], [0.3, 0.9]);
  await expect(line(page)).toContainText('이 브라우저에는 남아 있습니다');
  await second.bringToFront();
  await drag(second, [0.6, 0.05], [0.9, 0.3]);
  await drag(second, [0.6, 0.6], [0.9, 0.9]);
  await expect(line(second)).toContainText('이 브라우저에는 남아 있습니다');
  await page.close();
  await second.close();
  await context.setOffline(false);

  const again = await context.newPage();
  await again.setViewportSize({ width: 1600, height: 900 });
  await again.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await again.goto(second.url());
  const regions = again.locator('.reading-main').getByRole('button', { name: /^영역 \d+ 왼쪽/ });
  await expect(line(again)).toContainText('이 브라우저의 다른 창에서 바꾼 초안', {
    timeout: 20_000,
  });
  await expect(regions).toHaveCount(3);
  await capture(again, 'other-tab');
  // 보기만 해서는 지워지지 않는다
  await line(again).getByRole('button', { name: '남아 있는 초안 보기' }).click();
  await expect(regions).toHaveCount(2);
  await line(again).getByRole('button', { name: '남아 있는 초안 보기' }).click();
  await expect(regions).toHaveCount(3);
  await again.reload();
  await expect(line(again)).toContainText('이 브라우저의 다른 창에서 바꾼 초안', {
    timeout: 20_000,
  });
  expect(await saved()).toEqual([false]);
  await line(again).getByRole('button', { name: '남아 있는 초안 보기' }).click();
  await expect(regions).toHaveCount(2);
  await line(again).getByRole('button', { name: '이 화면의 초안 사용' }).click();
  await expect(line(again)).toContainText('서버에 저장됨');
  expect(await saved()).toEqual([false, false]);
  await again.reload();
  await expect(regions).toHaveCount(2);
  await expect(line(again)).toContainText('같은 계정으로 다른 PC에서');
});

test('Q14 저장 공간이 가득 차면 서버가 답할 때까지 이 화면에만 있다고 알리고, 떠나기 전에 묻는다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const { saved } = await started(page, '가득 찬 저장 공간');
  // 저장 공간을 실제로 채우지 않고 쓰기만 거절한다
  await page.evaluate(() => {
    Storage.prototype.setItem = () => {
      throw new DOMException('full', 'QuotaExceededError');
    };
  });
  const waiting: (() => void)[] = [];
  let hold = true;
  await page.route(/\/ocr\/region-draft$/, async (route) => {
    if (hold) await new Promise<void>((resolve) => waiting.push(resolve));
    await route.continue();
  });
  const start = page.url();
  await drag(page, [0.5, 0.05], [0.9, 0.35]);
  await expect(line(page)).toContainText('바꾼 내용이 이 화면에만 있습니다');
  await capture(page, 'saving-only-here');
  await expect.poll(() => waiting.length).toBe(1);

  // 다시 불러오기: 브라우저가 묻는다
  const asked = page.waitForEvent('dialog');
  const reload = page.evaluate(() => location.reload()).catch(() => {});
  const dialog = await asked;
  expect(dialog.type()).toBe('beforeunload');
  await dialog.dismiss();
  await reload;

  // 다른 화면으로 이동: 제품이 묻고, 머무르면 그린 것이 그대로다
  const away = page.locator('a[href="/"]').first();
  await away.click();
  const ask = page.getByRole('alertdialog');
  await expect(ask).toContainText('바꾼 내용이 이 화면에만 있습니다');
  await capture(page, 'leave-question');
  await ask.getByRole('button', { name: '이 화면에 머무르기' }).click();
  await expect(ask).toBeHidden();
  expect(page.url()).toBe(start);
  await expect(line(page)).toContainText('바꾼 내용이 이 화면에만 있습니다');

  // 묻는 동안 서버가 받았다고 답하면 더 묻지 않고 이동한다
  await away.click();
  await expect(ask).toBeVisible();
  hold = false;
  waiting.forEach((go) => go());
  await expect(ask).toBeHidden();
  await expect.poll(() => new URL(page.url()).pathname).toBe('/');
  expect(await saved()).toHaveLength(2);
});
