import { expect, test, type Page } from '@playwright/test';

// 팀 서버(로그인·CSRF·CSP)에서 처음 로그인한 사용자의 역할별 안내와 화면 안의 사용 설명서.
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function login(page: Page) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
}

/** 업무용 프로젝트를 하나 만든다. 없으면 관리자는 첫 모델 안내를 본다 (first-guide.spec.ts). */
async function createProject(page: Page) {
  const status = await page.evaluate(async () => {
    const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
    const response = await fetch('/api/v2/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf!.split('=')[1]! },
      body: JSON.stringify({ name: '처음 안내 확인', task: 'classification' }),
    });
    return response.status;
  });
  expect(status).toBe(201);
}

test('처음 로그인하면 역할별 안내가 한 줄로 보이고, 닫으면 다시 보이지 않는다', async ({
  page,
}) => {
  await login(page);
  await createProject(page);
  await page.reload();
  const guide = page.getByRole('region', { name: /^처음 오셨습니다 · 관리자 안내/ });
  await expect(guide).toBeVisible();
  await guide.locator('summary').click();
  await expect(guide.getByRole('listitem')).toHaveCount(3);
  await expect(guide.getByRole('listitem').nth(1)).toHaveText(
    '관리 → 서버 폴더에서 검사할 폴더를 등록합니다.',
  );
  await expect(guide.getByRole('link', { name: '설명서 열기' })).toHaveAttribute(
    'href',
    '/help/administrator',
  );
  // 설명서 화면에서는 안내를 겹쳐 보이지 않는다
  await page.goto('/help/administrator');
  await expect(page.getByRole('heading', { level: 1, name: '관리자 안내' })).toBeVisible();
  await expect(guide).toHaveCount(0);
  await page.goto('/');
  await guide.getByRole('button', { name: '확인했습니다' }).click();
  await expect(guide).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  await expect(guide).toHaveCount(0);
});

test('팀 서버의 보안 정책 아래에서도 도움말과 설명서 그림이 열린다', async ({ page, context }) => {
  const blocked: string[] = [];
  page.on('console', (m) => {
    if (/Content Security Policy/i.test(m.text())) blocked.push(m.text());
  });
  await login(page);
  const opened = context.waitForEvent('page');
  await page.getByRole('link', { name: /^도움말: 처음 10분 설명서/ }).click();
  const manual = await opened;
  manual.on('console', (m) => {
    if (/Content Security Policy/i.test(m.text())) blocked.push(m.text());
  });
  await expect(manual.getByRole('heading', { level: 1, name: '처음 10분' })).toBeVisible();
  await manual.goto('/help/reports');
  const figures = manual.locator('.help-doc img');
  // 그림 수는 설명서를 고칠 때마다 달라진다. 여기서는 있는 그림이 모두 열리는지 본다.
  await expect(figures).not.toHaveCount(0);
  for (const img of await figures.all()) {
    await img.scrollIntoViewIfNeeded();
    await expect
      .poll(() => img.evaluate((e) => (e as HTMLImageElement).naturalWidth))
      .toBeGreaterThan(0);
  }
  expect(blocked).toEqual([]);
});
