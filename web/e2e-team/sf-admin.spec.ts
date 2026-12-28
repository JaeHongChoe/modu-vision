import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';

// 사람과 역할: 역할 변경의 되돌리기와, 자신의 담당자 권한을 내려놓은 사람에게 보이는 결과.
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, method, body },
  );
}

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

const today = (page: Page) => page.getByRole('heading', { level: 1, name: '오늘', exact: true });

test('역할 변경은 줄에서 되돌리고, 자신의 권한을 내려놓으면 결과만 남는다', async ({
  page,
  browser,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(today(page)).toBeVisible();
  const project = await send(page, '/api/v2/projects', 'POST', {
    name: '역할 되돌리기 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(project.status).toBe(201);
  const id = project.value.id as string;
  const people: { id: string; username: string; temporary: string }[] = [];
  for (const role of ['manager', 'inspector']) {
    const username = `own-${role}-` + randomBytes(4).toString('hex');
    const temporary = 'harbour ' + randomBytes(10).toString('hex');
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBe(200);
    const assigned = await send(page, `/api/v2/projects/${id}/access/assignment`, 'PUT', {
      userId: user.value.id,
      role,
    });
    expect(assigned.status).toBe(200);
    people.push({ id: user.value.id, username, temporary });
  }
  const [manager, inspector] = people as [(typeof people)[0], (typeof people)[0]];
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  try {
    const own = await context.newPage();
    const password = 'lantern ' + randomBytes(10).toString('hex');
    await login(own, manager.username, manager.temporary);
    await own.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await own.getByLabel('새 비밀번호 확인').fill(password);
    await own.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(today(own)).toBeVisible();
    await own.goto(`/p/${id}/settings`);
    await own.getByRole('searchbox', { name: '이름으로 찾기' }).fill('own-');

    const role = own.getByLabel(`${inspector.username} 역할`);
    const row = own.getByRole('row').filter({ has: role });
    await role.focus();
    await role.selectOption('viewer');
    await expect(row.getByRole('status')).toContainText('보기 전용으로 바꿨습니다');
    await expect(role).toBeFocused();
    // 되돌리지 못하면 이유를 같은 줄에서 말하고, 저장된 역할은 그대로다.
    const undo = row.getByRole('button', { name: `${inspector.username}의 역할 변경 되돌리기` });
    await own.route(`**/projects/${id}/access/assignment`, (route) =>
      route.fulfill({
        status: 503,
        json: { code: 'unavailable', message: '서버가 응답하지 않습니다.' },
      }),
    );
    await undo.click();
    await expect(row.getByRole('alert')).toContainText('역할을 되돌리지 못했습니다.');
    await expect(role).toHaveValue('viewer');
    await expect(role).toBeFocused();
    await own.unroute(`**/projects/${id}/access/assignment`);
    await role.selectOption('labeller');
    await undo.click();
    await expect(row.getByRole('status')).toContainText('보기 전용으로 되돌렸습니다');
    await expect(role).toHaveValue('viewer');
    if (process.env.MV_CAPTURE_DIR)
      await own.screenshot({ path: process.env.MV_CAPTURE_DIR + '/role-undo.png' });

    // 자신의 담당자 역할을 내려놓는다: 되돌릴 권한이 없으므로 되돌리기 없이 결과만 보인다.
    await own.getByLabel(`${manager.username} 역할`).selectOption('inspector');
    const result = own.getByRole('status').filter({ hasText: '검사자로 바꿨습니다' });
    await expect(result).toBeVisible();
    await expect(result).toBeFocused();
    await expect(own.getByRole('alert')).toContainText('프로젝트 설정은 담당자가 바꿉니다');
    await expect(own.getByRole('button', { name: /되돌리기/ })).toHaveCount(0);
    if (process.env.MV_CAPTURE_DIR)
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await own.setViewportSize({ width, height });
        await own.screenshot({ path: `${process.env.MV_CAPTURE_DIR}/own-role-${width}.png` });
      }
  } finally {
    await context.close();
  }
});
