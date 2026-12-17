import { expect, test } from '@playwright/test';
import { chooseTask } from './home';

// 820 px 너비에서 이번 차례의 새 화면이 가로로 넘치지 않는다. 가짜 어댑터 위에서 돈다.
test.use({ viewport: { width: 820, height: 1000 } });

const PAGES = [
  '/p/recent-screw/operate/inspect/watch?fake=fast',
  '/admin/line-keys?fake=fast',
  '/admin/decisions?fake=fast',
  '/admin?fake=fast',
  '/admin/pretrained?fake=fast,no-pretrained',
  '/admin/gpus?fake=fast',
  '/admin/storage?fake=fast',
];

for (const url of PAGES) {
  test(`820px: ${url.split('?')[0]}`, async ({ page }) => {
    await page.goto(url);
    await page.getByRole('heading', { level: 1 }).first().waitFor();
    await page.waitForTimeout(400);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test('820px: 문자 읽기 사진과 이름표', async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1400 });
  await page.goto('/?fake=fast');
  await chooseTask(page, '문자 읽기');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await expect(page.getByText('사진 (8장)')).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
