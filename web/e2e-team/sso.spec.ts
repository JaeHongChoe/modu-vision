import { expect, test, type Browser, type Page } from '@playwright/test';
import { manage, openNewUser } from './users';
import { randomBytes } from 'node:crypto';
import { join } from 'node:path';

// 사내 계정 로그인(OIDC). scripts/team-e2e.sh가 이 서버의 127.0.0.1에 시험용 신원 제공자를 띄운다.
// 팀 서버(localhost)와 다른 사이트이므로 SameSite 쿠키가 실제 배치처럼 동작한다.
// 새 사내 계정은 승인 대기(MODU_OIDC_NEW_ACCOUNTS=approve)로 만들어진다. 시험 계정이 남는다.
test.skip(
  !process.env.MV_TEAM_TEST_PASSWORD || !process.env.MODU_OIDC_ISSUER,
  'Requires a dedicated team test install with the test identity provider.',
);

const ADMIN = () => process.env.MV_TEAM_TEST_PASSWORD!;
const SSO = '사내 계정으로 로그인';

async function login(page: Page, username: string, password: string) {
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

/** 시험용 신원 제공자의 로그인 화면에서 사용자를 정하고 허락하거나 취소한다 */
async function provider(page: Page, user: string, allow = true) {
  await expect(page.getByRole('heading', { name: '시험용 신원 제공자' })).toBeVisible();
  expect(new URL(page.url()).hostname).toBe('127.0.0.1');
  await page.getByLabel('사용자').fill(user);
  await page.getByRole('button', { name: allow ? '로그인' : '취소', exact: true }).click();
}

async function fresh(browser: Browser, origin: string) {
  const context = await browser.newContext({ baseURL: origin, ignoreHTTPSErrors: true });
  return { context, page: await context.newPage() };
}

const me = (page: Page) =>
  page.evaluate(async () => {
    const r = await fetch('/api/session/me');
    return { status: r.status, body: r.ok ? await r.json() : null };
  });

test('사내 계정: 취소, 승인 대기, 관리자 승인 뒤 로그인. 관리자는 자동으로 생기지 않는다', async ({
  page,
  browser,
}) => {
  const person = 'sso-' + randomBytes(3).toString('hex');
  await page.goto('/admin/users');
  const origin = new URL(page.url()).origin;
  // 로그인 화면: 비밀번호 로그인 아래 "또는"과 사내 계정 단추
  await expect(page.getByRole('separator', { name: '또는' })).toBeVisible();
  await expect(page.getByRole('button', { name: SSO })).toBeVisible();
  await expect(
    page.getByText('사내 계정으로 로그인하거나, 관리자가 만든 아이디와 비밀번호로'),
  ).toBeVisible();

  const { context, page: guest } = await fresh(browser, origin);
  try {
    await guest.goto('/?view=line');
    // 신원 제공자에서 취소하면 로그인 화면으로 돌아와 그렇게 말한다
    await guest.getByRole('button', { name: SSO }).click();
    await provider(guest, person, false);
    await expect(guest.getByRole('alert')).toHaveText('사내 계정 로그인을 취소했습니다.');
    expect(new URL(guest.url()).search).not.toContain('sso_error');

    // 처음 온 사내 계정은 사용할 수 없는 신청 계정이 된다
    await guest.getByRole('button', { name: SSO }).click();
    await provider(guest, person);
    await expect(guest.getByRole('alert')).toContainText('계정 사용 신청을 받았습니다.');
    expect((await me(guest)).status).toBe(401);
    // 승인 전에는 다시 와도 들어가지 못한다
    await guest.getByRole('button', { name: SSO }).click();
    await provider(guest, person);
    await expect(guest.getByRole('alert')).toContainText('관리자가 사용자 관리에서 승인하면');

    // 비밀번호 로그인은 그대로 된다. 관리자가 신청 계정을 승인한다
    await login(page, 'admin', ADMIN());
    await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: '로그인 방식' })).toBeVisible();
    const row = page.getByRole('row').filter({ hasText: person });
    await expect(row).toContainText('시험 ' + person);
    await expect(row).toContainText('승인 대기 (사내 계정 신청)');
    await page.goto('/admin');
    const pendingSummary = page.locator('[aria-labelledby="summary-users"]');
    await expect(pendingSummary).toContainText(/사내 계정 승인 대기 [1-9][0-9]*명/);
    await expect(pendingSummary).toContainText('확인 필요');
    await page.goto('/admin/users');
    await expect(row).toContainText('승인 대기 (사내 계정 신청)');
    await expect(row).toContainText('사내 계정');
    await expect(row).toContainText('일반 사용자');
    await expect(page.getByText('서버 관리자가 되지 않습니다.', { exact: false })).toBeVisible();
    // 비어 있는 성공 응답을 승인으로 볼 수 없다. 신청은 그대로 남고 조회만 다시 한다.
    let intercepted = 0;
    const update = row.locator('.team-user-update');
    const reload = update.getByRole('button', { name: '목록 새로 고침' });
    await page.route(
      '**/api/session/users/*',
      async (route) => {
        expect(route.request().method()).toBe('PATCH');
        intercepted++;
        await route.fulfill({ status: 200, json: {} });
      },
      { times: 1 },
    );
    await row.getByRole('button', { name: '승인', exact: true }).click();
    await expect(update.getByRole('alert')).toContainText('승인 여부를 확인하십시오.');
    await expect(update).not.toContainText('저장했습니다.');
    await expect(row.getByRole('button', { name: '승인', exact: true })).toBeDisabled();
    await reload.click();
    await expect(page.getByRole('status').filter({ hasText: person })).toContainText(
      '변경을 다시 요청하지 않았습니다.',
    );
    await expect(row).toContainText('승인 대기 (사내 계정 신청)');
    expect(intercepted).toBe(1);

    await row.getByRole('button', { name: '승인', exact: true }).click();
    await expect(row).toContainText('사용 중');
    await expect(row).not.toContainText('승인 대기');

    // 승인 뒤에는 사내 계정으로 들어가고, 보던 경로로 돌아온다. 관리자 권한은 없다
    await guest.getByRole('button', { name: SSO }).click();
    await provider(guest, person);
    await expect(guest.getByLabel(/계정 메뉴/)).toBeVisible();
    expect(new URL(guest.url()).search).toBe('?view=line');
    const signedIn = await me(guest);
    expect(signedIn.status).toBe(200);
    expect(signedIn.body).toMatchObject({
      username: person,
      sso_linked: true,
      password_login: false,
    });
    expect(Boolean(signedIn.body.administrator)).toBe(false);
    const tab = await guest.context().newPage();
    await tab.goto('/admin/users');
    await expect(tab.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
    await expect(tab).toHaveURL('/');
    await tab.close();
    // 비밀번호가 없는 계정: 비밀번호 바꾸기와 연결 해제가 메뉴에 없다. 연결된 사내 계정 이름은 보인다
    await guest.getByLabel(/계정 메뉴/).click();
    await expect(guest.getByText('사내 계정 연결됨')).toBeVisible();
    await expect(guest.locator('.sso-identity')).toHaveText(person);
    await expect(guest.getByRole('link', { name: '비밀번호 변경' })).toHaveCount(0);
    await expect(guest.getByRole('button', { name: '연결 해제' })).toHaveCount(0);
    const admin = await guest.evaluate(async () => (await fetch('/api/session/users')).status);
    expect(admin).toBe(403);

    // 주소로 비밀번호 바꾸기 화면에 와도 현재 비밀번호를 묻지 않고, 비밀번호가 없다고 말한다
    await guest.goto('/account/password');
    await expect(
      guest.getByRole('heading', { name: '이 계정에는 비밀번호가 없습니다' }),
    ).toBeVisible();
    await expect(guest.getByLabel('현재 비밀번호')).toHaveCount(0);
    const methods = guest.locator('.account-facts');
    await expect(methods).toContainText('없음');
    await expect(methods).toContainText('연결됨 · ' + person);
    // 화면을 거치지 않은 요청도 같은 까닭으로 거절된다
    const direct = await guest.evaluate(async () => {
      const csrf = document.cookie.split('; ').find((c) => c.startsWith('__Host-mv-csrf='));
      const r = await fetch('/api/session/password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: JSON.stringify({
          current_password: 'anything at all',
          new_password: 'harbour lamp seven violet',
        }),
      });
      return { status: r.status, body: await r.json() };
    });
    expect(direct.status).toBe(409);
    expect(JSON.stringify(direct.body)).toContain('password_not_set');

    // 관리자의 사용자 목록: 어느 사내 계정이 연결됐는지 보이고, 해제 전에 확인을 받는다
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.reload();
    await manage(row);
    await expect(row).toContainText('연결: ' + person);
    await expect(row.locator('form')).toHaveCount(2);
    for (const form of await row.locator('form').all()) {
      await expect(form.locator('input')).toBeVisible();
      await expect(form.locator('button')).toBeVisible();
      const { offset, gap } = await form.evaluate((el) => {
        const field = el.querySelector('input')!.getBoundingClientRect();
        const action = el.querySelector('button')!.getBoundingClientRect();
        return { offset: Math.abs(field.y - action.y), gap: action.left - field.right };
      });
      expect(offset).toBeLessThan(3);
      expect(gap).toBeGreaterThanOrEqual(0);
    }
    await row.getByRole('button', { name: '사내 계정 연결 해제' }).click();
    const confirm = page.getByRole('alertdialog');
    await expect(confirm).toContainText(`‘${person}’`);
    await expect(confirm).toContainText('이 계정에는 비밀번호가 없습니다.');
    await confirm.getByRole('button', { name: '취소' }).click();
    await expect(confirm).toHaveCount(0);
    await expect(row).toContainText('연결: ' + person);
    await page.route(
      '**/api/session/users/*/sso',
      async (route) => {
        expect(route.request().method()).toBe('DELETE');
        intercepted++;
        await route.fulfill({ status: 200, json: { unlinked: false, user_id: signedIn.body.id } });
      },
      { times: 1 },
    );
    await row.getByRole('button', { name: '사내 계정 연결 해제' }).click();
    await confirm.getByRole('button', { name: '연결 해제' }).click();
    await expect(update.getByRole('alert')).toContainText('사내 계정 연결 여부를 확인하십시오.');
    await expect(update).not.toContainText('사내 계정 연결을 해제했습니다.');
    await reload.click();
    await expect(page.getByRole('status').filter({ hasText: person })).toContainText(
      '변경을 다시 요청하지 않았습니다.',
    );
    await expect(row).toContainText('연결: ' + person);
    expect(intercepted).toBe(2);

    await row.getByRole('button', { name: '사내 계정 연결 해제' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '연결 해제' }).click();
    await expect(page.getByRole('alertdialog')).toHaveCount(0);
    await expect(row).not.toContainText('연결: ');
    await expect(row).toContainText('로그인 방법 없음');
    await page.goto('/admin');
    const accountSummary = page.locator('[aria-labelledby="summary-users"]');
    await expect(accountSummary).toContainText('로그인 방법 없음 1명');
    await expect(accountSummary).toContainText('확인 필요');
    await page.goto('/admin/users');
    await manage(row);
    await expect(row).toContainText('임시 비밀번호 필요');
    await guest.reload();
    await expect(guest.locator('.account-password')).toContainText('로그인할 방법이 없습니다.');
    await expect(guest.locator('.account-password')).not.toContainText(
      '로그인은 사내 계정으로 합니다.',
    );
    await guest.getByLabel(/계정 메뉴/).click();
    await expect(guest.getByRole('button', { name: '사내 계정 연결', exact: true })).toHaveCount(0);
    await row.getByLabel(/새 비밀번호/).fill('K!' + randomBytes(16).toString('hex'));
    await row.getByRole('button', { name: '비밀번호 재설정' }).click();
    await expect(row).toContainText('임시 비밀번호');
    await expect(row).not.toContainText('로그인 방법 없음');
    await expect(row.getByRole('cell', { name: '비밀번호', exact: true })).toBeVisible();
    await page.goto('/admin');
    await expect(accountSummary).toContainText('임시 비밀번호 변경 대기');
    await expect(accountSummary).not.toContainText('로그인 방법 없음');
  } finally {
    await context.close();
  }
});

test('사용이 허용된 계정의 사내 계정 신청을 승인할 때 사용을 중지하지 않는다', async ({
  page,
  browser,
}) => {
  const person = 'sso-' + randomBytes(6).toString('hex');
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin');
  const { context, page: guest } = await fresh(browser, new URL(page.url()).origin);
  try {
    await guest.goto('/');
    await guest.getByRole('button', { name: SSO }).click();
    await provider(guest, person);
    await expect(guest.getByRole('alert')).toContainText('계정 사용 신청을 받았습니다.');
    // 이전 설치에서 사용만 허용한 상태로 읽는다. 실제 승인은 팀 서버가 처리한다.
    await page.route('**/api/v2/server/admin-summary*', async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const users = {
        ...data.users,
        enabledApprovalPending: 1,
        approvalPending: 0,
        disabled: 0,
        active: data.users.total,
      };
      await route.fulfill({ response, json: { ...data, users } });
    });
    await page.route(/\/api\/session\/users(?:\?.*)?$/, async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      for (const user of data.users)
        if (user.username === person && user.sso_pending) user.disabled = 0;
      await route.fulfill({ response, json: data });
    });
    await login(page, 'admin', ADMIN());
    const summary = page.locator('[aria-labelledby="summary-users"]');
    await expect(summary).toContainText('사용 허용 계정 중 사내 계정 승인 대기 1명');
    await expect(summary).toContainText('확인 필요');
    await expect(summary).not.toContainText('사용 중지');
    await page.goto('/admin/users');
    const row = page.getByRole('row').filter({ hasText: person });
    await manage(row);
    await expect(row).toContainText('사용 허용');
    await expect(row).toContainText('사내 계정 승인 대기');
    const identity = row.locator('.sso-identity');
    await expect(identity).toContainText(person);
    expect(
      await identity.evaluate((el) => {
        const r = document.createRange();
        r.selectNodeContents(el);
        return new Set([...r.getClientRects()].map((a) => Math.round(a.top))).size;
      }),
    ).toBe(1);
    await expect(row.getByRole('button', { name: '사용 중지', exact: true })).toBeEnabled();
    const update = page.waitForRequest(
      (r) => r.method() === 'PATCH' && r.url().includes('/api/session/users/'),
    );
    await row.getByRole('button', { name: '승인', exact: true }).click();
    expect((await update).postDataJSON()).toEqual({ disabled: false });
    await expect(row).toContainText('사용 중');
    await expect(row).not.toContainText('승인 대기');
    await guest.getByRole('button', { name: SSO }).click();
    await provider(guest, person);
    await expect(guest.getByLabel(/계정 메뉴/)).toBeVisible();
    expect((await me(guest)).body).toMatchObject({
      username: person,
      sso_pending: false,
      administrator: 0,
    });
  } finally {
    await context.close();
  }
});

test('비밀번호 계정에 사내 계정을 연결하고, 연결한 사내 계정으로 로그인한 뒤 연결을 해제한다', async ({
  page,
  browser,
}) => {
  const member = 'linked-' + randomBytes(3).toString('hex');
  const identity = 'corp-' + randomBytes(3).toString('hex');
  const temporary = 'harbour ' + randomBytes(6).toString('hex');
  const own = 'lantern ' + randomBytes(6).toString('hex');
  await page.goto('/admin/users');
  const origin = new URL(page.url()).origin;
  await login(page, 'admin', ADMIN());
  await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
  await openNewUser(page);
  await page.getByLabel('로그인 아이디').fill(member);
  await page.getByLabel('표시 이름', { exact: true }).fill('연결 시험');
  await page.getByLabel('비밀번호', { exact: true }).fill(temporary);
  await page.getByRole('button', { name: '사용자 추가' }).click();
  const row = page.getByRole('row').filter({ hasText: member });
  await expect(row).toContainText('비밀번호');

  const { context, page: person } = await fresh(browser, origin);
  try {
    await person.goto('/');
    await login(person, member, temporary);
    await person.getByLabel('새 비밀번호', { exact: true }).fill(own);
    await person.getByLabel('새 비밀번호 확인').fill(own);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();

    // 계정 메뉴에서 연결: 신원 제공자를 거쳐 같은 화면으로 돌아와 연결했다고 말한다
    // 다른 로그인 방법을 더하는 일이므로 비밀번호를 다시 묻는다. 틀리면 신원 제공자로 가지 않는다
    await person.getByLabel(/계정 메뉴/).click();
    await person.getByRole('button', { name: '사내 계정 연결' }).click();
    const current = person.getByLabel('현재 비밀번호');
    await expect(current).toBeFocused();
    await expect(
      person.getByText('본인 확인을 위해 비밀번호를 다시 입력하십시오.', { exact: false }),
    ).toBeVisible();
    // 이동하면 물을 수 없는 초안이 이 창과 다른 창에 있을 수 있다
    await expect(person.locator('#link-password-note')).toContainText(
      '이 창이나 다른 창에 서버에 저장하지 않은 초안이 있을 수 있습니다.',
    );
    if (process.env.MV_CAPTURE_DIR)
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await person.setViewportSize({ width, height });
        await person.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `sso-link-${width}.png`),
        });
      }
    const submit = person.getByRole('button', { name: '사내 계정 연결' });
    await expect(submit).toBeDisabled();
    await current.fill(temporary);
    await submit.click();
    await expect(person.getByRole('alert')).toContainText('현재 비밀번호가 맞지 않습니다.');
    expect(new URL(person.url()).origin).toBe(origin);
    expect((await me(person)).body).toMatchObject({ username: member, sso_linked: false });
    await current.fill(own);
    await submit.click();
    // 연결은 신원 제공자에서 다시 로그인한 직후여야 한다 (prompt=login, max_age)
    await expect(person.getByText('다시 로그인하십시오 (prompt=login)')).toBeVisible();
    const asked = new URL(person.url()).searchParams;
    expect(asked.get('prompt')).toBe('login');
    expect(Number(asked.get('max_age'))).toBeGreaterThan(0);
    await provider(person, identity);
    await expect(
      person.getByRole('status').filter({ hasText: '사내 계정을 연결했습니다.' }),
    ).toBeVisible();
    expect(new URL(person.url()).search).not.toContain('sso=');
    expect((await me(person)).body).toMatchObject({ username: member, sso_linked: true });

    // 비밀번호로 로그인해도 첫 화면부터 연결된 계정이 보여야 한다.
    await person.getByLabel(/계정 메뉴/).click();
    await person.getByRole('button', { name: '로그아웃', exact: true }).click();
    await login(person, member, own);
    await person.getByLabel(/계정 메뉴/).click();
    await expect(person.locator('.account-menu .sso-identity')).toHaveText(identity);
    await expect(person.getByRole('button', { name: '사내 계정 연결', exact: true })).toHaveCount(
      0,
    );
    await person.getByRole('link', { name: '비밀번호 변경' }).click();
    await expect(person.locator('.account-facts')).toContainText('연결됨 · ' + identity);

    // 로그아웃한 뒤 사내 계정으로 들어가면 같은 계정이다
    await person.getByLabel(/계정 메뉴/).click();
    await person.getByRole('button', { name: '로그아웃', exact: true }).click();
    await person.getByRole('button', { name: SSO }).click();
    // 그냥 로그인할 때는 다시 로그인하라고 요구하지 않는다
    await expect(person.getByRole('heading', { name: '시험용 신원 제공자' })).toBeVisible();
    expect(new URL(person.url()).searchParams.get('prompt')).toBeNull();
    await expect(person.getByText('다시 로그인하십시오 (prompt=login)')).toHaveCount(0);
    await provider(person, identity);
    await expect(person.getByLabel(/계정 메뉴/)).toBeVisible();
    expect((await me(person)).body).toMatchObject({
      username: member,
      sso_linked: true,
      password_login: true,
      sso_identity: identity,
    });
    await page.reload();
    await expect(row).toContainText('비밀번호, 사내 계정');
    await expect(row).toContainText('연결: ' + identity);
    // 내 계정 화면: 로그인 방법에 연결된 사내 계정이 보이고, 비밀번호 바꾸기 양식은 그대로 있다
    await person.goto('/account/password');
    await expect(person.locator('.account-facts')).toContainText('연결됨 · ' + identity);
    await expect(person.getByLabel('현재 비밀번호')).toBeVisible();
    await person.goto('/');

    // 비밀번호가 있는 계정은 스스로 연결을 해제할 수 있다
    await person.getByLabel(/계정 메뉴/).click();
    await expect(person.getByText('사내 계정 연결됨')).toBeVisible();
    const unlink = person.getByRole('button', { name: '연결 해제' });
    const refused = person.locator('.account-options').getByRole('alert');
    for (const { status, json, note } of [
      { status: 507, json: { code: 'disk_nearly_full' }, note: '서버 관리자에게' },
      { status: 500, json: {}, note: '결과를 확인하지 못했습니다.' },
      { status: 200, json: { unlinked: false }, note: '결과를 확인하지 못했습니다.' },
      { status: 409, json: { code: 'sso_not_linked' }, note: '이미 해제' },
      { status: 409, json: { code: 'password_required' }, note: '비밀번호가 없는' },
    ]) {
      await person.route('**/api/session/sso/link', (route) => route.fulfill({ status, json }), {
        times: 1,
      });
      await unlink.click();
      await expect(refused).toContainText('해제');
      await expect(refused).toContainText(note);
      if (json.code !== 'password_required')
        await expect(refused).not.toContainText('비밀번호가 없는');
      await expect(refused.getByRole('link')).toHaveCount(0);
      expect(await refused.evaluate((p) => p.previousElementSibling?.textContent)).toBe(
        '연결 해제',
      );
      await expect(unlink).toBeFocused();
      expect((await me(person)).body).toMatchObject({
        username: member,
        sso_linked: true,
        password_login: true,
      });
    }
    // 해제하면 화면을 다시 읽는다. 다시 연 메뉴에는 연결 단추가 돌아온다
    await Promise.all([
      person.waitForEvent('load'),
      person.getByRole('button', { name: '연결 해제' }).click(),
    ]);
    await person.getByLabel(/계정 메뉴/).click();
    await expect(person.getByRole('button', { name: '사내 계정 연결' })).toBeVisible();
    expect((await me(person)).body).toMatchObject({ username: member, sso_linked: false });
    await person.getByLabel(/계정 메뉴/).click();

    // 연결을 해제한 사내 계정은 이제 새 신청이 된다(다른 계정에 붙지 않는다)
    await person.getByLabel(/계정 메뉴/).click();
    await person.getByRole('button', { name: '로그아웃', exact: true }).click();
    await person.getByRole('button', { name: SSO }).click();
    await provider(person, identity);
    await expect(person.getByRole('alert')).toContainText('계정 사용 신청을 받았습니다.');
  } finally {
    await context.close();
  }
});

test('로그인 상태를 읽지 못하면 로그아웃으로 단정하지 않고 같은 경로에서 읽기만 다시 한다', async ({
  page,
}) => {
  await page.goto('/');
  await login(page, 'admin', ADMIN());
  await expect(page.getByLabel(/계정 메뉴/)).toBeVisible();
  let reads = 0,
    logins = 0;
  page.on('request', (r) => {
    if (r.url().endsWith('/api/session/login')) logins++;
  });
  await page.route('**/api/session/me?optional=1', (route) => {
    reads++;
    if (reads === 1) return route.fulfill({ status: 507, body: '' });
    if (reads === 2) return route.abort();
    return route.continue();
  });
  await page.goto('/admin/users');
  const alert = page.getByRole('alert');
  const retry = page.getByRole('button', { name: '다시 시도' });
  await expect(alert).toContainText('저장 공간');
  await expect(page.getByLabel('비밀번호', { exact: true })).toHaveCount(0);
  await retry.click();
  await expect(alert).toContainText('로그인 상태를 확인하지 못했습니다.');
  await expect(alert).not.toContainText('저장 공간');
  await expect(page.getByLabel('로그인 아이디')).toHaveCount(0);
  await retry.click();
  await expect(page.getByRole('heading', { name: '사용자 관리', level: 1 })).toBeVisible();
  expect(reads).toBe(3);
  expect(logins).toBe(0);
});

test('사내 계정 로그인 중 저장 공간이 부족하면 관리자를 안내하고 비밀번호 로그인을 유지한다', async ({
  page,
}) => {
  await page.goto('/?sso_error=disk_nearly_full');
  await expect(page.getByRole('alert')).toContainText('저장 공간');
  await expect(page.getByRole('alert')).toContainText('서버 관리자에게');
  await expect(page.getByRole('button', { name: SSO })).toBeVisible();
  await login(page, 'admin', ADMIN());
  await expect(page.getByLabel(/계정 메뉴/)).toBeVisible();
  await expect(page.locator('.session-bars [role=alert]')).toHaveCount(0);

  // 이미 로그인한 상태에서 사내 계정을 연결하다가 같은 사유로 돌아오면 연결부터 확인한다.
  await page.goto('/?sso_error=disk_nearly_full');
  const error = page.locator('.session-bars [role=alert]');
  await expect(error).toContainText('연결 결과를 확인하지 못했습니다.');
  await expect(error).toContainText('설치 관리자');
  await expect(error.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
    'href',
    '/admin/storage',
  );
  await error.getByRole('button', { name: '닫기' }).click();
  await expect(error).toHaveCount(0);
});

test('새 비밀번호 정하기에서 로그아웃을 확인하지 못하면 입력을 지우고 다시 종료할 수 있다', async ({
  page,
  browser,
}) => {
  const member = 'temporary-' + randomBytes(4).toString('hex');
  const temporary = 'TK!' + randomBytes(15).toString('hex'),
    own = 'EK!' + randomBytes(15).toString('hex');
  await page.goto('/admin/users');
  const origin = new URL(page.url()).origin;
  await login(page, 'admin', ADMIN());
  await expect(page.getByRole('heading', { name: '사용자 관리', level: 1 })).toBeVisible();
  await openNewUser(page);
  await page.locator('#new-user').fill(member);
  await page.locator('#new-password').fill(temporary);
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(page.getByRole('row').filter({ hasText: member })).toContainText('임시 비밀번호');
  const { context, page: person } = await fresh(browser, origin);
  try {
    await person.goto('/');
    await login(person, member, temporary);
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    await expect(person.getByLabel('임시 비밀번호')).toHaveCount(0);
    await person.setViewportSize({ width: 1366, height: 768 });
    // 종료를 확인하지 못해도 본인 확인 입력과 새 비밀번호를 다음 사람에게 남기지 않는다.
    await person.getByLabel('새 비밀번호', { exact: true }).fill(own);
    await person.getByLabel('새 비밀번호 확인').fill(own);
    await person.route(
      '**/api/session/logout',
      (route) => route.fulfill({ status: 507, body: '' }),
      { times: 1 },
    );
    await person.getByRole('button', { name: '로그아웃', exact: true }).click();
    await expect(person.getByRole('alert')).toContainText('로그아웃');
    await expect(person.getByRole('alert')).toContainText('서버 관리자에게');
    const exit = person.getByRole('button', { name: '로그아웃', exact: true });
    await expect(exit).toBeFocused();
    await expect(person.locator('.login-brand')).toBeInViewport({ ratio: 1 });
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeInViewport({
      ratio: 1,
    });
    await expect(exit).toBeInViewport({ ratio: 1 });
    await expect(person.getByRole('alert')).toBeInViewport({ ratio: 1 });
    await expect(person.getByLabel('임시 비밀번호')).toBeVisible();
    expect(
      await person
        .locator('.password-form input[type=password]')
        .evaluateAll((fields) =>
          fields.every((field) => field instanceof HTMLInputElement && field.value.length === 0),
        ),
    ).toBe(true);
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    expect((await me(person)).body).toMatchObject({
      username: member,
      password_change_required: true,
    });
    await exit.press('Enter');
    await expect(person.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
    expect((await me(person)).status).toBe(401);
  } finally {
    await context.close();
  }
});

test('로그아웃을 확인할 수 없으면 계정 메뉴에서 범위와 원인을 알리고 늦은 응답도 놓치지 않는다', async ({
  page,
}) => {
  await page.goto('/');
  await login(page, 'admin', ADMIN());
  const menu = page.locator('.account-options');
  const trigger = page.getByLabel(/계정 메뉴/);
  await trigger.click();
  const local = menu.getByRole('button', { name: '로그아웃', exact: true });
  const all = menu.getByRole('button', { name: '모든 기기에서 로그아웃' });
  const failure = menu.getByRole('alert');
  const requests: string[] = [];
  let resume!: () => void;
  const held = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route('**/api/session/logout*', async (route) => {
    const url = new URL(route.request().url());
    requests.push(url.search);
    switch (requests.length) {
      case 1:
        return route.fulfill({ status: 507, body: '' });
      case 2:
        return route.abort();
      case 3:
        await held;
        return route.fulfill({ json: {} });
      default:
        return route.continue();
    }
  });
  await local.click();
  await expect(failure).toContainText('이 기기');
  await expect(failure).toContainText('로그아웃');
  await expect(failure).toContainText('설치 관리자');
  await expect(failure.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
    'href',
    '/admin/storage',
  );
  expect(await failure.getByRole('link').evaluate((el) => el.getClientRects().length)).toBe(1);
  await expect(local).toBeFocused();
  await all.click();
  await expect(failure).toContainText('모든 기기');
  await expect(failure).toContainText('로그아웃');
  await expect(failure).not.toContainText('저장 공간');
  await expect(all).toBeFocused();
  await all.press('Enter');
  await expect(all).toHaveAttribute('aria-busy', 'true');
  await expect(menu.getByRole('status')).toContainText('모든 기기에서 로그아웃하는 중');
  await expect(menu.getByRole('button', { name: '사내 계정 연결', exact: true })).toBeDisabled();
  await expect(failure).toHaveCount(0);
  await all.press('Enter');
  await local.press('Enter');
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await trigger.click();
  await expect(all).toBeDisabled();
  await page.keyboard.press('Escape');
  resume();
  const late = page.getByRole('alert').filter({ hasText: '모든 기기' });
  await expect(late).toBeVisible();
  await expect(late).toContainText('로그아웃');
  await expect(menu).toBeHidden();
  await late.getByRole('button', { name: '닫기' }).click();
  await expect(late).toHaveCount(0);
  expect(requests).toEqual(['', '?everywhere=true', '?everywhere=true']);
  expect((await me(page)).status).toBe(200);
  await trigger.click();
  await local.click();
  await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
  expect((await me(page)).status).toBe(401);
  expect(requests).toEqual(['', '?everywhere=true', '?everywhere=true', '']);
});

test('사내 계정 연결 저장 실패는 비밀번호 오류와 구별하고 계정 메뉴에서 복구를 안내한다', async ({
  page,
}) => {
  const { menu, current, link } = await openLink(page);
  await page.route('**/api/session/sso/link', (route) => route.fulfill({ status: 507, body: '' }), {
    times: 1,
  });
  await current.fill(ADMIN());
  await link.click();
  const alert = menu.locator('form').getByRole('alert');
  await expect(alert).toContainText('사내 계정 연결');
  await expect(alert).toContainText('저장 공간');
  await expect(alert).toContainText('설치 관리자');
  await expect(alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toBeVisible();
  expect(await alert.getByRole('link').evaluate((el) => el.getClientRects().length)).toBe(1);
  await expect(current).not.toHaveAttribute('aria-invalid', 'true');
  await current.fill('');
  await expect(alert).toHaveCount(0);
  await expect(link).toBeDisabled();
  expect((await me(page)).body).toMatchObject({ sso_linked: false, password_login: true });
});

async function openLink(page: Page) {
  await page.goto('/');
  await login(page, 'admin', ADMIN());
  const trigger = page.getByLabel(/계정 메뉴/);
  const menu = page.locator('.account-options');
  const link = menu.getByRole('button', { name: '사내 계정 연결', exact: true });
  const current = menu.getByLabel('현재 비밀번호');
  const last = menu.getByRole('button', { name: '모든 기기에서 로그아웃' });
  await trigger.click();
  await link.click();
  await expect(current).toBeFocused();
  return { trigger, menu, link, current, last };
}

test('사내 계정 연결 양식을 닫으면 입력을 폐기하고 다시 본인을 확인한다', async ({ page }) => {
  const { trigger, menu, link, current, last } = await openLink(page);
  let sent = 0;
  page.on('request', (r) => {
    if (r.url().endsWith('/api/session/sso/link')) sent++;
  });
  for (const method of ['Escape', 'outside', 'button', 'Tab']) {
    await current.fill(randomBytes(20).toString('hex'));
    await expect(link).toBeEnabled();
    if (method === 'Escape') await current.press('Escape');
    else if (method === 'outside') await page.locator('#main h1').first().click();
    else if (method === 'button') await trigger.click();
    else await last.press('Tab');
    await expect(menu).not.toBeVisible();
    await trigger.press('Enter');
    await expect(menu).toBeVisible();
    await expect(current).toHaveCount(0);
    await link.click();
    await expect(current).toBeFocused();
    await expect(link).toBeDisabled();
  }
  expect(sent).toBe(0);
});

test('사내 계정 연결을 닫은 뒤 도착한 응답은 다시 연 메뉴를 로그인 화면으로 보내지 않는다', async ({
  page,
}) => {
  const { trigger, menu, link, current } = await openLink(page);
  const path = '**/api/session/sso/link';
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    path,
    async (route) => {
      const response = await route.fetch();
      await held;
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  const completed = page.waitForResponse(path);
  try {
    await current.fill(ADMIN());
    await link.click();
    await expect(menu.getByRole('button', { name: '이동하는 중…' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(trigger).toBeFocused();
    await expect(menu).not.toBeVisible();
    await trigger.click();
    await expect(menu).toBeVisible();
  } finally {
    release();
  }
  expect((await completed).status()).toBe(200);
  await link.click();
  await expect(current).toBeFocused();
  await expect(link).toBeDisabled();
  expect((await me(page)).body).toMatchObject({ sso_linked: false });
});

test('사내 계정 연결 중 취소하면 실패 경고와 구별하고 기존 로그인을 유지한다', async ({ page }) => {
  const { current, link } = await openLink(page);
  await current.fill(ADMIN());
  await link.click();
  await provider(page, 'sso-' + randomBytes(3).toString('hex'), false);
  const notice = page.getByRole('status').filter({ hasText: '사내 계정 로그인을 취소했습니다.' });
  await expect(notice).toBeVisible();
  await expect(notice).not.toHaveClass(/\bfail\b/);
  await expect(page.locator('.session-bars [role=alert]')).toHaveCount(0);
  expect((await me(page)).body).toMatchObject({ sso_linked: false, password_login: true });
  await notice.getByRole('button', { name: '닫기' }).click();
  await expect(notice).toHaveCount(0);
  await page.goto('/?sso_error=sso_failed');
  const problem = page.locator('.session-bars [role=alert]');
  await expect(problem).toHaveText(/사내 계정의 신원을 확인하지 못했습니다/);
  await expect(problem).toHaveClass(/\bfail\b/);
});

test('이름이 길고 사내 계정 연결에 실패해도 키보드로 모든 기기 로그아웃에 닿는다', async ({
  page,
}) => {
  // 다른 시험의 사용자 목록을 바꾸지 않고 머리글의 표시 이름만 길게 한다.
  const name = '현장 품질 관리 '.repeat(10).slice(0, 79) + '자';
  await page.route('**/api/session/people', (route) =>
    route.fulfill({ json: { people: { admin: name } } }),
  );
  await page.setViewportSize({ width: 1366, height: 768 });
  const { trigger, menu, link, current, last } = await openLink(page);
  await expect(menu.locator('strong')).toContainText(name);
  await current.fill(randomBytes(20).toString('hex'));
  await link.click();
  await expect(menu.getByRole('alert')).toContainText('현재 비밀번호가 맞지 않습니다.');
  for (const height of [768, 480]) {
    await page.setViewportSize({ width: 1366, height });
    await expect(menu).toBeInViewport({ ratio: 1 });
    expect(await menu.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
    await current.press('Tab');
    await expect(link).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(menu.getByRole('button', { name: '로그아웃', exact: true })).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(last).toBeFocused();
    await expect(last).toBeInViewport({ ratio: 1 });
  }
  await last.press('Escape');
  await expect(trigger).toBeFocused();
  await trigger.press('Space');
  await expect(menu).toBeVisible();
  await expect(menu.getByRole('alert')).toHaveCount(0);
  await expect(current).toHaveCount(0);
});

test('사내 계정 이름이 40자여도 로그인 단추와 로그인 방법 안에서 끝까지 보인다', async ({
  page,
}) => {
  const name = '설비'.repeat(20);
  // 시험 서버를 공유하는 다른 테스트는 기본 이름을 사용한다.
  await page.route('**/api/session/sign-in-options', (route) =>
    route.fulfill({ json: { sso: { name } } }),
  );
  await page.goto('/account/password');
  const button = page.getByRole('button', { name: name + '로 로그인' });
  const widths = [1366, 390, 1920, 2560];
  const fit = async (selector: string) => {
    await expect(page.locator(selector)).toBeVisible();
    expect(await page.locator(selector).evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),
    ).toBeLessThanOrEqual(0);
  };
  for (const width of widths) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 768 });
    await expect(button).toBeInViewport({ ratio: 1 });
    expect(await button.evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0);
    await fit('.login-card');
  }
  await login(page, 'admin', ADMIN());
  await expect(page.getByRole('heading', { name: '비밀번호 변경', level: 1 })).toBeVisible();
  await expect(page.locator('.account-facts dt').last()).toHaveText(name);
  for (const width of widths) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 768 });
    await fit('.account-methods');
    await fit('.account-facts');
    expect(
      await page
        .locator('.account-facts dd')
        .first()
        .evaluate((e) => e.clientWidth),
    ).toBeGreaterThan(100);
  }
});

for (const theme of ['light', 'dark'] as const) {
  test(`로그인 화면의 사내 계정 단추는 넓은 화면에서 넘치지 않는다 (${theme})`, async ({
    browser,
  }) => {
    const context = await browser.newContext({
      baseURL: process.env.MV_TEAM_URL,
      ignoreHTTPSErrors: true,
      colorScheme: theme,
    });
    try {
      const page = await context.newPage();
      for (const width of [1366, 1920]) {
        await page.setViewportSize({ width, height: 900 });
        await page.goto('/');
        await expect(page.getByRole('button', { name: SSO })).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
          width,
        );
        if (process.env.MV_CAPTURE_DIR)
          await page.screenshot({
            path: join(process.env.MV_CAPTURE_DIR, `sso-login-${theme}-${width}.png`),
          });
      }
    } finally {
      await context.close();
    }
  });
}
