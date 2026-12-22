import { expect, test, type Page } from '@playwright/test';

// 처음 안내: `오늘` 화면에만 한 번 보이고(작업 화면 위에는 얹지 않는다), 닫을 수 있으며, 도움말에서 다시 연다.
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function login(page: Page) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
}

test('처음 안내는 오늘 화면에만 보이고, 닫은 뒤 도움말의 처음 안내 다시 보기로 다시 연다', async ({
  page,
}) => {
  await login(page);
  const guide = page.getByRole('region', { name: /^처음 오셨습니다/ });
  await expect(guide).toBeVisible();
  await guide.getByRole('link', { name: '사용자 관리 열기' }).click();
  await expect(page).toHaveURL(/\/admin\/users$/);
  await expect(page.getByRole('heading', { name: '사용자 관리', level: 1 })).toBeVisible();
  await expect(guide).toHaveCount(0);
  await page.goBack();
  await expect(guide).toBeVisible();
  // 확인 주행에서만 저장소 밖 폴더로 화면을 남긴다
  const out = process.env.MV_CAPTURE_DIR;
  if (out) {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.screenshot({ path: `${out}/team-first-guide-1920.png`, fullPage: true });
  }
  // 다른 화면(관리, 도움말) 위에는 얹지 않는다
  await page.goto('/admin');
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  await expect(guide).toHaveCount(0);
  await page.goto('/help');
  await expect(guide).toHaveCount(0);
  // 닫으면 다시 보이지 않는다
  await page.goto('/');
  await guide.getByRole('button', { name: '확인했습니다' }).click();
  await expect(guide).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  await expect(guide).toHaveCount(0);
  // 도움말에서 다시 연다
  await page.goto('/help');
  await page.getByRole('button', { name: '처음 안내 다시 보기' }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(guide).toBeVisible();
});

test('작은 화면에서 처음 안내 아래 유형을 선택하면 이름 칸과 운영 제한을 함께 보여 준다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await login(page);
  const main = page.locator('#main');
  for (const task of ['양품/불량 분류', '불량 위치 검출', '불량 영역 분할']) {
    const card = main.locator('.taskcard', { hasText: task });
    await card.click();
    await expect(card.getByRole('radio')).toBeChecked();
    if (task !== '양품/불량 분류') {
      const warning = main.getByTestId('pretrained-create-warning');
      await expect(warning).toContainText('학습 전에');
      await expect(warning).toBeInViewport({ ratio: 1 });
    }
    await expect(page.getByLabel('프로젝트 이름', { exact: true })).toBeInViewport({ ratio: 1 });
    await expect(main.getByRole('button', { name: '프로젝트 만들기' })).toBeInViewport({
      ratio: 1,
    });
  }
});
