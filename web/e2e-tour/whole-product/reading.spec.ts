import { test, type Page } from '@playwright/test';
import { chooseTask } from '../../e2e/home';
import { PAIR, calm, size, snap } from './kit';

/** 문자 읽기. 모델이 없는 서버에서는 실제 자료로 열 수 없어 가짜 어댑터의 화면을 찍는다 (FAKE=주소). */
test.skip(!process.env.FAKE, 'FAKE에 가짜 어댑터 화면의 주소가 필요하다');
const shoot = async (page: Page, name: string) => {
  await calm(page);
  for (const look of PAIR) {
    await page.emulateMedia({ colorScheme: look.endsWith('dark') ? 'dark' : 'light' });
    await page.setViewportSize(size(look));
    await page.waitForTimeout(300);
    await snap(page, name, look, look === '1366-light');
  }
  await page.setViewportSize({ width: 1280, height: 1200 });
};
test('reading', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 1200 });
  await page.goto(process.env.FAKE + '/?fake=fast');
  await chooseTask(page, '문자 읽기');
  await page.getByLabel('프로젝트 이름').fill('로트 번호 읽기');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await page.getByText('사진 (8장)').waitFor();
  const stage = page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
  for (const [y1, y2, x2] of [
    [0.15, 0.52, 0.94],
    [0.58, 0.86, 0.62],
  ] as const) {
    const box = (await stage.boundingBox())!;
    await page.mouse.move(box.x + box.width * 0.06, box.y + box.height * y1);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * x2, box.y + box.height * y2, { steps: 5 });
    await page.mouse.up();
  }
  await page.getByLabel('형식', { exact: true }).first().fill('KA-######');
  await page.getByLabel('기대값').nth(1).fill('LOT 12');
  await shoot(page, 'reading-data');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await shoot(page, 'reading-train');
});
