import { expect, test, type Locator } from '@playwright/test';
import { openRunList } from './fault-app';

// 전화 너비. 가짜 어댑터 위에서 돈다.
test.use({ viewport: { width: 420, height: 800 } });

const box = async (part: Locator) => {
  const found = await part.boundingBox();
  if (!found) throw new Error('화면에 없습니다.');
  return found;
};

test('420px 검사 시작: 시작 막대가 검사할 사진을 고르는 칸을 가리지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  const bar = page.locator('.start-bar');
  const server = page.getByText('서버 폴더', { exact: true }).first();
  await expect(bar).toBeVisible();
  await expect(server).toBeVisible();
  // 화면을 옮기지 않은 채로 견준다: 막대는 고르는 칸 아래에 있다
  expect((await box(bar)).y).toBeGreaterThan((await box(server)).y + (await box(server)).height);
  await server.click();
  const folder = page.locator('#insp-folder');
  await folder.scrollIntoViewIfNeeded();
  expect((await box(bar)).y).toBeGreaterThan((await box(folder)).y + (await box(folder)).height);
});

test('420px 검사 기록과 사진 목록: 줄이 한 글자 너비로 눌리지 않고 판정이 첫 화면에 있다', async ({
  page,
}) => {
  await openRunList(page, 'inspector');
  const run = page.locator('.inspector-runs tbody tr').first();
  expect((await box(run)).height).toBeLessThan(110);
  await run.getByRole('rowheader').getByRole('link').click();
  const row = page.locator('.inspector-results tbody tr').first();
  await expect(row).toBeVisible();
  expect((await box(row)).height).toBeLessThan(130);
  const badge = await box(row.locator('.vbadge').first());
  expect(badge.x + badge.width).toBeLessThanOrEqual(420);
  // 넘치는 표는 표 안에서만 가로로 넘어간다
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    ),
  ).toBeLessThanOrEqual(0);
});

test('420px 오늘: 재검 줄의 단추는 글 아래에 있어 글이 좁은 칸으로 밀리지 않는다', async ({
  page,
}) => {
  await openRunList(page, 'inspector');
  await page.getByRole('button', { name: '오늘', exact: true }).click();
  const row = page.locator('.queue-row').first();
  const text = await box(row.locator('.meta'));
  expect(text.width).toBeGreaterThan(200);
  expect((await box(row.locator('.acts'))).y).toBeGreaterThanOrEqual(text.y + text.height);
});
