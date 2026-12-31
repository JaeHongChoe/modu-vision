import { expect, test } from '@playwright/test';
import { login, send } from './two-people';

test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

test('검토 속도에서 읽지 못한 판정 기록은 빈 기간과 구분합니다', async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  const project = await send(page, '/projects', 'POST', {
    name: '검토 기록 확인',
    task: 'classification',
  });
  expect(project.status).toBe(201);
  const id = project.value.id;
  await page.route('**/projects/' + id + '/review-pace?**', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), unreadableRecords: 3 } });
  });
  await page.goto('/p/' + id + '/settings');
  await page.locator('summary', { hasText: '두 사람 확인' }).click();
  const pace = page.getByRole('region', { name: '검토 속도' });
  await expect(pace).toContainText('전체 판정 기록 중 3건을 읽지 못했습니다.');
  await expect(pace).not.toContainText('이 기간에 기록된 사람의 판정이 없습니다.');
  const dir = process.env.MV_REVIEW_CAPTURES;
  if (dir) {
    for (const width of [1366, 1920]) {
      await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
      await pace.evaluate((node) => node.scrollIntoView({ block: 'center' }));
      await page.screenshot({ path: `${dir}/pace-${width}.png` });
    }
  }
});
