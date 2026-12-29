import { expect, test } from '@playwright/test';
import { login, send } from './two-people';

test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

test('운영 현황에서 기록 파일 사용 안내를 읽고 다시 불러온다', async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  const project = await send(page, '/projects', 'POST', {
    name: '검사 기록 확인',
    task: 'classification',
  });
  expect(project.status).toBe(201);
  const id = project.value.id;
  const url = '**/projects/' + id + '/operations-status';
  const message =
    '다른 프로그램이 이 프로젝트의 기록 파일을 사용하고 있어 지금 읽거나 저장할 수 없습니다. 잠시 후 다시 시도하십시오. 계속되면 관리자가 서버에서 이 파일을 사용하는 프로그램을 확인하십시오.';
  await page.route(url, (route) =>
    route.fulfill({ status: 503, json: { code: 'record_file_in_use', message } }),
  );
  await page.goto('/p/' + id + '/operate');
  const error = page.getByText(message, { exact: true });
  const retry = page.getByRole('button', { name: '운영 상태 다시 불러오기' });
  await expect(error).toBeVisible({ timeout: 15000 });
  for (const width of [1366, 1920]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
    await expect(error).toBeInViewport();
    await expect(retry).toBeInViewport();
    const dir = process.env.MV_REVIEW_CAPTURES;
    if (dir) await page.screenshot({ path: `${dir}/busy-${width}.png` });
  }
  await page.unroute(url);
  await retry.click();
  await expect(error).toHaveCount(0);
  await expect(retry).toHaveCount(0);
});
