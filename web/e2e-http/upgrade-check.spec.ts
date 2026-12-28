import { expect, test } from '@playwright/test';
import { api } from './site-helpers';

// 업그레이드 확인 안내: 서버가 이전 검사 기록을 다시 읽는 동안 그 프로젝트의 요청은 503 upgrade_check_running으로 답한다.
// 서버 쪽 동작은 backend/tests/test_crosscheck_followup_2026_12_19.py가 실제 확인으로 시험한다. 긴 확인은 큰 자료가
// 있어야 생기므로, 여기서는 그 응답을 그대로 흉내 내어 화면이 진행 정도를 보이고 끝나면 스스로 다시 읽는지 본다.
test('업그레이드 확인 중인 프로젝트는 머리글에 진행 정도를 보이고 끝나면 화면을 다시 읽습니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '업그레이드 확인 안내',
    task: 'classification',
  });
  const check = { running: true, done: 0, total: 0 };
  const starting =
    '서버를 시작하면서 이 프로젝트의 판정 기록을 확인하고 있습니다. 확인이 끝날 때까지 검사와 판정은 응답하지 않습니다. 잠시 뒤 다시 시도하십시오.';
  await page.route(new RegExp(`/api/v2/projects/${id}(/|\\?|$)`), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/start-check'))
      return route.fulfill({
        json: check.running
          ? check
          : { running: false, done: null, total: null },
      });
    if (check.running)
      return route.fulfill({
        status: 503,
        json: {
          code: 'upgrade_check_running',
          message: check.total
            ? '업그레이드 확인을 진행하는 중입니다. 이전 검사 기록을 다시 읽어 판정을 대조하고 있습니다 (검사 기록 2/7건). 확인이 끝날 때까지 이 프로젝트의 검사와 판정은 응답하지 않습니다. 잠시 뒤 다시 시도하십시오.'
            : starting,
          details: { done: check.done, total: check.total },
        },
      });
    return route.continue();
  });

  await page.goto(`/p/${id}/data`);
  const early = page.getByRole('status').filter({ hasText: starting });
  await expect(early).toHaveText(starting);
  await expect(early.getByRole('progressbar')).toHaveCount(0);
  check.total = 7;
  check.done = 2;
  const notice = page
    .getByRole('status')
    .filter({ hasText: '업그레이드 확인을 진행하는 중입니다.' });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText('검사 기록 7건 가운데 2건을 확인했습니다.');
  await expect(notice).toContainText(
    '확인이 끝날 때까지 이 프로젝트의 검사와 판정은 응답하지 않으며',
  );
  await expect(notice.getByRole('progressbar', { name: '업그레이드 확인 진행' })).toBeVisible();
  // 서버가 알려 주는 진행 정도를 따라간다.
  check.done = 5;
  await expect(notice).toContainText('검사 기록 7건 가운데 5건을 확인했습니다.', {
    timeout: 15_000,
  });
  check.done = 7;
  await expect(notice).toContainText('검사 기록을 모두 읽었습니다.', { timeout: 15_000 });
  // 확인이 끝나면 안내가 사라지고, 다시 누르지 않아도 화면이 프로젝트를 읽는다.
  check.running = false;
  await expect(notice).toHaveCount(0, { timeout: 15_000 });
  await expect(page.getByText('업그레이드 확인 안내').first()).toBeVisible({ timeout: 30_000 });
});
