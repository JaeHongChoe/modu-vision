import { expect, test, type Page } from '@playwright/test';
import { createFakeSetup, FAKE_UPGRADE_NOTICES } from '../src/api/fake/setup';
import { upgradeComparison as M } from '../src/messages.adminSetup';

// 업그레이드 화면은 로그인한 관리자에게만 있으므로 시험 서버에 로그인하고, 대조 보고서의 답만 가짜 API의 것으로 바꾼다.

const card = (page: Page) => page.getByRole('region', { name: M.title });
const lines = (page: Page) => card(page).locator('.upgrade-notices li');

async function open(page: Page, upgradeBlocked: boolean, count: number) {
  const api = createFakeSetup({
    speedUp: 1000,
    noPretrained: false,
    diskFull: false,
    team: true,
    upgradeBlocked,
    upgradeNotices: count ? FAKE_UPGRADE_NOTICES.slice(0, count) : undefined,
    operating: () => [{ projectId: 'p1', projectName: '외관 검사', modelId: 'job_1' }],
  });
  await page.route('**/api/v2/server/upgrade-comparisons', async (route) =>
    route.fulfill({ json: await api.getUpgradeComparisons() }),
  );
  await page.route('**/api/v2/server/upgrade-comparisons/*/approval', async (route) => {
    const { reason, password } = route.request().postDataJSON() as Record<string, string>;
    const id = route.request().url().split('/').at(-2)!;
    await route.fulfill({ json: await api.approveUpgradeComparison(id, reason!, password!) });
  });
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  await page.goto('/admin/upgrade');
}

test.beforeEach(({ page }) => page.setViewportSize({ width: 1366, height: 768 }));

for (const count of [0, 1, 3])
  test(`대조 보고서의 바뀌는 점 ${count}줄을 그대로 보이고 승인할 수 있다`, async ({ page }) => {
    await open(page, true, count);
    const approve = card(page).getByRole('button', { name: M.approve });
    await expect(approve).toBeVisible();
    expect(await lines(page).allTextContents()).toEqual(FAKE_UPGRADE_NOTICES.slice(0, count));
    await expect(card(page).getByRole('heading', { name: M.noticesTitle })).toHaveCount(
      count ? 1 : 0,
    );
    if (count) {
      // 마지막 줄까지 승인 단추보다 위에 있고, 목록 안에서 잘리거나 가로로 넘치지 않는다.
      const last = (await lines(page).last().boundingBox())!;
      const button = (await approve.boundingBox())!;
      expect(last.y + last.height).toBeLessThanOrEqual(button.y);
      const list = card(page).locator('.upgrade-notices');
      expect(
        await list.evaluate(
          (el) => el.scrollHeight <= el.clientHeight && el.scrollWidth <= el.clientWidth,
        ),
      ).toBe(true);
    }
    if (process.env.MV_REVIEW_CAPTURES && count === 3) {
      await lines(page).first().scrollIntoViewIfNeeded();
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const)
        for (const colorScheme of ['light', 'dark'] as const) {
          await page.setViewportSize({ width, height });
          await page.emulateMedia({ colorScheme });
          await page.waitForTimeout(400);
          await page.screenshot({
            path: `${process.env.MV_REVIEW_CAPTURES}/upgrade-notices-${width}-${colorScheme}.png`,
          });
        }
      await page.setViewportSize({ width: 1366, height: 768 });
    }
    await approve.focus();
    await page.keyboard.press('Enter');
    await card(page).getByLabel(M.reason).fill('바뀌는 점과 사진을 직접 확인했습니다.');
    await card(page).getByLabel(M.password).fill('secret');
    const submit = card(page).getByRole('button', { name: M.submit, exact: true });
    // 창의 끝에 걸치면 소수점 아래의 자리 때문에 비율이 모자란다. 가운데까지 내린다.
    await submit.evaluate((button) => button.scrollIntoView({ block: 'center' }));
    await expect(submit).toBeInViewport({ ratio: 0.99 });
    await expect(card(page).getByRole('button', { name: M.cancel })).toBeInViewport({
      ratio: 0.99,
    });
    await submit.click();
    await expect(card(page).getByText(M.approved)).toBeVisible();
    // 승인한 뒤에도 보고서의 내용이다.
    expect(await lines(page).allTextContents()).toEqual(FAKE_UPGRADE_NOTICES.slice(0, count));
  });

test('바뀌는 점 세 줄이 있어도 되돌리는 명령까지 내려가 읽을 수 있다', async ({ page }) => {
  await open(page, false, 3);
  await expect(lines(page)).toHaveText([...FAKE_UPGRADE_NOTICES]);
  const command = card(page).getByText('--return');
  await command.scrollIntoViewIfNeeded();
  await expect(command).toBeInViewport({ ratio: 0.99 });
  const last = (await lines(page).last().boundingBox())!;
  expect(last.y + last.height).toBeLessThanOrEqual((await command.boundingBox())!.y);
});
