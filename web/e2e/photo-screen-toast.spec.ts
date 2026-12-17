import { expect, test, type Page } from '@playwright/test';

// 사진 화면의 알림(가져오기 완료, 제외의 되돌리기)이 오른쪽 아래의 `다음: 학습`을 가리지 않는다.
// 가짜 어댑터(?fake=fast)의 샘플 프로젝트 위에서 1366·1920 폭과 좁은 폭(390)을 본다.

const thumbs = (page: Page) => page.locator('[id^="bin-"] button.thumb');
const selbar = (page: Page) => page.getByRole('region', { name: '선택한 사진' });
const toast = (page: Page) => page.locator('.toast').last();

async function apart(page: Page) {
  const next = page.getByRole('button', { name: /다음: 학습/ });
  await expect(next).toBeInViewport();
  // 알림은 막대 위치를 다시 재어 곧 막대 위로 올라간다: 자리 잡은 뒤에는 겹치지 않는다
  await expect
    .poll(
      async () => {
        const [a, b] = await Promise.all([toast(page).boundingBox(), next.boundingBox()]);
        if (!a || !b) return 'missing';
        const overlapX = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
        const overlapY = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
        return overlapX <= 0 || overlapY <= 0 ? 'apart' : 'overlap';
      },
      { timeout: 2000 },
    )
    .toBe('apart');
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
  [390, 844],
] as const) {
  test(`${width} 폭: 가져오기 완료와 제외 알림이 다음: 학습 단추를 가리지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/?fake=fast');
    await page.getByRole('button', { name: '샘플로 시작' }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');

    await page.getByRole('button', { name: '폴더 선택' }).first().click();
    await expect(toast(page)).toContainText(/가져왔습니다/);
    await apart(page);

    await thumbs(page).nth(0).click();
    const sheet = page.getByRole('dialog', { name: '선택한 1장 정리' });
    if (width === 390) {
      await selbar(page).getByRole('button', { name: '선택한 1장 정리' }).click();
      await expect(sheet).toBeVisible();
    }
    const actions = width === 390 ? sheet : selbar(page);
    await actions.getByRole('button', { name: '선택한 사진 1장 제외' }).click();
    await expect(sheet).toBeHidden();
    await expect(toast(page)).toContainText('사진 1장을 제외했습니다.');
    await apart(page);
  });
}
