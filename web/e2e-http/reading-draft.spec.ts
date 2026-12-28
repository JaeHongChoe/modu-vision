import { expect, test, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { png } from './images';

// 문자 읽기 영역 초안 (r3-editor, 실제 서버): 영역과 규칙은 서버에 저장되어 다시 불러오거나 다른 기기(다른 브라우저)에서
// 열어도 보인다. 두 곳에서 같이 고치면 먼저 저장한 쪽을 불러오고 그 사실을 알린다.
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
  // 다른 기기에서 먼저 바꾸면, 이쪽의 다음 변경은 그쪽 초안을 불러오고 알린다
  await second.getByLabel('형식', { exact: true }).fill('KB-######');
  await expect(line(second)).toContainText('서버에 저장됨');
  await page.getByLabel('형식', { exact: true }).fill('KC-######');
  await expect(line(page)).toContainText('다른 곳에서 먼저 바꾼');
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KB-######');
  await other.close();
});
