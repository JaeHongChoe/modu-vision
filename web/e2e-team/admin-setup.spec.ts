import { expect, test, type Page } from '@playwright/test';
import { manage, openNewUser } from './users';
import { randomBytes } from 'node:crypto';
import { OPENED } from '../e2e-http/opened';

// 팀 서버의 관리 요약, 백업 기록, 사전 학습 파일 화면과 구성원의 읽기 전용 경계.

test('사용자 목록과 새 계정의 공간 부족을 구별하고 입력을 남긴 채 목록만 다시 읽는다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  let blocked = true;
  let writes = 0;
  await page.route('**/api/session/users', async (route) => {
    if (route.request().method() === 'GET')
      return blocked ? route.fulfill({ status: 507 }) : route.continue();
    writes++;
    return route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } });
  });
  await page.goto('/admin/users');
  await openNewUser(page);
  const alert = page.locator('.team-user-update').getByRole('alert');
  const form = page.locator('form.team-add');
  const add = form.getByRole('button', { name: '사용자 추가' });
  const disk = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
  await expect(alert).toContainText('사용자 목록을 불러오지 못했습니다.');
  await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  await expect(alert).toContainText('저장 공간이 부족');
  await expect(add).toBeDisabled();
  await expect(disk).toHaveAttribute('href', '/admin/storage');
  await expect(disk).toHaveAttribute('target', '_blank');
  blocked = false;
  await alert.getByRole('button', { name: '다시 시도' }).click();
  await expect(alert).toHaveCount(0);
  expect(writes).toBe(0);
  const username = 'test-' + randomBytes(5).toString('hex');
  const name = form.locator('input[name=username]');
  const pass = form.locator('input[name=password]');
  await page.setViewportSize({ width: 1920, height: 1080 });
  await name.fill(username);
  await pass.fill('Zk!' + randomBytes(16).toString('hex'));
  await add.click();
  await expect(alert).toContainText('저장 공간이 부족해 계정 변경');
  await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  await expect(alert).toContainText('목록 새로 고침');
  await expect(alert).not.toContainText(/로그인할 수 없|입력 내용과 접속/);
  await expect(disk).toHaveAttribute('href', '/admin/storage');
  expect(await disk.evaluate((el) => el.getClientRects().length)).toBe(1);
  await expect(alert.getByRole('button')).toHaveCount(0);
  const reload = page.getByRole('button', { name: '목록 새로 고침' });
  const update = page.locator('.team-user-update');
  blocked = true;
  await reload.click();
  await expect(alert).toContainText('사용자 목록을 불러오지 못했습니다.');
  await expect(alert).toContainText('공간이 부족해 계정 변경');
  await expect(alert).toContainText(username);
  await expect(alert).toHaveCount(1);
  await expect(update.getByRole('link')).toHaveCount(1);
  await expect(update.getByRole('button')).toHaveCount(1);
  await expect(disk).toHaveAttribute('href', '/admin/storage');
  await expect(reload).toBeEnabled();
  await expect(add).toBeDisabled();
  await expect(name).toHaveValue(username);
  expect(writes).toBe(1);
  blocked = false;
  await reload.click();
  await expect(add).toBeEnabled();
  await expect(name).toHaveValue(username);
  expect(await pass.evaluate((n) => (n as HTMLInputElement).value.length)).toBeGreaterThan(15);
  await expect(page.getByRole('table').getByText(username)).toHaveCount(0);
  expect(writes).toBe(1);
  const checked = page.locator('.team-user-update').getByRole('status');
  await expect(alert).toHaveCount(0);
  await expect(checked).toContainText('사용자 목록만 다시 읽었습니다.');
  await expect(checked).toContainText('‘사용자’와 ‘상태’');
  await expect(checked).not.toContainText('변경 사항을 저장했습니다.');
  let edits = 0;
  await page.route('**/api/session/users/*', (route) => {
    if (route.request().method() !== 'PATCH') return route.continue();
    edits++;
    return route.fulfill({ status: 507, body: '' });
  });
  const first = page.locator('.team-user-list tbody tr').first();
  const header = first.getByRole('rowheader');
  const original = await header.innerText();
  const lines = await header.locator('.team-user-line').allTextContents();
  expect(lines.length).toBeGreaterThan(0);
  await manage(first);
  const field = first.locator('input[name="display_name"]');
  await field.fill('저장 전 이름');
  await first.getByRole('button', { name: '이름 저장' }).click();
  await expect(first.getByRole('alert')).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  await expect(first.getByRole('alert')).toContainText('목록 새로 고침');
  await expect(first.getByRole('link')).toHaveAttribute('href', '/admin/storage');
  await page.getByRole('button', { name: '목록 새로 고침' }).click();
  await expect(checked).toContainText('사용자 목록만 다시 읽었습니다.');
  await expect(first.getByRole('alert')).toHaveCount(0);
  await expect(header).toHaveText(original, { useInnerText: true });
  expect(await header.locator('.team-user-line').allTextContents()).toEqual(lines);
  await expect(field).toHaveValue('저장 전 이름');
  expect(edits).toBe(1);
  expect(writes).toBe(1);
});

test('사용자 추가 응답을 확인하지 못하면 입력과 역할을 유지하고 같은 아이디로 다시 등록하지 않는다', async ({
  page,
}) => {
  const failures: string[] = [];
  page.on('pageerror', (err) => failures.push(err.name));
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const tag = randomBytes(5).toString('hex');
  const username = 'trial-' + tag;
  const name = '역할 대조 ' + tag;
  const project = await send(page, '/api/v2/projects', 'POST', { name, task: 'classification' });
  expect(project.status).toBe(201);
  try {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/admin/users');
    await openNewUser(page);
    const form = page.locator('.team-add');
    const update = page.locator('.team-user-update');
    const id = form.locator('#new-user');
    const pass = form.locator('#new-password');
    const add = form.getByRole('button', { name: '사용자 추가', exact: true });
    const clear = form.getByRole('button', { name: '입력과 역할 선택 지우기' });
    const list = page.locator('.team-user-list');
    const edit = list.getByRole('button', { name: '이름 저장' }).first();
    const reload = page.getByRole('button', { name: '목록 새로 고침' });
    const target = list.getByRole('row').filter({ hasText: username });
    await manage(list.locator('tbody tr').first());
    await id.fill(username);
    await pass.fill('T1!' + randomBytes(15).toString('hex'));
    await form.locator('summary').click();
    const role = form.getByLabel('‘' + name + '’ 역할');
    await role.selectOption('inspector');
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    let count = 0;
    await page.route('**/api/session/users', async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      count++;
      if (count === 1) {
        await held;
        return route.fulfill({ status: 200, body: 'null', contentType: 'application/json' });
      }
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      await route.fulfill({ response, json: {} });
    });
    for (const sent of [1, 2]) {
      await add.click();
      if (sent === 1) {
        try {
          await expect(update).toContainText('변경 사항을 저장하는 중입니다.');
          await expect(edit).toBeDisabled();
          await expect(reload).toBeDisabled();
          await expect(add).toBeDisabled();
        } finally {
          release();
        }
      }
      await expect(update.getByRole('alert')).toContainText(
        '계정 변경 결과를 확인하지 못했습니다.',
      );
      await expect(update).not.toContainText(/추가했습니다|추가 시 확인한 권한|undefined/);
      await expect(reload).toBeInViewport({ ratio: 1 });
      await expect(clear).toBeDisabled();
      await expect(add).toBeDisabled();
      await expect(edit).toBeDisabled();
      await expect(id).toHaveValue(username);
      await expect(id).not.toBeEditable();
      await expect(role).toHaveValue('inspector');
      await expect(role).toBeDisabled();
      await reload.click();
      await expect(update.getByRole('status')).toContainText('사용자 목록만 다시 읽었습니다.');
      await expect(update).toContainText(username);
      expect(count).toBe(sent);
      await expect(role).toHaveValue('inspector');
      expect(await pass.evaluate((n) => (n as HTMLInputElement).value.length)).toBeGreaterThan(12);
      if (sent === 1) {
        await expect(target).toHaveCount(0);
        await expect(add).toBeEnabled();
        await expect(role).toBeEnabled();
      }
    }
    await expect(target).toContainText('임시 비밀번호');
    await expect(form).toContainText('목록에 같은 로그인 아이디가 있습니다.');
    await expect(role).toBeDisabled();
    await expect(add).toBeDisabled();
    await clear.click();
    await expect(id).toBeEditable();
    await expect(id).toHaveValue('');
    await expect(pass).toBeEmpty();
    await form.locator('summary').click();
    await expect(role).toHaveValue('');
    await expect(target).toContainText('임시 비밀번호');
    expect(count).toBe(2);
    expect(failures).toEqual([]);
  } finally {
    // 이 프로젝트의 기본 역할만 받는 다른 신규 계정은 새 검사를 만들 수 없다.
    expect((await send(page, '/api/v2/projects/' + project.value.id, 'DELETE')).status).toBe(200);
  }
});

test('사용자 변경은 응답한 계정과 결과가 일치할 때만 저장했다고 알린다', async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const username = 'trial-' + randomBytes(5).toString('hex');
  const created = await send(page, '/api/session/users', 'POST', {
    username,
    password: 'T1!' + randomBytes(15).toString('hex'),
  });
  expect(created.status).toBe(200);
  const user = created.value;
  await page.goto('/admin/users');
  await openNewUser(page);
  const row = page.locator('.team-user-list').getByRole('row').filter({ hasText: username });
  await manage(row);
  const update = page.locator('.team-user-update');
  const reload = page.getByRole('button', { name: '목록 새로 고침' });
  const suspend = row.getByRole('button', { name: '사용 중지', exact: true });
  let writes = 0;
  await page.route('**/api/session/users/' + user.id + '**', async (route) => {
    writes++;
    if (writes === 1)
      return route.fulfill({
        status: 200,
        json: { ...user, display_name: '대조', id: 'b'.repeat(32) },
      });
    if (writes === 2)
      return route.fulfill({ status: 200, json: { updated: false, user_id: user.id } });
    if (writes === 3) return route.fulfill({ status: 200, json: user });
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    await route.fulfill({ response, json: {} });
  });
  const verify = async (count: number, detail: string) => {
    await expect(row.getByRole('alert')).toContainText(username);
    await expect(row.getByRole('alert')).toContainText(detail);
    await expect(update).not.toContainText('저장했습니다.');
    await expect(suspend).toBeDisabled();
    await reload.click();
    await expect(update.getByRole('status')).toContainText('사용자 목록만 다시 읽었습니다.');
    await expect(update).toContainText(username);
    expect(writes).toBe(count);
  };
  await row.getByRole('textbox').first().fill('대조');
  await row.getByRole('button', { name: '이름 저장' }).click();
  await verify(1, '‘사용자’에 표시된 이름');
  await expect(row.getByRole('rowheader')).toHaveText(username);
  await row.locator('input[name=password]').fill('T1!' + randomBytes(15).toString('hex'));
  await row.getByRole('button', { name: '비밀번호 재설정' }).click();
  await verify(2, '기존 로그인 종료 여부와 새 비밀번호는 목록에서 확인할 수 없습니다.');
  await expect(row.locator('input[name=password]')).toBeEmpty();
  await suspend.click();
  await confirmStop(page);
  await verify(3, '‘상태’에서 사용 중지나 승인 여부');
  await expect(suspend).toBeEnabled();
  await suspend.click();
  await confirmStop(page);
  await verify(4, '‘상태’에서 사용 중지나 승인 여부');
  await expect(row).toContainText('사용 중지됨');
  await expect(row.getByRole('button', { name: '사용 재개' })).toBeEnabled();

  await page.route(
    '**/api/session/users/' + user.id,
    (route) => route.fulfill({ status: 409, json: {} }),
    { times: 1 },
  );
  await row.getByRole('button', { name: '이름 저장' }).click();
  await expect(row.getByRole('alert')).toContainText(username);
  await page.locator('#new-user').fill('draft');
  await expect(row.getByRole('alert')).toContainText(username);
  await row.getByRole('textbox').first().fill('다시 입력');
  await expect(row.getByRole('alert')).toHaveCount(0);
  await page.unroute('**/api/session/users/' + user.id + '**');
  await row.locator('input[name=password]').fill(randomBytes(20).toString('hex'));
  await row.getByRole('button', { name: '비밀번호 재설정' }).click();
  await expect(update).toContainText('임시 비밀번호');
  await expect(update).toContainText(username);
  await expect(update).toContainText('로그인 실패 횟수를 초기화했습니다.');
  await expect(row).toContainText('사용 중지됨');
  await row.getByRole('button', { name: '사용 재개' }).click();
  await expect(update).toContainText('계정 사용을 재개했습니다.');
  await expect(update).toContainText(username);
  await expect(update).toContainText('로그인 실패 횟수를 초기화했습니다.');
  await expect(suspend).toBeEnabled();
  await reload.click();
  await expect(update).toContainText(username);
  await update.getByRole('button', { name: '닫기' }).click();
  // 재설정한 임시 비밀번호는 결과 문장을 닫아도 전달하거나 지울 때까지 남는다
  await update.getByRole('button', { name: '화면에서 지우기' }).click();
  await expect(update).toHaveCount(0);
  await expect(reload).toBeEnabled();
});

test('사용자 관리에서 끝자리만 다른 긴 로그인 아이디와 사내 계정을 잘리지 않게 표시한다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const prefix = 'a' + randomBytes(39).toString('hex');
  const names = [prefix + '1', prefix + '2', prefix + '3'] as const;
  await page.route('**/api/session/users', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    const data = await response.json();
    const sample = names.map((username, i) => ({
      ...data.users[0],
      administrator: false,
      id: username,
      username,
      // 첫 사용자로 앞선 시험에서 중지한 계정이 올 수 있다. 이 세 계정은 모두 사용 중이다.
      disabled: 0,
      sso_pending: false,
      display_name: i === 2 ? username : '야간 품질 검토 '.repeat(5) + i,
      password_login: i !== 1,
      password_change_required: i === 0,
      sso_linked: i !== 2,
      sso_identity: i === 2 ? null : '사내 ' + username,
    }));
    await route.fulfill({ response, json: { ...data, users: [...data.users, ...sample] } });
  });
  await page.goto('/admin/users');
  const panel = page.getByRole('group', { name: '사용자 목록' });
  const rows = panel.locator('tbody tr').filter({ hasText: prefix });
  await expect(panel.getByText('관리자', { exact: true }).first()).toBeVisible();
  await expect(rows).toHaveCount(3);
  await expect(rows.getByRole('rowheader').locator('.team-user-line')).toHaveCount(5);
  await expect(rows.locator('.sso-identity')).toHaveCount(2);
  await expect(rows.filter({ hasText: names[0] })).toContainText(
    '임시 비밀번호 (첫 로그인 때 변경)',
  );
  for (const [i, name] of names.entries()) {
    const row = rows.filter({ has: page.getByRole('rowheader').getByText(name, { exact: true }) });
    await manage(row);
    await expect(row.getByRole('button', { name: '비밀번호 재설정' })).toBeVisible();
    await expect(row.getByRole('button', { name: '사용 중지', exact: true })).toBeVisible();
    if (i < 2) await expect(row.locator('.sso-identity')).toContainText('사내 ' + name);
  }
  for (const width of [1366, 1920, 2560]) {
    await page.setViewportSize({ width, height: 768 });
    const clipped = await rows
      .locator('.team-user-line')
      .evaluateAll(
        (lines) =>
          lines.filter(
            (line) =>
              line.scrollWidth > line.clientWidth + 1 || line.scrollHeight > line.clientHeight + 1,
          ).length,
      );
    expect(clipped, width + 'px').toBe(0);
    const temporary = rows.getByRole('cell', {
      name: '임시 비밀번호 (첫 로그인 때 변경)',
      exact: true,
    });
    await expect(temporary).toBeVisible();
    const lines = await temporary.evaluate((cell) => {
      const range = document.createRange();
      range.selectNodeContents(cell);
      return new Set(Array.from(range.getClientRects(), (rect) => rect.top)).size;
    });
    expect(lines, `${width}px 임시 비밀번호 상태`).toBeGreaterThan(0);
    expect(lines, `${width}px 임시 비밀번호 상태`).toBeLessThanOrEqual(2);
    expect(await panel.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  }
});

test('계정을 추가하거나 이름을 고칠 때 붙여 넣은 끝자리를 자르거나 두 줄을 합치지 않는다', async ({
  page,
}) => {
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  await page.goto('/admin/users');
  await openNewUser(page);
  const form = page.locator('form.team-add');
  const add = form.getByRole('button', { name: '사용자 추가' });
  const id = form.locator('#new-user');
  const display = form.locator('#new-display-name');
  const username = randomBytes(40).toString('hex');
  const validName = '가'.repeat(79) + '🔍';
  const row = page.locator('fieldset.team-user-list tbody tr').first();
  await manage(row);
  const edit = row.locator('input[name=display_name]');
  const save = row.getByRole('button', { name: '이름 저장' });
  let writes = 0;
  page.on('request', (r) => {
    if (r.method() !== 'GET' && new URL(r.url()).pathname.startsWith('/api/session/users'))
      writes++;
  });
  await form.locator('#new-password').fill('Zk!' + randomBytes(16).toString('hex'));
  for (const [field, button, target, good] of [
    [id, add, form, username],
    [display, add, form, validName],
    [edit, save, row, validName],
  ] as const) {
    const long = good + '1';
    await field.selectText();
    await page.evaluate((text) => navigator.clipboard.writeText(text), long);
    await page.keyboard.press('Control+v');
    await expect(field).toHaveValue(long);
    await expect(field).toHaveAttribute('aria-invalid', 'true');
    await expect(target.getByRole('alert')).toContainText('81자입니다. 80자 이내로 줄이십시오.');
    await expect(button).toBeDisabled();
    await field.press('Enter');
    await field.fill(good);
    await expect(field).toHaveValue(good);
    await expect(button).toBeEnabled();
    await field.selectText();
    await page.evaluate(() => navigator.clipboard.writeText('first\nsecond'));
    await page.keyboard.press('Control+v');
    await expect(field).toHaveValue(good);
    await expect(target.getByRole('alert')).toContainText('한 줄');
    await expect(button).toBeDisabled();
    await field.press('Enter');
    await target.getByRole('button', { name: '이전 값 유지' }).click();
    await expect(field).toBeFocused();
    await expect(field).toHaveValue(good);
    await expect(button).toBeEnabled();
    await field.fill('valid');
    await expect(button).toBeEnabled();
    await expect(target.getByRole('alert')).toHaveCount(0);
  }
  await display.fill('');
  await page.evaluate(() => navigator.clipboard.writeText('first\tsecond'));
  await page.keyboard.press('Control+v');
  await expect(display).toHaveValue('');
  await expect(add).toBeDisabled();
  await form.getByRole('button', { name: '이전 값 유지' }).click();
  await expect(add).toBeEnabled();
  await expect(display).toBeFocused();
  expect(writes).toBe(0);
});

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호').fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

/** 누구를 중지하는지 묻는 창에서 중지를 확인한다 */
async function confirmStop(page: Page) {
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '사용 중지', exact: true })
    .click();
}

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const cookie = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const headers: Record<string, string> = {};
      if (cookie) headers['X-CSRF-Token'] = cookie.slice('__Host-mv-csrf='.length);
      if (body) headers['Content-Type'] = 'application/json';
      const response = await fetch(path, {
        method,
        headers,
        ...(body ? { body: JSON.stringify(body) } : {}),
      });
      const text = await response.text();
      return { status: response.status, value: text ? JSON.parse(text) : null };
    },
    { path, method, body },
  );
}

test('관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다', async ({
  page,
  browser,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();

  // 구성원 한 명을 만들어 둔다 (요약의 임시 비밀번호 변경 대기에도 잡힌다)
  const username = 'setup-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const created = await send(page, '/api/session/users', 'POST', {
    username,
    password: temporary,
  });
  expect(created.status).toBe(200);

  const summary = (await send(page, '/api/v2/server/admin-summary')).value;
  expect(summary.users.passwordChangeRequired).toBeGreaterThanOrEqual(1);
  expect(summary.backup.teamInstall).toBe(true);

  await page.goto('/admin');
  await expect(page.getByRole('heading', { level: 1, name: '관리 요약' })).toBeVisible();
  const tiles = page.locator('.summary-tile');
  await expect(tiles).toHaveCount(6);
  const users = tiles.and(page.getByLabel('사용자', { exact: true }));
  await expect(users).toContainText(
    `사용 중 ${summary.users.active}명 · 관리자 ${summary.users.administrators}명`,
  );
  await expect(users).toContainText(
    `임시 비밀번호 변경 대기 ${summary.users.passwordChangeRequired}명`,
  );
  await expect(tiles.and(page.getByLabel('사전 학습 파일', { exact: true }))).toContainText(
    `승인 ${summary.pretrained.approved} / ${summary.pretrained.total}`,
  );
  await expect(tiles.and(page.getByLabel('사전 학습 파일', { exact: true }))).toContainText(
    '불량 위치 검출과 영역 분할',
  );
  // 실행 중인 버전은 팀 설치의 요약에 있다
  await expect(page.getByText(/실행 중인 버전/)).toBeVisible();
  if (!summary.alerts.projectsChecked && !summary.alerts.storageIssues.length) {
    await expect(tiles.and(page.getByLabel('알림', { exact: true }))).not.toContainText('정상');
  }
  await page.goto('/admin/folders');
  await expect(page.getByText(/등록할 수 있는 경로가 없어/)).toBeVisible();
  await expect(page.getByLabel('입력 폴더 경로', { exact: true })).toBeDisabled();
  await expect(page.getByText(/아래에서 첫 폴더를 등록/)).toHaveCount(0);
  await expect(page.getByText(/폴더를 추가하려면/)).toHaveCount(0);
  await expect(page.getByText(/먼저 서버에서 등록할 수 있는 경로를 지정/)).toBeVisible();

  // 저장 공간의 백업: 서버가 준 기록 수와 같은 줄을 보인다
  const backups = (await send(page, '/api/v2/server/backups')).value;
  await page.goto('/admin/storage#backup-title');
  const region = page.getByRole('region', { name: '백업' });
  const [guide] = await Promise.all([
    page.waitForEvent('popup'),
    region
      .getByRole('link', {
        name: "설명서의 '백업과 복구' 절을 새 탭에서 엽니다 (이 카드에서 F1)",
        exact: true,
      })
      .click(),
  ]);
  await expect(
    guide.getByRole('heading', { name: '백업과 다른 경로·서버로 복구' }),
  ).toBeInViewport();
  await expect(guide.getByText(/예약 상태를 확인할 수 없다면/)).toBeVisible();
  const manual = guide.locator('article.help-doc');
  await expect(manual).toContainText('프로젝트 폴더와 사용자 데이터 폴더 전체를 같은 시점에');
  const backup = manual.locator('li').filter({ hasText: '서비스를 중지한 상태에서' });
  await expect(backup).toContainText('작업 원장');
  await expect(backup).toContainText(/개인 키 파일.*제외합니다/);
  await expect(backup).toContainText(/인증서와 개인 키.*서비스 환경 파일.*따로 보관합니다/);
  await guide.close();
  await expect(region).toBeVisible();
  if (backups.history.length === 0) await expect(region).toContainText('아직 백업 기록이 없습니다');
  else {
    await expect(region.locator('table.backup-history tbody tr')).toHaveCount(
      backups.history.length,
    );
  }
  if (backups.schedule === 'inactive') await expect(region).toContainText('예약이 꺼져 있습니다');

  // 관리자는 설치 폴더와 서버 경로 승인을 본다
  const files = (await send(page, '/api/v2/server/pretrained')).value;
  expect(files.installDir).toBeTruthy();
  await page.goto('/admin/pretrained');
  await expect(page.getByRole('heading', { level: 1, name: '사전 학습 파일' })).toBeVisible();
  await expect(page.locator('.pretrained-card')).toHaveCount(files.items.length);

  // 구성원: 임시 비밀번호를 바꾼 뒤, 승인 정보는 읽기만 하고 승인·올리기는 거절된다
  const ctx = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  try {
    const member = await ctx.newPage();
    // 사전 학습을 켠 서버와 끈 서버를 모두 본다. 서버의 답에서 그 설정만 바꾼다.
    let enabled = true;
    await member.route('**/api/v2/server/pretrained', async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, json: { ...(await response.json()), enabled } });
    });
    const password = 'lantern ' + randomBytes(10).toString('hex');
    await login(member, username, temporary);
    await member.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await member.getByLabel('새 비밀번호 확인').fill(password);
    await member.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(member.getByRole('heading', { name: '오늘' })).toBeVisible();
    const seen = (await send(member, '/api/v2/server/pretrained')).value;
    expect(seen.installDir).toBeNull();
    expect(seen.items.every((i: { licenceNote: unknown }) => i.licenceNote === null)).toBe(true);
    for (const [path, method, body] of [
      ['/api/v2/server/pretrained/segnext_t/approval', 'POST', { licenceNote: '시험' }],
      ['/api/v2/server/pretrained/segnext_t/uploads', 'POST', { fileName: 'x.pth', sizeBytes: 10 }],
      ['/api/v2/server/backups', 'GET', undefined],
      ['/api/v2/server/admin-summary', 'GET', undefined],
    ] as const)
      expect((await send(member, path, method, body)).status, path).toBe(403);
    // 구성원에게는 누구에게 무엇을 요청할지 말하고 관리 화면 링크는 주지 않는다
    const missing = files.items.find((i: { state: string }) => i.state !== 'approved');
    const card = member.locator('.taskcard', {
      hasText: (missing ?? files.items[0]).task === 'detection' ? '불량 위치 검출' : '영역 분할',
    });
    const warning = member.getByTestId('pretrained-create-warning');
    if (missing) {
      await card.click();
      await expect(warning).toContainText('관리자에게 사전 학습 파일 등록을 요청하십시오');
      await expect(warning.getByRole('link')).toHaveCount(0);
    }
    enabled = false;
    await member.reload();
    await card.click();
    await expect(warning).toContainText('이 서버는 사전 학습 파일을 쓰지 않도록 설정되어 있습니다');
    await expect(warning).toContainText(
      '설치 관리자에게 서버 실행 설정에서 사전 학습을 켜도록 요청하십시오',
    );
    await expect(warning.getByRole('link')).toHaveCount(0);
  } finally {
    await ctx.close();
  }
});

test(
  '앞선 관리자의 라인 키 발급 거절은 공용 기기의 다음 로그인을 끊거나 발급을 되풀이하지 않는다',
  { tag: OPENED },
  async ({ page, browser }) => {
    test.setTimeout(55000);
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const label = () => 'trial-' + randomBytes(5).toString('hex');
    const pass = () => 'P6!' + randomBytes(15).toString('hex');
    const first = label(),
      second = label(),
      initial = pass(),
      temporary = pass();
    for (const [username, password] of [
      [first, initial],
      [second, temporary],
    ] as const) {
      const created = await send(page, '/api/session/users', 'POST', {
        username,
        password,
        administrator: username === first,
      });
      expect(created.status).toBe(200);
    }
    const project = await send(page, '/api/v2/projects', 'POST', {
      name: '장비 요청 대조 ' + label(),
      task: 'classification',
    });
    expect(project.status).toBe(201);
    const id = project.value.id;
    const person = await browser.newPage({
      baseURL: new URL(page.url()).origin,
      ignoreHTTPSErrors: true,
      viewport: { width: 1366, height: 768 },
    });
    let release!: () => void;
    const hold = new Promise<void>((resolve) => {
      release = resolve;
    });
    try {
      const change = async () => {
        const next = pass();
        await person.getByLabel('새 비밀번호', { exact: true }).fill(next);
        await person.getByLabel('새 비밀번호 확인', { exact: true }).fill(next);
        await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      };
      await login(person, first, initial);
      await change();
      await expect(person.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(first));
      await page.goto('/admin/users');
      const row = page.locator('.team-user-list').getByRole('row').filter({ hasText: first });
      await manage(row);
      await expect(row).toContainText('사용 중');
      await person.goto('/admin/line-keys?project=' + id);
      const issue = person.getByRole('button', { name: '키 발급', exact: true });
      await person.getByLabel('라인 키 이름', { exact: true }).fill('공정 확인');
      await expect(issue).toBeEnabled();
      const path = '/api/v2/projects/' + id + '/inference-keys';
      let refused = 0,
        writes = 0;
      await person.route('**' + path, async (route) => {
        if (route.request().method() !== 'POST') return route.continue();
        writes++;
        await row.getByRole('button', { name: '사용 중지', exact: true }).click();
        await confirmStop(page);
        await expect(row).toContainText('사용 중지됨');
        const response = await route.fetch();
        refused = response.status();
        await hold;
        await route.fulfill({ response });
      });
      await issue.click();
      await expect.poll(() => refused).toBe(401);
      await person.evaluate(() => window.dispatchEvent(new Event('focus')));
      // 같은 창에서 페이지를 다시 열지 않고 로그인해야 앞선 응답이 남아 있다.
      await person.locator('#login-user').fill(second);
      await person.locator('#login-password').fill(temporary);
      await person.getByRole('button', { name: '로그인', exact: true }).click();
      await expect(person.locator('.password-form')).toContainText(second);
      const result = person.waitForResponse(
        (r) => r.url().endsWith(path) && r.request().method() === 'POST',
      );
      release();
      expect(await (await result).finished()).toBeNull();
      await expect(person.locator('.password-form')).toContainText(second);
      await change();
      await expect(person.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(second));
      const notice = person.getByRole('alert').filter({ hasText: '앞선 로그인이 끝나' });
      await expect(notice).toContainText('변경 요청은 저장되지 않았습니다');
      await expect(notice).toContainText('본인의 작업이면 로그인 아이디와 대상을 확인');
      await expect(notice).not.toContainText(first);
      // 앞사람이 보던 라인 키 화면이 아니라 오늘에서 시작한다
      await expect(person).toHaveURL('/');
      const heading = person.getByRole('heading', { level: 1, name: '오늘', exact: true });
      await expect(heading).toBeVisible();
      for (const width of [390, 1366, 1920, 2560]) {
        await person.setViewportSize({ width, height: 768 });
        await expect(notice).toBeInViewport({ ratio: 1 });
        const box = (await notice.boundingBox())!;
        const title = (await heading.boundingBox())!;
        expect(box.y + box.height).toBeLessThanOrEqual(title.y);
        expect(
          await person.evaluate(() => document.documentElement.scrollWidth),
        ).toBeLessThanOrEqual(width);
      }
      await notice.getByRole('button', { name: '닫기' }).click();
      await expect(notice).toHaveCount(0);
      expect(writes).toBe(1);
      expect((await send(page, path)).value.items).toEqual([]);
      expect((await person.request.get('/api/v2/server/queue')).status()).toBe(403);
    } finally {
      release();
      await person.close();
      expect((await send(page, '/api/v2/projects/' + id, 'DELETE')).status).toBe(200);
    }
  },
);

test('관리자 본인의 재설정은 확인 전에는 저장하지 않고 완료하면 모든 로그인을 끝낸다', async ({
  page,
  browser,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const username = 'verify-' + randomBytes(5).toString('hex');
  const password = () => 'P6!' + randomBytes(15).toString('hex');
  const temporary = password(),
    own = password(),
    next = password();
  const created = await send(page, '/api/session/users', 'POST', {
    username,
    administrator: true,
    password: temporary,
  });
  expect(created.status).toBe(200);
  const origin = new URL(page.url()).origin;
  const setup = async () => {
    const guest = await browser.newPage({
      baseURL: origin,
      ignoreHTTPSErrors: true,
      viewport: { width: 1366, height: 768 },
    });
    await guest.goto('/admin/users');
    return guest;
  };
  const admin = await setup();
  const other = await setup();
  try {
    const signIn = async (win: Page, value: string) => {
      await win.locator('#login-user').fill(username);
      await win.locator('#login-password').fill(value);
      await win.getByRole('button', { name: '로그인', exact: true }).click();
    };
    await signIn(admin, temporary);
    await admin.getByLabel('새 비밀번호', { exact: true }).fill(own);
    await admin.getByLabel('새 비밀번호 확인').fill(own);
    await admin.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(admin.getByRole('heading', { name: '사용자 관리' })).toBeVisible();
    await signIn(other, own);
    await expect(other.getByRole('heading', { name: '사용자 관리' })).toBeVisible();
    let sent = 0;
    admin.on('request', (r) => {
      if (
        r.method() === 'PUT' &&
        new URL(r.url()).pathname === '/api/session/users/' + created.value.id + '/password'
      )
        sent++;
    });
    const row = admin.locator('.team-user-list tbody tr').filter({ hasText: username });
    await manage(row);
    const field = row.locator('input[type="password"]');
    const confirm = admin.getByRole('alertdialog');
    const cancel = confirm.getByRole('button', { name: '취소' });
    await field.fill(next);
    await row.getByRole('button', { name: '비밀번호 재설정' }).click();
    await expect(confirm).toContainText(username);
    await expect(confirm).toContainText('이 브라우저');
    await expect(confirm).toContainText('새 비밀번호로 다시 로그인해야 합니다.');
    await expect(confirm).toContainText('모든 기기');
    await expect(confirm).toContainText('비밀번호 변경');
    await expect(cancel).toBeFocused();
    const confirmation = confirm.getByLabel('새 비밀번호 확인');
    await confirmation.fill(next);
    await cancel.click();
    await expect(field).toBeEmpty();
    await expect(field).toBeFocused();
    await field.fill(next);
    await field.press('Enter');
    await expect(cancel).toBeFocused();
    await expect(confirmation).toBeEmpty();
    await admin.keyboard.press('Escape');
    await expect(field).toBeEmpty();
    expect(sent).toBe(0);
    expect((await other.request.get('/api/session/me')).status()).toBe(200);
    await field.fill(next);
    await field.press('Enter');
    const reset = confirm.getByRole('button', { name: '비밀번호 재설정' });
    await confirmation.fill(next + 'a');
    await reset.click();
    await expect(confirm.getByRole('alert')).toContainText('확인 입력이 다릅니다');
    await expect(confirmation).toBeFocused();
    await expect(confirmation).toHaveAttribute('aria-invalid', 'true');
    expect(sent).toBe(0);
    await confirmation.fill(next);
    await expect(confirm.getByRole('alert')).toHaveCount(0);
    await reset.click();
    await expect(admin.getByRole('button', { name: '로그인', exact: true })).toBeVisible();
    await expect(admin.getByRole('status')).toContainText('비밀번호를 재설정했습니다.');
    await expect(admin.getByRole('status')).toContainText('모든 기기');
    await expect(admin.getByRole('status')).not.toContainText('관리자 조치');
    expect(sent).toBe(1);
    expect((await other.request.get('/api/session/me')).status()).toBe(401);
    await signIn(admin, next);
    await expect(admin.getByRole('heading', { name: '사용자 관리' })).toBeVisible();
    await expect(admin.getByRole('heading', { name: '새 비밀번호 정하기' })).toHaveCount(0);
    // ‘오늘’로 이동한 뒤 재설정 결과를 받아도 서버에서 끝난 로그인을 화면에 남기지 않는다.
    const another = password();
    let resume!: () => void;
    const wait = new Promise<void>((resolve) => {
      resume = resolve;
    });
    let awaiting = false;
    await admin.route('**/api/session/users/' + created.value.id + '/password', async (route) => {
      awaiting = true;
      await wait;
      await route.continue();
    });
    // 다시 로그인한 화면에서는 줄의 `관리`가 접혀 있다
    await manage(row);
    await field.fill(another);
    await field.press('Enter');
    await confirmation.fill(another);
    await reset.click();
    try {
      await expect.poll(() => awaiting).toBe(true);
      await admin.locator('.brand').click();
      await expect(admin.getByRole('heading', { name: '오늘' })).toBeVisible();
    } finally {
      resume();
    }
    await expect(admin.getByRole('button', { name: '로그인', exact: true })).toBeVisible();
    await expect(admin.getByRole('status')).toContainText('비밀번호를 재설정했습니다.');
    expect(sent).toBe(2);
    expect((await admin.request.get('/api/session/me')).status()).toBe(401);
    await signIn(admin, another);
    await expect(admin.getByRole('heading', { name: '오늘' })).toBeVisible();
    await expect(admin.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(username));
  } finally {
    await admin.close();
    await other.close();
    expect(
      (await send(page, '/api/session/users/' + created.value.id, 'PATCH', { disabled: true }))
        .status,
    ).toBe(200);
  }
});

test('사용자 목록의 끝까지 읽고 저장 뒤 조회만 실패하면 저장을 반복하지 않는다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  await page.setViewportSize({ width: 1366, height: 768 });
  const username = 'verify-' + randomBytes(5).toString('hex');
  const target = (
    await send(page, '/api/session/users', 'POST', {
      username,
      password: 'Sample!' + randomBytes(12).toString('hex'),
    })
  ).value;
  const list = /\/api\/session\/users(?:\?.*)?$/;
  let unavailable = false,
    writes = 0;
  await page.route(list, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    if (unavailable) return route.abort('connectionreset');
    const response = await route.fetch({
      url: new URL('/api/session/users', page.url()).toString(),
    });
    const source = await response.json();
    const actual = source.users.find((user: { id: string }) => user.id === target.id);
    expect(actual).toBeDefined();
    const offset = Number(new URL(route.request().url()).searchParams.get('offset') ?? 0);
    const limit = Number(new URL(route.request().url()).searchParams.get('limit') ?? 100);
    const extra = Array.from({ length: 100 }, (_, index) => ({
      ...actual,
      id: 'row-' + index,
      username: 'row-' + index,
      display_name: index === 99 ? '마지막 검수 담당 '.repeat(6) : '목록 ' + index,
      sso_linked: index === 99,
      sso_identity: index === 99 ? '부품 확인 담당자 '.repeat(8) : null,
    }));
    await route.fulfill({
      response,
      json: { ...source, users: [...extra, actual].slice(offset, offset + limit) },
    });
  });
  await page.route('**/api/session/users/' + target.id, (route) => {
    if (route.request().method() === 'PATCH') {
      writes++;
      unavailable = true;
    }
    return route.continue();
  });
  await page.goto('/admin/users');
  await openNewUser(page);
  const rows = page.getByRole('table', { name: '사용자 목록' }).locator('tbody tr');
  await expect(rows).toHaveCount(101);
  const listPanel = page.getByRole('group', { name: '사용자 목록' });
  expect(await listPanel.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  const field = page.getByRole('searchbox', { name: '사용자 찾기' });
  await field.fill(username);
  await expect(rows).toHaveCount(1);
  await field.fill('');
  await expect(rows).toHaveCount(101);
  const row = rows.filter({ hasText: username });
  await manage(row);
  await row.getByRole('textbox').first().fill('검사 확인');
  await row.getByRole('button', { name: '이름 저장' }).click();
  await expect(page.getByText('변경 사항을 저장했습니다.')).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('사용자 목록을 불러오지 못했습니다');
  await expect(page.getByRole('alert')).toBeInViewport();
  await expect(page.getByText('변경 사항을 저장했습니다.')).toBeInViewport();
  await expect(page.getByRole('button', { name: '사용자 추가', exact: true })).toBeDisabled();
  expect(writes).toBe(1);
  unavailable = false;
  await page.getByRole('button', { name: '다시 시도' }).click();
  await expect(row).toContainText('검사 확인');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await field.fill('검사 확인');
  await expect(rows).toHaveCount(1);
  await field.fill('');
  await expect(rows).toHaveCount(101);
  expect(writes).toBe(1);
});

test('프로젝트 역할을 확인할 수 없으면 계정을 만들기 전에 다시 읽는다', async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const pattern = /\/api\/v2\/projects(?:\?.*)?$/;
  await page.route(pattern, (route) => route.abort('connectionreset'));
  await page.goto('/admin/users');
  await openNewUser(page);
  const form = page.locator('.team-add');
  const add = form.getByRole('button', { name: '사용자 추가', exact: true });
  await expect(form.getByRole('alert')).toContainText('프로젝트 목록을 불러오지 못했습니다');
  await expect(add).toBeDisabled();
  const id = form.getByLabel('로그인 아이디');
  await id.fill('temporary-' + randomBytes(5).toString('hex'));
  const value = await id.inputValue();
  await page.unroute(pattern);
  await form.getByRole('button', { name: '다시 시도' }).click();
  await expect(add).toBeEnabled();
  await expect(id).toHaveValue(value);
  await expect(form.getByRole('alert')).toHaveCount(0);
});

test('로그인 방식 조회와 계정 등록 방식을 구별하고 사내 계정 안내를 다시 연다', async ({
  page,
}) => {
  const path = '**/api/session/sign-in-options';
  await page.route(path, (r) => r.abort('connectionreset'));
  await page.goto('/admin/users');
  await expect(page.getByRole('alert')).toContainText('로그인 방법을 불러오지 못했습니다.');
  await expect(page.getByText('사내 계정으로 로그인하십시오.', { exact: false })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '로그인', exact: true })).toBeEnabled();
  await page.unroute(path);
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(
    page.getByRole('button', { name: '사내 계정으로 로그인', exact: true }),
  ).toBeVisible();
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호').fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(
    page.getByText('처음 신청한 사람은 관리자가 승인한 뒤 로그인할 수 있습니다.'),
  ).toBeVisible();
  const opening = page.waitForEvent('popup');
  await page.getByRole('link', { name: '설정과 계정 연결 방법' }).click();
  const guide = await opening;
  const h = guide.getByRole('heading', { name: '사내 계정 로그인', exact: true });
  await expect(h).toBeFocused();
  await expect(h).toBeInViewport();
  await guide.close();
});

test('이미 선택한 프로젝트가 사라지면 기존 역할과 입력을 보존하고 숨은 선택으로 계정을 만들지 않는다', async ({
  page,
}) => {
  const tag = randomBytes(5).toString('hex');
  const username = 'trial-' + tag;
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const make = async (name: string) => {
    const r = await send(page, '/api/v2/projects', 'POST', { name, task: 'classification' });
    expect(r.status).toBeLessThan(300);
    return r.value.id as string;
  };
  const gone = await make('이전 ' + tag);
  const stays = await make('계속 ' + tag);
  // 프로젝트 목록이 늦어도 사용자가 보고 있는 관리 단추가 아래로 밀리면 안 된다.
  const projects = /\/api\/v2\/projects(?:\?.*)?$/;
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(projects, async (route) => {
    await held;
    await route.continue();
  });
  const form = page.locator('.team-add');
  const directory = page.locator('.team-user-list');
  const position = () => directory.evaluate((el) => el.getBoundingClientRect().top + scrollY);
  let before: number;
  try {
    await page.goto('/admin/users', { waitUntil: 'domcontentloaded' });
    await expect(directory.getByRole('row').nth(1)).toBeVisible();
    await openNewUser(page);
    await expect(form.getByRole('status')).toBeVisible();
    await expect(form.getByRole('button', { name: '사용자 추가' })).toBeDisabled();
    await form.getByLabel('로그인 아이디').fill(username);
    before = await position();
  } finally {
    release();
  }
  await expect(form.locator('summary')).toBeVisible();
  await page.unroute(projects);
  expect(Math.abs((await position()) - before)).toBeLessThan(1);
  await expect(form.getByLabel('로그인 아이디')).toBeFocused();
  await form
    .getByLabel('비밀번호', { exact: true })
    .fill('Archive!' + randomBytes(12).toString('hex'));
  await form.locator('summary').filter({ hasText: '프로젝트별 역할 선택' }).click();
  const select = (name: string) => form.getByLabel('‘' + name + ' ' + tag + '’ 역할');
  await expect(select('이전')).toBeEnabled();
  await select('이전').selectOption('viewer');
  await select('계속').selectOption('inspector');
  const issued: Record<string, string>[] = [];
  const removed = await send(page, '/api/v2/projects/' + gone, 'DELETE');
  expect(removed.status).toBe(200);
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/session/users'))
      issued.push(request.postDataJSON().projectRoles);
  });
  const add = form.getByRole('button', { name: '사용자 추가', exact: true });
  await add.click();
  await expect(select('이전')).toHaveCount(0);
  await expect(form.getByRole('alert')).toContainText('목록에서 사라진 프로젝트');
  await expect(form).toContainText('남은 프로젝트 1개 · 사라진 프로젝트 1개');
  await expect(form).not.toContainText('역할을 정한 프로젝트 2개');
  await expect(add).toBeDisabled();
  await expect(form.getByLabel('로그인 아이디')).toHaveValue(username);
  await expect(select('계속')).toHaveValue('inspector');
  await expect(page.getByRole('row').filter({ hasText: username })).toHaveCount(0);
  await form.getByRole('button', { name: '사라진 프로젝트 선택 해제' }).click();
  await expect(form).toContainText('역할을 정한 프로젝트 1개');
  await add.click();
  await expect(page.getByRole('row').filter({ hasText: username })).toBeVisible();
  expect(issued).toEqual([{ [stays]: 'inspector', [gone]: 'viewer' }, { [stays]: 'inspector' }]);
});

test('새 계정에 적용할 역할은 동명 프로젝트도 구별하고 변경과 삭제를 각각 확인한다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const tag = randomBytes(5).toString('hex');
  const label = '조립 확인 ' + tag;
  const username = 'role-' + tag;
  const make = async (name: string) => {
    const r = await send(page, '/api/v2/projects', 'POST', {
      name,
      task: 'classification',
      teamDefaultRole: 'viewer',
    });
    expect(r.status).toBe(201);
    return r.value.id as string;
  };
  const first = await make(label);
  const other = await make(label);
  const gone = await make('이전 검사 ' + tag);
  for (let i = 0; i < 7; i++) await make('추가 검사 ' + tag + '-' + i);
  const path = (id: string) => '/api/v2/projects/' + id + '/access';
  const limit = (await send(page, path(other) + '?preview=assigned')).value.losingAccess;
  expect(
    (await send(page, path(other), 'PUT', { mode: 'assigned', losingAccess: limit })).status,
  ).toBe(200);
  await page.goto('/admin/users');
  await openNewUser(page);
  const form = page.locator('.team-add');
  const guideLink = form.getByRole('link', { name: '역할별 권한 보기 (새 탭)' });
  const opening = page.waitForEvent('popup');
  await guideLink.click();
  const guide = await opening;
  const heading = guide.getByRole('heading', { name: '역할별 권한', exact: true });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport();
  await guide.close();

  const add = form.getByRole('button', { name: '사용자 추가', exact: true });
  const pass = form.getByLabel('비밀번호', { exact: true });
  const id = form.getByLabel('로그인 아이디');
  await id.fill(username);
  await pass.fill('Linked!' + randomBytes(12).toString('hex'));
  const picker = form.locator('summary');
  await picker.click();
  const row = (key: string) => form.getByRole('row').filter({ hasText: label + ' · ' + key });
  await expect(row(first)).toContainText('기본 역할 · 보기 전용');
  await expect(row(other)).toContainText('접근 불가');
  await expect(row(other).getByRole('link')).toHaveAttribute(
    'href',
    '/p/' + other + '/settings#project-access',
  );
  await expect(row(other).getByRole('link')).toHaveAttribute('target', '_blank');
  const explicit = row(other).getByRole('combobox', {
    name: '‘' + label + ' · ' + other + '’ 역할',
  });
  await explicit.selectOption('inspector');
  await expect(row(other)).toContainText('개별 역할 · 검사자');
  await form.getByLabel('‘이전 검사 ' + tag + '’ 역할').selectOption('viewer');
  const search = form.getByRole('searchbox', { name: '역할을 정할 프로젝트 찾기' });
  let attempts = 0;
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/session/users')) attempts++;
  });
  await expect(search).toBeVisible();
  const list = form.locator('.team-add-roles-list');
  const more = form.getByRole('button', { name: '역할 표 전체 펼치기' });
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  expect(await list.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true);
  await search.fill(label);
  await expect(form.locator('tbody tr')).toHaveCount(2);
  await expect(more).toBeHidden();
  await expect(form.getByRole('status')).toContainText('검색 결과 밖에서 정한 역할 1개');
  await search.press('Enter');
  await expect(search).toBeFocused();
  await search.fill(other);
  await expect(form.locator('tbody tr')).toHaveCount(1);
  await expect(explicit).toHaveValue('inspector');
  await search.fill('없음-' + tag);
  await expect(form.getByRole('status')).toContainText('일치하는 프로젝트가 없습니다.');
  await expect(form.getByRole('status')).toContainText('검색 결과 밖에서 정한 역할 2개');
  await form.getByRole('button', { name: '전체 프로젝트 보기' }).click();
  await expect(search).toHaveValue('');
  await expect(search).toBeFocused();
  await expect(explicit).toHaveValue('inspector');
  await search.fill('추가 검사 ' + tag);
  await expect(form.locator('tbody tr')).toHaveCount(7);
  await more.focus();
  await more.press('Enter');
  const less = form.getByRole('button', { name: '역할 표 높이 줄이기' });
  await expect(less).toBeFocused();
  await expect(less).toHaveAttribute('aria-expanded', 'true');
  expect(await list.evaluate((el) => el.scrollHeight - el.clientHeight)).toBeLessThanOrEqual(1);
  await expect(form.getByRole('status')).toContainText('검색 결과 밖에서 정한 역할 2개');
  await less.click();
  await expect(more).toBeFocused();
  expect(await list.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true);
  await form.locator('tbody tr').last().getByRole('combobox').focus();
  await expect(form.locator('tbody tr').last()).toBeInViewport();
  expect(attempts).toBe(0);
  await picker.click();

  expect((await send(page, '/api/v2/projects/' + gone, 'DELETE')).status).toBe(200);
  expect(
    (await send(page, path(first), 'PUT', { mode: 'team', defaultRole: 'team', losingAccess: [] }))
      .status,
  ).toBe(200);
  const result = () =>
    page.waitForResponse(
      (r) => r.request().method() === 'POST' && r.url().endsWith('/api/session/users'),
    );
  const refused = result();
  await add.click();
  expect((await refused).status()).toBe(412);
  await form.getByRole('button', { name: '사라진 프로젝트 선택 해제' }).click();
  await expect(form.getByRole('alert')).toContainText(
    '프로젝트 목록이나 접근 설정이 바뀌었습니다.',
  );
  await expect(row(first)).toContainText('변경됨 · 기본 역할 · 팀원');
  await expect(form.locator('tbody tr').first()).toContainText(label + ' · ' + first);
  await expect(row(first).getByRole('combobox')).toBeInViewport({ ratio: 1 });
  await expect(form.getByRole('alert')).toContainText('추가되거나 변경된 프로젝트 1개');
  await expect(form.getByRole('alert')).toContainText('목록에서 사라진 프로젝트 1개');
  await expect(search).toHaveCount(0);
  expect(attempts).toBe(1);
  await expect(explicit).toHaveValue('inspector');
  await expect(id).toHaveValue(username);
  expect(await pass.evaluate((n) => (n as HTMLInputElement).value.length)).toBeGreaterThan(12);
  await expect(add).toBeDisabled();
  await expect(page.getByRole('row').filter({ hasText: username })).toHaveCount(0);
  await row(first).getByRole('combobox').selectOption('viewer');
  await form.getByRole('button', { name: '적용할 역할 확인 완료' }).click();
  await expect(form.getByRole('alert')).toHaveCount(0);
  await expect(search).toHaveValue('');
  const created = result();
  await add.click();
  const response = await created;
  expect(response.status()).toBe(200);
  const added = await response.json();
  for (const [key, role] of [
    [first, 'viewer'],
    [other, 'inspector'],
  ] as const) {
    const users = (await send(page, path(key))).value.users as {
      userId: string;
      role: string;
      usesDefault: boolean;
    }[];
    expect(users.find((u) => u.userId === added.id)).toMatchObject({ role, usesDefault: false });
  }
  await expect(page.getByRole('row').filter({ hasText: username })).toBeVisible();
  await expect.poll(async () => (await pass.inputValue()) === '').toBe(true);
  const receipt = page.locator('.team-user-update').getByRole('status');
  await expect(receipt).toContainText('‘' + username + '’ 추가 시 확인한 권한');
  await expect(receipt).toHaveCSS('white-space', 'pre-line');
  expect(await receipt.innerText()).toContain('\n‘' + username + '’');
  await expect(receipt).toContainText(/보기 전용 [1-9][\d,]*개/);
  await expect(receipt).toContainText(/검사자 [1-9][\d,]*개/);
  await expect(form.getByRole('combobox')).toHaveCount(0);
  await picker.click();
  await expect(explicit).toHaveValue('');
  await expect(row(other)).toContainText('접근 불가');
  await expect(search).toHaveValue('');
  expect(attempts).toBe(2);
});

test('프로젝트 목록을 못 읽은 첫 안내는 역할을 단정하지 않고 다시 읽은 뒤 실제 역할을 보여 준다', async ({
  page,
  browser,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
  const username = 'guide-' + randomBytes(6).toString('hex');
  const temporary = randomBytes(22).toString('hex');
  const created = await send(page, '/api/session/users', 'POST', { username, password: temporary });
  expect(created.status).toBe(200);
  const member = await browser.newPage({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  try {
    await login(member, username, temporary);
    const chosen = randomBytes(20).toString('hex');
    await member.getByLabel('새 비밀번호', { exact: true }).fill(chosen);
    await member.getByLabel('새 비밀번호 확인').fill(chosen);
    await member.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    const guide = member.getByRole('region', { name: /^처음 오셨습니다/ });
    await expect(guide).toBeVisible();
    const original = await guide.getByRole('heading').innerText();
    const list = /\/api\/v2\/projects(?:\?.*)?$/;
    await member.route(list, (route) => route.abort('connectionreset'));
    await member.reload();
    await expect(
      member.getByText('프로젝트 목록을 불러오지 못했습니다.', { exact: true }),
    ).toBeVisible();
    const retry = member.getByRole('button', { name: '다시 읽기', exact: true });
    await expect(retry).toBeEnabled();
    const alert = member.getByRole('alert').filter({ has: retry });
    const today = member.getByRole('heading', { name: '오늘', level: 1 });
    await expect
      .poll(async () => {
        const [message, title] = await Promise.all([alert.boundingBox(), today.boundingBox()]);
        return message && title ? message.y - title.y - title.height : -1;
      })
      .toBeGreaterThanOrEqual(16);

    await expect(guide).toHaveCount(0);
    await expect(member.getByText('아직 열 수 있는 프로젝트가 없습니다.')).toHaveCount(0);
    await member.unroute(list);
    await retry.click();
    await expect(guide.getByRole('heading')).toHaveText(original);
    await expect(retry).toHaveCount(0);
    await member.goto('/admin/users');
    await expect(
      member.getByRole('heading', { name: '관리자만 볼 수 있는 화면입니다' }),
    ).toBeVisible();
    await expect(member.locator('a.help-btn')).toHaveAttribute(
      'href',
      '/help/quick-start#' + encodeURIComponent('권한-요청'),
    );
  } finally {
    await member.close();
  }
});

test('다른 창에서 표시 이름을 바꾸면 최신 이름과 작성 중인 이름을 함께 보여 준다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const username = 'trial-' + randomBytes(5).toString('hex');
  const created = await send(page, '/api/session/users', 'POST', {
    username,
    password: 'T1!' + randomBytes(15).toString('hex'),
  });
  expect(created.status).toBe(200);
  await page.goto('/admin/users');
  const row = page.locator('.team-user-list').getByRole('row').filter({ hasText: username });
  await manage(row);
  const input = row.locator('input[name=display_name]');
  await input.fill('검사 담당');
  const other = await page.context().newPage();
  await other.goto('/admin/users');
  expect(
    (
      await send(other, '/api/session/users/' + created.value.id, 'PATCH', {
        display_name: '검사 책임',
        expected_display_name: username,
      })
    ).status,
  ).toBe(200);
  await row.getByRole('button', { name: '이름 저장' }).click();
  await expect(row.getByRole('alert')).toContainText('표시 이름이 바뀌었으므로');
  await expect(row.getByRole('rowheader')).toContainText('검사 책임');
  await expect(input).toHaveValue('검사 담당');
  await row.getByRole('button', { name: '이름 저장' }).click();
  await expect(row.getByRole('rowheader')).toContainText('검사 담당');
  await other.close();
});

test('입력 전에는 새로 읽은 표시 이름을 따르고 입력 중에는 처음 본 이름으로 저장을 요청한다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const username = 'trial-' + randomBytes(5).toString('hex');
  const created = await send(page, '/api/session/users', 'POST', {
    username,
    password: 'T1!' + randomBytes(15).toString('hex'),
  });
  expect(created.status).toBe(200);
  await page.goto('/admin/users');
  const row = page.locator('.team-user-list').getByRole('row').filter({ hasText: username });
  await manage(row);
  const input = row.locator('input[name=display_name]');
  await expect(input).toHaveValue(username);
  const other = await page.context().newPage();
  await other.goto('/admin/users');
  const path = '/api/session/users/' + created.value.id;
  const rename = async (before: string, after: string) => {
    const result = await send(other, path, 'PATCH', {
      display_name: after,
      expected_display_name: before,
    });
    expect(result.status).toBe(200);
    await page.getByRole('button', { name: '목록 새로 고침' }).click();
    await expect(row.getByRole('rowheader')).toContainText(after);
  };
  const save = async () => {
    const response = page.waitForResponse(
      (r) => r.url().endsWith(path) && r.request().method() === 'PATCH',
    );
    await row.getByRole('button', { name: '이름 저장' }).click();
    return response;
  };
  await rename(username, '검사 책임');
  await expect(input).toHaveValue('검사 책임');
  expect((await save()).status()).toBe(200);
  await expect(input).toBeEnabled();
  await expect(row.getByRole('rowheader')).toContainText('검사 책임');
  await input.fill('검사 담당');
  await rename('검사 책임', '현장 책임');
  await expect(input).toHaveValue('검사 담당');
  expect((await save()).status()).toBe(409);
  await expect(row.getByRole('alert')).toContainText('표시 이름이 바뀌었으므로');
  await expect(input).toHaveValue('검사 담당');
  expect((await save()).status()).toBe(200);
  await expect(row.getByRole('rowheader')).toContainText('검사 담당');
  await other.close();
});
