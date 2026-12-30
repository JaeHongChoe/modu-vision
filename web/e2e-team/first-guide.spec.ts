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

test('업무용 프로젝트가 없는 관리자는 첫 모델부터 안내받고, 생긴 뒤에는 계정·폴더·백업을 안내받는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  // 앞선 시험이 만든 업무용 프로젝트만 목록에서 뺀다. 나머지는 실제 서버의 응답이다.
  const list = /\/api\/v2\/projects(?:\?.*)?$/;
  await page.route(list, async (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    const response = await route.fetch();
    const body = (await response.json()) as { items: { sample?: boolean }[] };
    return route.fulfill({
      response,
      json: { ...body, items: body.items.filter((item) => item.sample) },
    });
  });
  await login(page);
  const guide = page.getByRole('region', { name: /^처음 오셨습니다 · 관리자 안내/ });
  const lines = guide.getByRole('listitem');
  await expect(lines).toHaveCount(0);
  await guide.locator('summary').click();
  await expect(lines).toHaveCount(3);
  await expect(lines.first()).toContainText('첫 모델을 만듭니다');
  await expect(lines.last()).toContainText('팀이 쓰기 전에');
  await expect(lines.last()).toContainText('예약 백업');
  const start = guide.getByRole('button', { name: '첫 모델 만들기' });
  await expect(start).toHaveClass(/primary/);
  await expect(guide.getByRole('link', { name: '사용자 관리 열기' })).not.toHaveClass(/primary/);
  const out = process.env.MV_CAPTURE_DIR;
  if (out)
    for (const [width, height, scheme] of [
      [1366, 768, 'light'],
      [1366, 768, 'dark'],
      [390, 844, 'light'],
    ] as const) {
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme: scheme });
      await page.screenshot({
        path: `${out}/6-admin-first-${width}-${scheme}.png`,
        animations: 'disabled',
      });
    }
  await page.setViewportSize({ width: 1366, height: 768 });
  await start.click();
  await expect(page.getByRole('heading', { name: '새 프로젝트' })).toBeFocused();
  await expect(page.getByRole('radio', { name: /^양품\/불량 분류/ })).toBeInViewport();
  await guide.getByRole('button', { name: '확인했습니다' }).click();
  await expect(guide).toHaveCount(0);

  // 첫 프로젝트가 생기면 닫은 적이 있어도 팀을 여는 안내를 한 번 보인다
  await page.unroute(list);
  const main = page.locator('#main');
  await main.locator('.taskcard', { hasText: '양품/불량 분류' }).click();
  await main.getByRole('button', { name: '프로젝트 만들기' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  await page.goto('/');
  await guide.locator('summary').click();
  await expect(lines.first()).toContainText('사용자 관리에서 계정을 만들고');
  await expect(lines.last()).toContainText('예약 백업');
  await expect(guide.getByRole('link', { name: '사용자 관리 열기' })).toBeVisible();
  if (out) await page.screenshot({ path: `${out}/6-admin-project-1366-light.png` });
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
      // 사전 학습을 꺼 둔 서버에서는 파일이 없어도 설정부터 켜라고 안내한다.
      await expect(warning).toContainText(/원본 파일을 등록하십시오|사전 학습을 켜십시오/);
      await expect(warning).toBeInViewport({ ratio: 1 });
    }
    await expect(page.getByLabel('프로젝트 이름', { exact: true })).toBeInViewport({ ratio: 1 });
    await expect(main.getByRole('button', { name: '프로젝트 만들기' })).toBeInViewport({
      ratio: 1,
    });
  }
});

test('오늘의 첫 안내와 목록 자리를 먼저 잡고 연결이 끊기면 한 번에 다시 읽는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 650 });
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  const paths = /\/api\/v2\/(projects|home)(?:\?.*)?$/;
  await page.route(paths, async (route) => {
    await delayed;
    await route.continue();
  });
  await login(page);
  const positions = () =>
    page.evaluate(() =>
      ['#h1', '.home > .home-block'].map(
        (selector) => document.querySelector(selector)?.getBoundingClientRect().top,
      ),
    );
  const before = await positions();
  release();
  await expect(page.locator('.first-guide')).toBeVisible();
  await expect(page.locator('#home-create')).toBeVisible();
  expect(await positions()).toEqual(before);
  await page.unroute(paths);
  await page.route(paths, (route) => route.abort());
  await page.reload();
  await expect(page.getByText('프로젝트 목록을 불러오지 못했습니다.')).toBeVisible();
  await expect(page.locator('.home [role=alert]')).toHaveCount(1);
  await page.unroute(paths);
  await page.getByRole('button', { name: '다시 읽기', exact: true }).click();
  await expect(page.locator('.home [role=alert]')).toHaveCount(0);
  await expect(page.locator('#home-create')).toBeVisible();
});

test('사전 학습 파일의 네 상태에 맞는 조치를 한 곳에서 안내한다', async ({ page }) => {
  await login(page);
  const path = '**/server/pretrained';
  for (const [state, title, action] of [
    ['missing', '설치되지 않음', '원본 파일을 등록하십시오'],
    ['invalid', '해시 불일치', '원본 파일을 올려 바꾸십시오'],
    ['unapproved', '승인 대기', '승인 근거를 기록한 뒤 승인하십시오'],
    ['disabled', '쓰지 않도록 설정되어 있습니다', '서버 실행 설정에서 사전 학습을 켜십시오'],
  ] as const) {
    await page.route(path, async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const enabled = state !== 'disabled';
      const items = data.items.map((item: object) => ({
        ...item,
        state: enabled ? state : 'invalid',
      }));
      await route.fulfill({ response, json: { ...data, enabled, items } });
    });
    await page.reload();
    await page.locator('.taskcard', { hasText: '불량 위치 검출' }).click();
    const notice = page.getByTestId('pretrained-create-warning');
    await expect(notice).toContainText(title);
    await expect(notice).toContainText(action);
    await expect(page.locator('#main').getByText(title, { exact: false })).toHaveCount(1);
    await page.unroute(path);
  }
});
