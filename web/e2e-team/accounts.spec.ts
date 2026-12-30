import { expect, test, type Browser, type Page } from '@playwright/test';
import { manage, openNewUser } from './users';
import { randomBytes } from 'node:crypto';

// 전용 시험 설치에서만 실행한다 (시험 관리자 MV_TEAM_TEST_PASSWORD). 시험 계정과 프로젝트가 남는다.
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires a dedicated team test install.');

async function login(page: Page, username: string, password: string) {
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

test('임시 비밀번호, 본인 변경, 로그인 만료 뒤 같은 화면으로 복귀', async ({ page, browser }) => {
  const member = 'account-' + randomBytes(3).toString('hex');
  const temporary = 'harbour ' + randomBytes(6).toString('hex');
  const own = 'lantern ' + randomBytes(6).toString('hex');
  const later = 'meadow ' + randomBytes(6).toString('hex');

  await page.goto('/admin/users');
  const user = page.getByLabel('로그인 아이디');
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(user).toBeFocused();
  await expect(user).toHaveJSProperty('validationMessage', '로그인 아이디를 입력하십시오.');
  await expect(page.getByLabel('비밀번호', { exact: true })).toHaveJSProperty(
    'validationMessage',
    '비밀번호를 입력하십시오.',
  );
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
  await openNewUser(page);
  await user.fill('이름 사용');
  const invalidName =
    '이 로그인 아이디는 쓸 수 없습니다. 영문자, 숫자와 _ . @ - 만 써서 3~80자로 정하십시오. 한글과 띄어쓰기는 표시 이름에 쓰십시오.';
  await expect(user).toHaveAttribute('aria-invalid', 'true');
  await expect(user).toHaveAccessibleDescription(invalidName);
  await expect(page.getByRole('button', { name: '사용자 추가' })).toBeDisabled();
  // 두 글자까지는 입력 도중 오류를 띄우지 않는다. 제출 시에는 형식과 초점 복귀를 검사한다.
  await user.fill('ab');
  await expect(page.getByRole('button', { name: '사용자 추가' })).toBeEnabled();
  await page.getByLabel('비밀번호', { exact: true }).fill(temporary);
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(user).toBeFocused();
  await expect
    .poll(() =>
      user.evaluate(
        (el) =>
          el.getBoundingClientRect().top -
          document.querySelector('header')!.getBoundingClientRect().bottom,
      ),
    )
    .toBeGreaterThan(0);
  await expect(user).toHaveJSProperty('validationMessage', invalidName);
  await page.getByLabel('로그인 아이디').fill(member);
  await expect(user).toHaveJSProperty('validationMessage', '');
  await page.getByLabel('표시 이름', { exact: true }).fill('계정 시험');
  await page.getByLabel('비밀번호', { exact: true }).fill('aaaaaaaaaaaa');
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(page.getByRole('alert')).toContainText('같은 글자나 짧은 묶음을 되풀이한');
  await page.getByLabel('비밀번호', { exact: true }).fill(member + '-2026');
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(page.getByRole('alert')).toContainText('로그인 아이디가 들어간');
  const over = randomBytes(513).toString('hex').slice(0, 1025);
  await page.getByLabel('비밀번호', { exact: true }).fill(over);
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(page.getByRole('alert')).toContainText('비밀번호는 1,024자 이하로 정하십시오.');
  await expect(page.getByRole('row').filter({ hasText: member })).toHaveCount(0);
  await page.getByLabel('비밀번호', { exact: true }).fill(temporary);
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(page.getByRole('row').filter({ hasText: member })).toContainText('임시 비밀번호');
  const memberRow = page.getByRole('row').filter({ hasText: member });
  await manage(memberRow);
  await memberRow.getByLabel(member + '의 새 비밀번호').fill(over);
  await memberRow.getByRole('button', { name: '비밀번호 재설정' }).click();
  await expect(page.getByRole('alert')).toContainText('비밀번호는 1,024자 이하로 정하십시오.');

  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  try {
    const person = await context.newPage();
    await person.goto('/');
    await login(person, member, temporary);
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    const refused = await person.evaluate(async () => (await fetch('/api/v2/projects')).json());
    expect(refused.code).toBe('password_change_required');
    expect(await person.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      390,
    );
    // 방금 로그인할 때 입력한 임시 비밀번호는 다시 묻지 않는다
    await expect(person.getByLabel('임시 비밀번호')).toHaveCount(0);
    await expect(person.getByText('방금 입력한 비밀번호로 확인합니다.')).toBeVisible();
    await expect(person.getByText('다시 입력하지 않아도 됩니다.')).toBeVisible();
    const next = person.getByLabel('새 비밀번호', { exact: true });
    await next.fill(own.slice(0, 5));
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(next).toBeFocused();
    await expect(next).toHaveJSProperty(
      'validationMessage',
      '비밀번호는 12자 이상이어야 합니다. 글자를 더 넣으십시오.',
    );
    await next.fill(own);
    await expect(next).toHaveJSProperty('validationMessage', '');
    // 새로 고치면 넘겨받은 값이 없으므로(메모리에만 둔다) 임시 비밀번호 칸이 다시 나온다
    await person.reload();
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    await person.getByLabel('임시 비밀번호').fill(temporary);
    await person.keyboard.press('Tab');
    await expect(person.getByLabel('새 비밀번호', { exact: true })).toBeFocused();
    await person.getByLabel('새 비밀번호', { exact: true }).fill(own);
    await person.getByLabel('새 비밀번호 확인').fill(own + 'x');
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('alert')).toContainText('확인 입력이 다릅니다');
    await person.getByLabel('새 비밀번호 확인').fill(own);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
    // 머리글의 계정 단추에는 표시 이름만 둔다 (로그인 아이디는 접근성 이름과 메뉴에 있다)
    await expect(person.locator('.account-trigger span')).toHaveText('계정 시험');
    await expect(person.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(member));

    // 계정 메뉴의 비밀번호 변경
    await person.getByLabel(/계정 메뉴/).click();
    await person.getByRole('link', { name: '비밀번호 변경' }).click();
    await expect(person).toHaveURL(/\/account\/password$/);
    await person.getByLabel('현재 비밀번호').fill('not-the-password');
    await person.getByLabel('새 비밀번호', { exact: true }).fill(later);
    await person.getByLabel('새 비밀번호 확인').fill(later);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('alert')).toContainText('현재 비밀번호가 맞지 않습니다');
    await person.getByLabel('현재 비밀번호').fill(own);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('status')).toContainText('비밀번호를 바꾸었습니다');

    // 로그인이 끝난 순간의 변경은 저장되지 않았다고 알리고, 다시 로그인하면 같은 경로에 머문다.
    await person.goto('/');
    await person.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
    await person.getByLabel('프로젝트 이름').fill('만료 시험');
    await context.clearCookies();
    await person
      .locator('#main')
      .getByRole('button', { name: '프로젝트 만들기', exact: true })
      .click();
    await expect(person.getByRole('heading', { name: '로그인' })).toBeVisible();
    await expect(person.getByText(/로그인이 끝났습니다/)).toBeVisible();
    await expect(person.getByText(/변경 요청은 저장되지 않았습니다/)).toBeVisible();
    const before = person.url();
    // 이미 열린 탭에 남아 있던 화면과 세션 기한을 다시 쓰지 않는다.
    const fresh = person.waitForEvent('domcontentloaded', { timeout: 15_000 });
    await login(person, member, later);
    await fresh;
    await expect(person).toHaveURL(before);
    await expect(person.getByText(/분 뒤 (로그아웃|끝납니다)/)).toHaveCount(0);
    await expect(
      person.getByRole('alert').filter({ hasText: '저장되지 않았습니다' }),
    ).toBeVisible();
    await person.getByRole('button', { name: '닫기' }).click();
    await expect(person.getByText(/저장되지 않았습니다/)).toHaveCount(0);

    await person.goto('/account/password');
    await context.clearCookies();
    await person.reload();
    await login(person, member, later);
    await expect(person).toHaveURL(/\/account\/password$/);
    await expect(person.getByRole('heading', { level: 1, name: '비밀번호 변경' })).toBeVisible();
  } finally {
    await context.close();
  }
});

async function newMember(page: Page, browser: Browser, first = randomBytes(20).toString('hex')) {
  const member = 'account-' + randomBytes(6).toString('hex');
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/users');
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
  await openNewUser(page);
  await page.locator('#new-user').fill(member);
  await page.locator('#new-password').fill(first);
  await page.getByRole('button', { name: '사용자 추가' }).click();
  const row = page.getByRole('row').filter({ hasText: member });
  await expect(row).toContainText('임시 비밀번호');
  expect(
    await row
      .locator('.team-user-line')
      .first()
      .evaluate((e) => {
        const range = document.createRange();
        range.selectNodeContents(e);
        return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size;
      }),
  ).toBe(1);
  const person = await browser.newPage({
    viewport: { width: 1366, height: 768 },
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  try {
    await person.goto('/');
    await login(person, member, first);
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    return { person };
  } catch (err) {
    await person.close();
    throw err;
  }
}

for (const status of [200, 401]) {
  test(`공용 기기에서 이전 사용자의 비밀번호 변경 응답(${status})은 다음 로그인에 영향을 주지 않는다`, async ({
    page,
    browser,
  }) => {
    test.setTimeout(45_000);
    const { person } = await newMember(page, browser);
    let release!: () => void;
    const hold = new Promise<void>((resolve) => {
      release = resolve;
    });
    try {
      const first = (await (await person.request.get('/api/session/me')).json()).username as string;
      const second = 'account-' + randomBytes(6).toString('hex');
      const temporary = randomBytes(20).toString('hex');
      await page.locator('#new-user').fill(second);
      await page.locator('#new-password').fill(temporary);
      await page.getByRole('button', { name: '사용자 추가' }).click();
      await expect(page.getByRole('row').filter({ hasText: second })).toContainText(
        '임시 비밀번호',
      );
      const disable = async () => {
        const row = page.getByRole('row').filter({ hasText: first });
        await manage(row);
        await row.getByRole('button', { name: '사용 중지', exact: true }).click();
        await page
          .getByRole('alertdialog')
          .getByRole('button', { name: '사용 중지', exact: true })
          .click();
        await expect(row).toContainText('사용 중지됨');
      };
      const change = async () => {
        const next = randomBytes(20).toString('hex');
        await person.getByLabel('새 비밀번호', { exact: true }).fill(next);
        await person.getByLabel('새 비밀번호 확인', { exact: true }).fill(next);
        await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      };
      let received = 0;
      await person.route(
        '**/api/session/password',
        async (route) => {
          if (status === 401) await disable();
          const response = await route.fetch();
          received = response.status();
          await hold;
          await route.fulfill({ response });
        },
        { times: 1 },
      );
      const form = person.locator('.password-form');
      await test.step(
        '앞선 사용자의 응답을 보류하고 관리자가 사용을 중지합니다',
        async () => {
          await change();
          await expect.poll(() => received).toBe(status);
          if (status === 200) await disable();
        },
        { timeout: 15000 },
      );
      await test.step(
        '두 번째 사용자는 자신의 아이디를 보고 로그아웃할 수 있습니다',
        async () => {
          await person.evaluate(() => window.dispatchEvent(new Event('focus')));
          await expect(person.getByRole('button', { name: '로그인', exact: true })).toBeVisible();
          await login(person, second, temporary);
          await expect(form).toContainText(second);
          await expect(person.getByRole('button', { name: '로그아웃' })).toBeEnabled();
        },
        { timeout: 15000 },
      );
      await test.step(
        '앞선 사용자의 응답을 브라우저가 끝까지 받습니다',
        async () => {
          const response = person.waitForResponse((res) =>
            res.url().endsWith('/api/session/password'),
          );
          release();
          const arrived = await response;
          expect(arrived.status()).toBe(status);
          expect(await arrived.finished()).toBeNull();
        },
        { timeout: 10000 },
      );
      const me = async () => (await person.request.get('/api/session/me')).json();
      await expect(me()).resolves.toMatchObject({
        username: second,
        password_change_required: true,
      });
      await expect(person.getByLabel(/계정 메뉴/)).toHaveCount(0);
      await expect(form).toContainText(second);
      await expect(form).not.toContainText(first);
      await change();
      await expect(person.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(second));
      await expect(me()).resolves.toMatchObject({
        username: second,
        password_change_required: false,
      });
    } finally {
      release();
      await person.close();
    }
  });
}

test('처음 정할 때와 나중에 바꿀 때 붙여 넣은 비밀번호를 자르지 않고 끝 글자까지 확인한다', async ({
  page,
  browser,
}) => {
  const { person } = await newMember(page, browser);
  try {
    await person.context().grantPermissions(['clipboard-read', 'clipboard-write']);
    const next = person.getByLabel('새 비밀번호', { exact: true });
    const confirm = person.getByLabel('새 비밀번호 확인');
    const save = person.getByRole('button', { name: '비밀번호 바꾸기' });
    const alert = person.getByRole('alert');
    const current = person.getByLabel('현재 비밀번호');
    const paste = async (field: typeof next, value: string) => {
      await field.focus();
      await person.keyboard.press('Control+a');
      await person.evaluate((text) => navigator.clipboard.writeText(text), value);
      try {
        await person.keyboard.press('Control+v');
      } finally {
        await person.evaluate(() => navigator.clipboard.writeText(''));
      }
      expect(
        await field.evaluate((el) =>
          el instanceof HTMLInputElement ? Array.from(el.value).length : -1,
        ),
      ).toBe(Array.from(value).length);
    };
    let writes = 0;
    person.on('request', (req) => {
      if (req.method() === 'POST' && new URL(req.url()).pathname === '/api/session/password')
        writes++;
    });
    let previous = '';
    for (const forced of [true, false]) {
      const prefix = randomBytes(512).toString('hex');
      const boundary = prefix.slice(0, 1023) + '🧩';
      if (!forced) {
        await person.goto('/account/password');
        await paste(current, prefix + 'x');
        await expect(current).toHaveAttribute('aria-invalid', 'true');
        await expect(alert).toContainText('1,024');
        await expect(alert).toContainText('‘현재 비밀번호’');
        await expect(alert).toBeInViewport({ ratio: 1 });
        await paste(current, previous);
        await expect(alert).toHaveCount(0);
      }
      await paste(next, prefix + 'x');
      await paste(confirm, prefix + 'y');
      await expect(save).toBeDisabled();
      await expect(alert).toContainText('1,024');
      await expect(alert).toContainText('‘새 비밀번호’, ‘새 비밀번호 확인’');
      await expect(alert).toBeInViewport({ ratio: 1 });
      await expect(save).toBeInViewport({ ratio: 1 });
      await expect(next).toHaveAttribute('aria-invalid', 'true');
      await expect(confirm).toHaveAttribute('aria-invalid', 'true');
      await confirm.press('Enter');
      await paste(next, boundary);
      await expect(next).not.toHaveAttribute('aria-invalid', 'true');
      await expect(alert).toHaveText('‘새 비밀번호 확인’ 칸에는 1,024자까지 입력할 수 있습니다.');
      await expect(confirm).toHaveAttribute('aria-invalid', 'true');
      await expect(save).toBeDisabled();
      await confirm.press('Enter');
      expect(writes).toBe(forced ? 0 : 1);
      await paste(confirm, prefix);
      await save.click();
      await expect(alert).toContainText('확인 입력이 다릅니다');
      expect(writes).toBe(forced ? 0 : 1);
      await paste(confirm, boundary);
      await expect(alert).toHaveCount(0);
      await save.click();
      if (forced)
        await expect(person.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
      else await expect(person.getByRole('status')).toContainText('비밀번호를 바꾸었습니다.');
      expect(writes).toBe(forced ? 1 : 2);
      previous = boundary;
    }
  } finally {
    await person.close();
  }
});

test('임시 비밀번호와 새 비밀번호가 각각 한도에 맞아도 전송 용량을 넘으면 새 값만 줄여 다시 정한다', async ({
  page,
  browser,
}) => {
  const full = () =>
    Array.from(randomBytes(1024), (byte) => String.fromCodePoint(0x1f300 + byte)).join('');
  const first = full();
  const { person } = await newMember(page, browser, first);
  try {
    await person.reload();
    const current = person.getByLabel('임시 비밀번호');
    const save = person.getByRole('button', { name: '비밀번호 바꾸기' });
    const alert = person.getByRole('alert');
    const fill = async (value: string) => {
      await person.getByLabel('새 비밀번호', { exact: true }).fill(value);
      await person.getByLabel('새 비밀번호 확인').fill(value);
    };
    await current.fill(first + 'x');
    await fill(full());
    await expect(alert).toContainText('‘임시 비밀번호’');
    await expect(save).toBeDisabled();
    await current.fill(first);
    await expect(alert).toHaveCount(0);
    const response = person.waitForResponse(
      (r) => new URL(r.url()).pathname === '/api/session/password',
    );
    await save.click();
    expect((await response).status()).toBe(413);
    await expect(alert).toContainText('한 번에 보낼 수 있는 용량을 넘었습니다.');
    await expect(alert).toContainText('새 비밀번호를 더 짧게 정하십시오.');
    await expect(alert).toBeInViewport({ ratio: 1 });
    await fill(randomBytes(32).toString('hex'));
    await save.click();
    await expect(person.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  } finally {
    await person.close();
  }
});

test('본인 비밀번호 변경을 확인할 수 없으면 변경과 다른 기기의 로그아웃을 단정하지 않는다', async ({
  page,
  browser,
}) => {
  const { person } = await newMember(page, browser);
  const own = randomBytes(22).toString('hex');
  const fill = async (win: Page, value: string) => {
    await win.getByLabel('새 비밀번호', { exact: true }).fill(value);
    await win.getByLabel('새 비밀번호 확인').fill(value);
  };
  try {
    const save = (win: Page) => win.getByRole('button', { name: '비밀번호 바꾸기' });
    const path = '**/api/session/password';
    const actor = await (await person.request.get('/api/session/me')).json();
    const fault = async (win: Page, json: unknown, status = 200) => {
      await win.route(path, (r) => (json === null ? r.abort() : r.fulfill({ status, json })), {
        times: 1,
      });
      await save(win).click();
      const alert = win.getByRole('alert');
      await expect(alert).toContainText('비밀번호 변경 결과를 확인하지 못했습니다.');
      await expect(alert).toContainText('새 비밀번호로');
      await expect(win.getByText('다른 기기의 로그인은 끝났습니다.', { exact: false })).toHaveCount(
        0,
      );
      return alert;
    };
    await fill(person, own);
    await fault(person, { updated: true, user: actor });
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    await fill(person, own);
    await save(person).click();
    await expect(person.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
    await person.goto('/account/password');
    const user = await (await person.request.get('/api/session/me')).json();
    for (const json of [
      {},
      { updated: false, user },
      { updated: true, user: { ...user, id: user.id + 'x' } },
      { updated: true, user: { ...user, username: user.username + 'x' } },
      null,
    ]) {
      await person.getByLabel('현재 비밀번호').fill(own);
      await fill(person, randomBytes(22).toString('hex'));
      const warning = await fault(person, json);
      await expect(warning).not.toContainText('저장 공간');
    }
    for (const win of [page, person]) {
      await win.goto('/account/password');
      // 거절 응답만 시험한다. 관리자 비밀번호 변경은 서버로 보내지 않는다.
      await win.getByLabel('현재 비밀번호').fill(randomBytes(22).toString('hex'));
      await fill(win, randomBytes(22).toString('hex'));
      const warning = await fault(win, {}, 507);
      await expect(warning).toContainText('저장 공간');
      await expect(warning).toBeInViewport({ ratio: 1 });
      await expect(warning).toContainText(win === page ? '설치 관리자' : '서버 관리자에게');
      const link = warning.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
      if (win === page) await expect(link).toHaveAttribute('href', '/admin/storage');
      else await expect(link).toHaveCount(0);
    }
  } finally {
    await person.close();
  }
});
