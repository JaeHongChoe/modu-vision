import { expect, test, type Page } from '@playwright/test';
import { chooseTask } from './home';

// 문자 읽기 영역 초안은 서버에 둔다 (r3-editor): 화면을 다시 열면 서버에서 불러온다.
// 가짜 어댑터 위에서 돈다 (가짜 서버의 초안은 화면을 다시 불러오면 사라지므로 화면 안에서 오간다).
// 다시 불러오기와 다른 기기는 실제 서버 시험(e2e-http/reading-draft.spec.ts)에서 본다.

async function drag(page: Page, from: [number, number], to: [number, number]) {
  const stage = page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
  const box = (await stage.boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 5 });
  await page.mouse.up();
}

test.use({ viewport: { width: 1600, height: 900 } });

test('영역과 규칙은 서버에 저장되고 이 브라우저에는 남지 않으며, 다시 열면 서버에서 불러온다', async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await page.goto('/?fake=fast');
  await chooseTask(page, '문자 읽기');
  await page.getByLabel('프로젝트 이름').fill('초안 저장');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await drag(page, [0.06, 0.15], [0.94, 0.52]);
  await page.getByLabel('형식', { exact: true }).fill('KA-######');
  const line = page.locator('.reading-bar .save-line');
  await expect(line).toContainText('서버에 저장됨');
  await expect(line).toContainText('다른 PC에서 열어도');
  const stored = await page.evaluate(() =>
    [...Object.keys(localStorage), ...Object.keys(sessionStorage)].join(),
  );
  expect(stored).not.toContain('mv-reading-draft');
  expect(stored).not.toContain('mv-reading-unsent');
  // 화면 안에서 첫 화면으로 갔다가 돌아온다 (다시 불러오지 않는다)
  await page.evaluate(() => {
    history.pushState({}, '', '/?fake=fast');
    dispatchEvent(new PopStateEvent('popstate'));
  });
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await page.goBack();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible();
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KA-######');
});
