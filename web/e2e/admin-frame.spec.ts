import { expect, test } from '@playwright/test';

// 관리의 화면들은 메뉴를 옮겨도 같은 틀을 쓴다. 가짜 어댑터 위에서 돈다.

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`도우미 설정의 너비, 제목, 간격은 저장 공간 화면과 같다 (${width}×${height})`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const frame = async (path: string) => {
      await page.goto(`/admin/${path}?fake=fast&assistant=idle`);
      const body = page.locator('.admin-body');
      await expect(body.locator('.card').first()).toBeVisible();
      return body.evaluate((el) => {
        const box = (selector: string) => {
          const node = el.querySelector(selector)!;
          const { x, y, width: w } = node.getBoundingClientRect();
          return [x, y, w, getComputedStyle(node).fontSize].map(String);
        };
        // 카드의 세로 위치는 안내 글의 줄 수를 따르므로 가로만 비교한다
        const card = box('.card');
        return { title: box('h1'), lead: box('.lead').slice(0, 2), card: [card[0], card[2]] };
      });
    };
    const storage = await frame('storage');
    expect(await frame('assistant')).toEqual(storage);
  });

test('GPU 화면의 대기열은 학습과 검사가 함께 있는 목록이라고 말한다', async ({ page }) => {
  await page.goto('/admin/gpus?fake=fast');
  await expect(
    page.getByRole('heading', { name: '서버의 학습 대기열(검사 포함)', exact: true }),
  ).toBeVisible();
});
