import { expect, test, type Page } from '@playwright/test';

// 도우미 패널은 스스로 열리지 않는다. 연 사람의 선택만 다음에 열 때 따른다. 가짜 어댑터 위에서 돈다.

/** MV_CAPTURE_DIR가 있으면 저장소 밖에 화면을 남긴다 (검토용) */
async function capture(page: Page, name: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir) await page.screenshot({ path: `${dir}/${name}.png` });
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test.describe(`${width}×${height}`, () => {
    test.use({ viewport: { width, height } });

    test('패널을 연 적이 없으면 닫힌 채 시작하고, 큰 창에서만 다시 열 때 선택을 유지한다', async ({
      page,
    }) => {
      const toggle = page.locator('.assistant-toggle');
      const panel = page.locator('[data-assistant-panel]');
      for (const [name, path] of [
        ['today', '/'],
        ['data', '/p/recent-screw/data'],
        ['result', '/p/recent-screw/result'],
      ] as const) {
        await page.goto(`${path}?fake=fast&assistant=idle`);
        await expect(toggle).toBeInViewport({ ratio: 1 });
        await expect(toggle).toHaveAttribute('aria-expanded', 'false');
        await expect(toggle).toHaveAccessibleName(/^도우미 열기/);
        // 패널이 닫혀 있으므로 어느 화면에서나 단추에 이름이 보인다
        await expect(toggle.getByText('도우미', { exact: true })).toBeVisible();
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await expect(panel).toHaveCount(0);
        await capture(page, `dock-closed-${name}-${width}`);
      }
      // 본문이 창 너비를 다 쓴다
      expect(
        await page.evaluate(() => document.querySelector('.shell')!.getBoundingClientRect().width),
      ).toBeGreaterThan(width - 40);
      await toggle.click();
      await expect(panel).toBeVisible();
      if (width === 1366) {
        await expect(page.locator('.ap-scrim')).toBeVisible();
        expect(await page.locator('.shell').evaluate((el) => el.clientWidth)).toBeGreaterThan(
          width - 40,
        );
      }
      await page.reload();
      if (width === 1366) {
        await expect(toggle).toHaveAttribute('aria-expanded', 'false');
        await toggle.click();
      }
      await expect(panel).toBeVisible();
      if (width === 1366) {
        await panel.dispatchEvent('keydown', { key: 'Escape', isComposing: true });
        await expect(panel).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(toggle).toBeFocused();
      } else await toggle.click();
      await expect(panel).toHaveCount(0);
      await page.reload();
      await expect(toggle).toHaveAttribute('aria-expanded', 'false');
      await expect(panel).toHaveCount(0);
    });

    test('도우미의 연결로 다른 화면에 가면, 덮는 창에서는 패널이 접혀 그 화면이 보인다', async ({
      page,
    }) => {
      await page.goto('/p/recent-screw/data?fake=fast&assistant=idle');
      const toggle = page.locator('.assistant-toggle');
      const panel = page.locator('[data-assistant-panel]');
      await toggle.click();
      await panel.getByRole('link', { name: '도우미 설정', exact: true }).click();
      await expect(page).toHaveURL(/\/admin\/assistant/);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await expect(panel).toHaveCount(width === 1366 ? 0 : 1);
      await expect(page.locator('.ap-scrim:visible')).toHaveCount(0);
      // 화면을 보이려고 접은 것은 큰 창에서 열어 두겠다는 선택을 바꾸지 않는다
      expect(await page.evaluate(() => localStorage.getItem('mv-assistant-open'))).toBe('1');
    });

    test('보내지 않은 글이 있으면 연결을 따라가도 패널을 접지 않아 글이 남는다', async ({
      page,
    }) => {
      await page.goto('/p/recent-screw/data?fake=fast&assistant=idle');
      await page.locator('.assistant-toggle').click();
      const panel = page.locator('[data-assistant-panel]');
      const input = panel.getByLabel('도우미에게 요청');
      await input.fill('보내지 않은 요청입니다.');
      await panel.getByRole('link', { name: '도우미 설정', exact: true }).click();
      await expect(page).toHaveURL(/\/admin\/assistant/);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await expect(input).toHaveValue('보내지 않은 요청입니다.');
    });

    test('삭제 승인의 거절과 승인 단추가 잘리지 않고 보인다', async ({ page }) => {
      await page.goto('/?fake=fast&assistant=approval');
      await page.getByRole('button', { name: '샘플로 시작' }).click();
      await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
      await page.locator('.assistant-toggle').click();
      const panel = page.locator('[data-assistant-panel]');
      await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
      await panel.getByRole('button', { name: '보내기', exact: true }).click();
      const card = panel.locator('[data-approval]');
      await expect(card.locator('[data-approval-targets] li')).toHaveCount(3);
      await capture(page, `approval-${width}`);
      for (const name of ['거절', '승인하고 실행'])
        await expect(card.getByRole('button', { name, exact: true })).toBeInViewport({ ratio: 1 });
    });
  });
}
