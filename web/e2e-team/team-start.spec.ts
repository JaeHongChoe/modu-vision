import { expect, test, type Page } from '@playwright/test';
import { openNewUser } from './users';
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { join, resolve } from 'node:path';
import { firstLogin, limitedHome, newUser, projectHeader } from '../src/messages.team';
import { userPages } from './user-pages';

// 팀을 시작하는 길: 사용자를 추가하면서 프로젝트 역할을 정하고, 처음 로그인한 사람은 방금 입력한
// 임시 비밀번호를 다시 입력하지 않고 새 비밀번호를 정한다. 검사자의 오늘 화면에는 만들 수 없는
// 새 검사 묶음이 없고, 프로젝트 머리글의 설정 입구는 프로젝트를 관리하는 사람에게만 보인다.
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function login(page: Page, username: string, password: string) {
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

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

test('사용자를 추가하면서 프로젝트 역할을 정하고, 그 검사자는 새 검사 묶음 없이 시작한다', async ({
  page,
  browser,
}) => {
  const tag = randomBytes(3).toString('hex');
  const username = 'start-' + tag;
  const display = '시작 시험 ' + tag;
  const project = '시작 프로젝트 ' + tag;
  const temporary = 'harbour ' + randomBytes(6).toString('hex');
  const own = 'lantern ' + randomBytes(6).toString('hex');

  await page.goto('/admin/users');
  const origin = new URL(page.url()).origin;
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
  // 팀 전체에 열린 프로젝트: 정하지 않으면 새 사용자는 기본 역할(팀원)을 받는다
  const created = await send(page, '/api/v2/projects', 'POST', {
    name: project,
    task: 'classification',
    teamDefaultRole: 'team',
  });
  expect(created.status).toBeLessThan(300);
  const id = created.value.id as string;
  await page.reload();
  await openNewUser(page);

  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('표시 이름', { exact: true }).fill(display);
  await page.getByLabel('비밀번호', { exact: true }).fill(temporary);
  const roles = page.getByRole('group', { name: newUser.rolesTitle });
  await expect(roles).toContainText(newUser.rolesLead);
  await expect(roles).toContainText('보기 전용도 결정 기록과 보고서를 내려받을 수 있습니다.');
  const mine = roles.getByLabel(newUser.roleAria(project));
  const choose = roles.locator('summary').filter({ hasText: '프로젝트별 역할 선택' });
  await expect(choose).toBeVisible();
  await expect(mine).toBeHidden();
  await choose.click();
  await expect(mine).toBeVisible();
  await expect(mine).toHaveValue('');
  await expect(mine.locator('option').first()).toHaveText(newUser.keepDefault);
  // 이 서버의 모든 프로젝트에서 검사자로 정한다. 그래야 이 사람의 첫 화면이 다른 시험에 흔들리지 않는다
  const selects = roles.getByRole('combobox');
  const count = await selects.count();
  for (let i = 0; i < count; i++) await selects.nth(i).selectOption('inspector');
  await choose.click();
  await expect(mine).toBeHidden();
  await expect(page.getByText(newUser.chosen(count), { exact: true })).toBeVisible();
  await choose.click();
  await expect(mine).toHaveValue('inspector');
  await page.getByRole('button', { name: '사용자 추가' }).click();
  await expect(page.getByRole('status').filter({ hasText: newUser.done(count) })).toBeVisible();
  // 양식은 비워지고, 역할 칸도 처음으로 돌아간다
  await expect(page.getByLabel('로그인 아이디')).toHaveValue('');
  await expect(mine).toHaveValue('');

  // 서버에 저장된 역할: 기본 역할이 아니라 지정한 검사자
  const users = (await userPages(page)).users as {
    id: string;
    username: string;
  }[];
  const userId = users.find((u) => u.username === username)!.id;
  const access = await userPages(page, `/api/v2/projects/${id}/access`);
  expect(access.users.find((row: { userId: string }) => row.userId === userId)).toMatchObject({
    role: 'inspector',
    usesDefault: false,
  });

  // 관리자는 프로젝트 머리글에서 바로 설정으로 간다. 설정에도 같은 역할이 보인다
  await page.goto(`/p/${id}/data`);
  const entrance = page.getByRole('link', { name: projectHeader.settingsAria(project) });
  await expect(entrance).toBeVisible();
  await entrance.click();
  await expect(page.getByRole('heading', { level: 1, name: '프로젝트 설정' })).toBeVisible();
  await expect(entrance).toHaveAttribute('aria-current', 'page');
  // 다른 시험이 만든 사람이 많으면 목록이 10명씩 나뉘므로 이름으로 찾는다
  await expect(page.locator('.people-table tbody tr').first()).toBeVisible();
  const copies = page.locator('details').filter({ hasText: '합격 사본 확인 이력' });
  await expect(copies).not.toHaveAttribute('open');
  await copies.locator('summary').click();
  await expect(copies).toContainText('보관된 이력에 합격 사본을 확인한 기록이 없습니다.');
  await copies.locator('summary').click();
  const find = page.getByLabel('이름으로 찾기');
  if (await find.count()) await find.fill(username);
  // 같은 표시 이름이 없으면 이름만 보인다. 찾기는 로그인 아이디로도 된다
  await expect(page.getByLabel(`${display} 역할`, { exact: true })).toHaveValue('inspector');
  await page.getByRole('combobox', { name: '새 프로젝트 소유자' }).selectOption({ label: display });
  await page.getByRole('button', { name: '소유권 이전' }).click();
  const transfer = page.getByRole('alertdialog');
  await expect(transfer).toContainText(project);
  await expect(transfer).toContainText('이전 소유자');
  await expect(transfer).toContainText('관리자 권한을 유지');
  await transfer.getByRole('button', { name: '취소' }).click();

  const context = await browser.newContext({ baseURL: origin, ignoreHTTPSErrors: true });
  try {
    const person = await context.newPage();
    await person.goto('/');
    await login(person, username, temporary);
    // 임시 비밀번호는 다시 묻지 않는다
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    await expect(person.getByText(firstLogin.carriedNote(username))).toBeVisible();
    await expect(person.getByLabel('임시 비밀번호')).toHaveCount(0);
    await person.getByLabel('새 비밀번호', { exact: true }).fill(own);
    await person.getByLabel('새 비밀번호 확인').fill(own);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();

    // 관리자 여부가 숫자 0으로 와도 버튼 위에 숫자나 관리자용 링크를 출력하지 않는다.
    const actions = person.locator('.first-guide-actions');
    await expect(actions).toHaveText('설명서 열기확인했습니다');
    await expect(actions.getByRole('link', { name: '사용자 관리 열기' })).toHaveCount(0);

    // 목록 조회가 실패한 계정을 프로젝트가 없는 신규 계정으로 간주하면 안 된다.
    await person.route(/\/api\/v2\/projects(?:\?.*)?$/, (route) => route.abort());
    await person.reload();
    const retry = person.getByRole('button', { name: '다시 읽기' });
    await expect(retry).toBeVisible();
    await expect(person.getByRole('button', { name: '샘플로 시작' })).toHaveCount(0);
    await expect(person.getByText(limitedHome.noCreate)).toHaveCount(0);
    await expect(person.locator('.first-guide')).toHaveCount(0);
    await person.unroute(/\/api\/v2\/projects(?:\?.*)?$/);
    await retry.click();
    await expect(retry).toHaveCount(0);
    await expect(actions).toHaveText('설명서 열기확인했습니다');

    // 검사자는 새 검사를 만들지 않는다: 유형 카드와 샘플 대신 한 줄 안내
    await expect(person.getByText(limitedHome.noCreate)).toBeVisible();
    await expect(person.getByRole('heading', { name: '새 프로젝트' })).toHaveCount(0);
    await expect(person.getByRole('button', { name: '샘플로 시작' })).toHaveCount(0);
    await expect(person.getByText(project)).toBeVisible();
    const resume = person.locator('.recent-open').filter({ hasText: project });
    await expect(resume).toContainText('사진과 이름표 보기');
    await expect(resume).toContainText('아직 사진 없음');
    await expect(resume).not.toContainText(/학습 시작|사진 추가/);
    await resume.click();
    await expect(person).toHaveURL(new RegExp('/p/' + id + '/data$'));

    // 프로젝트를 관리하지 않으므로 머리글에 설정 입구가 없다
    await person.goto(`/p/${id}/data`);
    await expect(person.locator('#main h1')).toBeVisible();
    await expect(
      person.getByRole('link', { name: projectHeader.settingsAria(project) }),
    ).toHaveCount(0);
    // 화면이 숨긴 일은 서버도 거절한다: 직접 요청해도 새 프로젝트와 샘플 프로젝트가 만들어지지 않는다
    for (const [path, body] of [
      ['/api/v2/projects', { name: '직접 요청 ' + tag, task: 'classification' }],
      ['/api/v2/sample-project', {}],
    ] as const) {
      const refused = await send(person, path, 'POST', body);
      expect(refused.status, path).toBe(403);
      expect(refused.value.code, path).toBe('project_creation_not_allowed');
    }
    const listed = (await send(person, '/api/v2/projects')).value.items as { name: string }[];
    expect(listed.some((p) => p.name === '직접 요청 ' + tag)).toBe(false);
    // 새 비밀번호로 다시 로그인된다
    expect((await send(person, '/api/session/me')).value).toMatchObject({
      username,
      password_change_required: false,
    });
  } finally {
    await context.close();
  }
});

for (const scheme of ['light', 'dark'] as const) {
  test(`사용자 목록의 이름·아이디·로그인 방식·상태는 한 줄이다 (${scheme})`, async ({
    browser,
  }) => {
    const context = await browser.newContext({
      baseURL: process.env.MV_TEAM_URL,
      ignoreHTTPSErrors: true,
      colorScheme: scheme,
    });
    try {
      const page = await context.newPage();
      await page.goto('/admin/users');
      await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
      await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
      // 표시 이름과 아이디가 다르고 아이디에 붙임표가 있는 계정 (예전에는 '붙임표'에서 꺾였다)
      const username = 'line-operator-' + randomBytes(2).toString('hex');
      const made = await send(page, '/api/session/users', 'POST', {
        username,
        display_name: '줄 시험',
        password: 'harbour ' + randomBytes(6).toString('hex'),
      });
      expect(made.status).toBeLessThan(300);
      await page.reload();
      await expect(page.getByRole('row').filter({ hasText: username })).toBeVisible();
      for (const width of [1366, 1920]) {
        await page.setViewportSize({ width, height: 900 });
        // 이름 칸과 짧은 값 칸(역할, 로그인 방식, 상태)의 글자 조각마다 줄 수를 센다
        const wrapped = await page.evaluate(() => {
          const bad: string[] = [];
          const cells = document.querySelectorAll(
            'table.data-table tbody th[scope="row"], table.data-table tbody td.cell-fit',
          );
          for (const cell of cells) {
            const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
            for (let node = walker.nextNode(); node; node = walker.nextNode()) {
              if (!node.textContent?.trim()) continue;
              const range = document.createRange();
              range.selectNodeContents(node);
              const tops = new Set([...range.getClientRects()].map((r) => Math.round(r.top)));
              if (tops.size > 1) bad.push(node.textContent.trim());
            }
          }
          return bad;
        });
        expect(wrapped, `${width}px`).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
          width,
        );
      }
    } finally {
      await context.close();
    }
  });
}

test('오늘을 열어 둔 동안 다른 사람이 추가한 프로젝트와 바꾼 역할을 반영한다', async ({
  page,
  browser,
}) => {
  await page.goto('/');
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const tag = randomBytes(6).toString('hex');
  const username = 'refresh-' + tag;
  const password = 'harbour ' + randomBytes(10).toString('hex');
  const user = await send(page, '/api/session/users', 'POST', { username, password });
  expect(user.value.id).toBeTruthy();
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  try {
    const person = await context.newPage();
    await person.clock.install();
    await person.goto('/');
    await login(person, username, password);
    const changed = 'lantern ' + randomBytes(10).toString('hex');
    await person.getByLabel('새 비밀번호', { exact: true }).fill(changed);
    await person.getByLabel('새 비밀번호 확인').fill(changed);
    // 제목이 뜰 때에는 첫 다섯 개 다음 쪽을 아직 받는 중일 수 있다.
    // 첫 목록을 읽기도 전에 시계를 넘기면 진행 중이던 요약을 다음 조회로 오인한다.
    const projects = person.waitForResponse(async (r) => {
      const url = new URL(r.url());
      if (url.pathname !== '/api/v2/projects' || !r.ok() || r.request().method() !== 'GET')
        return false;
      return (await r.json()).items.length < Number(url.searchParams.get('limit') ?? 100);
    });
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('heading', { name: '오늘' })).toBeVisible();
    await projects;
    const refresh = async () => {
      // 앞서 보낸 요청에 뒤늦게 도착한 응답은 이번 변경을 확인한 조회가 아니다.
      const sent = person.waitForRequest((r) => new URL(r.url()).pathname === '/api/v2/home');
      await person.clock.fastForward(16000);
      const response = await (await sent).response();
      expect(response?.ok()).toBe(true);
      await response!.finished();
    };
    await refresh();
    const name = '위치 확인 ' + tag;
    // 새 프로젝트가 들어온 목록. 만들기 전부터 기다려야 먼저 온 답을 놓치지 않는다.
    const arrived = person.waitForResponse(async (r) => {
      if (new URL(r.url()).pathname !== '/api/v2/projects' || !r.ok()) return false;
      if (r.request().method() !== 'GET') return false;
      return (await r.json()).items.some((p: { name: string }) => p.name === name);
    });
    const created = await send(page, '/api/v2/projects', 'POST', {
      name,
      task: 'detection',
      teamDefaultRole: 'viewer',
    });
    expect(created.status).toBe(201);
    const setRole = async (role: string) => {
      const changed = await send(
        page,
        '/api/v2/projects/' + created.value.id + '/access/assignment',
        'PUT',
        { userId: user.value.id, role },
      );
      expect(changed.status).toBe(200);
      await refresh();
    };
    const row = person.getByRole('button', { name: "'" + name + "' 열기" });
    const more = person.getByRole('button', { name: "'" + name + "' 더보기" });
    await setRole('manager');
    await arrived;
    // 이어하기는 운영 중인 프로젝트부터 다섯 개만 보인다. 같은 서버에 그런 프로젝트가 이미 다섯이면
    // 모델이 없는 새 프로젝트는 '프로젝트 모두 보기'를 눌러야 나온다.
    const showAll = person.getByRole('button', { name: /^프로젝트 모두 보기/ });
    await expect(row.or(showAll).first()).toBeVisible();
    if (!(await row.isVisible())) await showAll.click();
    await expect(row).toBeVisible();
    await more.click();
    await person.getByRole('menuitem', { name: '이름 변경' }).click();
    const input = person.getByRole('textbox', { name: "'" + name + "'의 새 이름" });
    await input.fill('저장하지 않은 변경');
    await setRole('viewer');
    await expect(input).toHaveCount(0);
    await expect(row).toBeVisible();
    await expect(more).toHaveCount(0);
    await setRole('manager');
    await more.click();
    await person.getByRole('menuitem', { name: '삭제' }).click();
    const dialog = person.getByRole('alertdialog');
    await expect(dialog).toContainText(name);
    await setRole('viewer');
    await expect(dialog).toHaveCount(0);
    await expect(row).toBeVisible();
    await expect(more).toHaveCount(0);
    await setRole('manager');
    await expect(more).toBeVisible();
    await expect(input).toHaveCount(0);
    await expect(dialog).toHaveCount(0);
  } finally {
    await context.close();
  }
});

async function accessFixture(page: Page) {
  await page.goto('/');
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const name = '권한 대조 ' + randomBytes(4).toString('hex');
  const created = await send(page, '/api/v2/projects', 'POST', {
    name,
    task: 'classification',
    teamDefaultRole: 'viewer',
  });
  expect(created.status).toBe(201);
  const username = 'user-' + randomBytes(5).toString('hex');
  const person = await send(page, '/api/session/users', 'POST', {
    username,
    password: randomBytes(24).toString('hex'),
  });
  expect(person.status).toBe(200);
  const id = created.value.id;
  const userId = person.value.id;
  const base = '/api/v2/projects/' + id + '/access';
  const snapshot = () => userPages(page, base);
  const setRole = async (role: string | null) => {
    expect((await send(page, base + '/assignment', 'PUT', { userId, role })).status).toBe(200);
  };
  /** 이전 버전이 저장한 소유자의 개별 역할. 지금의 경로는 거절하므로 저장된 모양 그대로 쓴다. */
  const leaveRole = (role: string) =>
    execFileSync(
      process.env.MV_TEAM_PYTHON!,
      [
        ...['-m', 'web.e2e-team.owner_role_fixture'],
        ...[join(process.env.MV_TEAM_DATA!, 'projects'), id, userId, role, 'admin'],
      ],
      { cwd: resolve('..'), env: { ...process.env, CUDA_VISIBLE_DEVICES: '' } },
    );
  const memberRole = async () =>
    (await snapshot()).users.find((u: { userId: string }) => u.userId === userId).role;
  return {
    url: '/p/' + id + '/settings',
    name,
    username,
    userId,
    base,
    snapshot,
    setRole,
    leaveRole,
    memberRole,
  };
}

test('이전 명단에서 보낸 기본 역할과 개별 역할 변경을 거절하고 최신 권한을 다시 읽는다', async ({
  page,
}) => {
  const { url, base, username, snapshot, setRole, memberRole, name } = await accessFixture(page);
  await page.goto(url);
  const choose = page.getByRole('combobox', { name: '팀 전체 기본 역할', exact: true });
  const save = page.getByRole('button', { name: '기본 역할 저장' });
  await choose.selectOption('inspector');
  expect((await send(page, base, 'PUT', { mode: 'team', defaultRole: 'labeller' })).status).toBe(
    200,
  );
  await save.click();
  const changed = page.getByRole('alert').filter({ hasText: '역할이나 접근 권한이 바뀌었습니다' });
  await expect(changed).toBeVisible();
  await expect(choose).toHaveValue('labeller');
  await expect(save).toBeDisabled();
  expect((await snapshot()).defaultRole).toBe('labeller');
  await choose.selectOption('inspector');
  const card = page.getByRole('region', { name: '프로젝트 접근' });
  await expect(page.locator('.page-head')).toContainText(name);
  await expect(card).toContainText('라벨러 → 검사자');
  await expect(card).toContainText('판정을 확정합니다');
  await expect(card).toContainText(username);
  await save.click();
  await expect(page.getByText('기본 역할을 저장했습니다.')).toBeVisible();
  expect((await snapshot()).defaultRole).toBe('inspector');
  await page.getByRole('searchbox', { name: '이름으로 찾기' }).fill(username);
  const personal = page.getByRole('row').filter({ hasText: username }).getByRole('combobox');
  await expect(personal).toHaveValue('');
  await setRole('viewer');
  await personal.selectOption('manager');
  await expect(changed).toBeVisible();
  await expect(personal).toHaveValue('viewer');
  await expect(page.getByRole('row').filter({ hasText: username })).toContainText(
    '결정 기록과 보고서를 내려받습니다.',
  );
  expect(await memberRole()).toBe('viewer');
  await personal.selectOption('labeller');
  await expect(personal).toHaveValue('labeller');
  expect(await memberRole()).toBe('labeller');
  await personal.selectOption('');
  const people = page.getByRole('region', { name: '사람과 역할' });
  await expect(people).toContainText('기본 역할(검사자)');
  await expect(people).toContainText('보고서에는 사진이 포함될 수 있습니다.');
  await choose.selectOption('viewer');
  await expect(card).toContainText('결정 기록과 보고서를 내려받습니다.');
  await save.click();
  await expect(page.getByText('기본 역할을 저장했습니다.')).toBeVisible();
  expect(await memberRole()).toBe('viewer');
  await expect(people).not.toContainText('기본 역할(검사자)');
});

test('소유권 이전 대화상자를 연 뒤 권한이 바뀌면 이전을 중단하고 새 명단에서 다시 확인한다', async ({
  page,
}) => {
  const { url, name, username, userId, snapshot, setRole, memberRole } = await accessFixture(page);
  const original = await snapshot();
  await page.goto(url);
  const choose = page.getByRole('combobox', { name: '새 프로젝트 소유자' });
  const open = page.getByRole('button', { name: '소유권 이전', exact: true });
  const dialog = page.getByRole('alertdialog');
  const confirm = dialog.getByRole('button', { name: '이전', exact: true });
  await choose.selectOption(userId);
  await open.click();
  await expect(dialog).toBeVisible();
  await setRole('inspector');
  await confirm.click();
  await expect(
    page.getByRole('alert').filter({ hasText: '역할이나 접근 권한이 바뀌었습니다' }),
  ).toBeVisible();
  expect((await snapshot()).owner).toBe(original.owner);
  await expect(choose).toHaveValue('');
  await choose.selectOption(userId);
  await open.click();
  await expect(dialog).toContainText(name);
  await expect(dialog).toContainText(username);
  await expect(dialog).toContainText('검사자 → 담당자');
  await expect(dialog).toContainText('이전 소유자');
  await confirm.click();
  await expect(page.getByText('프로젝트 소유권을 이전했습니다.')).toBeVisible();
  expect((await snapshot()).owner).toBe(username);
  expect(await memberRole()).toBe('manager');
});

test('개별 역할이 있는 프로젝트 소유자의 권한을 표시하고 관리자 확인 후에만 담당자로 되돌린다', async ({
  page,
}) => {
  test.skip(
    !process.env.MV_TEAM_DATA,
    'Writes what an earlier version stored; needs the server data.',
  );
  const { url, base, name, username, userId, memberRole, leaveRole } = await accessFixture(page);
  expect((await send(page, base + '/owner', 'PUT', { userId })).status).toBe(200);
  const refused = await send(page, base + '/assignment', 'PUT', { userId, role: 'inspector' });
  expect([refused.status, refused.value.code]).toEqual([409, 'owner_role']);
  expect(await memberRole()).toBe('manager');
  leaveRole('inspector');
  expect(await memberRole()).toBe('inspector');
  await page.goto(url);
  await page.getByRole('searchbox', { name: '이름으로 찾기' }).fill(username);
  const owner = page.getByRole('row').filter({ hasText: '프로젝트 소유자' });
  await expect(owner).toContainText('검사자');
  await expect(owner).toContainText('검사 결과를 확인하고 판정을 확정합니다.');
  const target = page.getByRole('combobox', { name: '새 프로젝트 소유자' });
  await target.selectOption({ index: 1 });
  await page.getByRole('button', { name: '소유권 이전', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '취소' }).click();
  await expect(target).toHaveValue('');
  const restore = owner.getByRole('button', { name: '개별 역할 해제' });
  await restore.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(name);
  await expect(dialog).toContainText('검사자 → 담당자');
  await expect(dialog).toContainText('운영 모델 지정');
  await dialog.getByRole('button', { name: '취소' }).click();
  expect(await memberRole()).toBe('inspector');
  await restore.click();
  await dialog.getByRole('button', { name: '개별 역할 해제' }).click();
  await expect(owner).toContainText('담당자');
  await expect(restore).toHaveCount(0);
  await expect(owner.getByRole('combobox')).toHaveCount(0);
  await expect(
    page.getByRole('alert').filter({ hasText: '역할이나 접근 권한이 바뀌었습니다' }),
  ).toHaveCount(0);
  expect(await memberRole()).toBe('manager');
});

test('지정한 사람만 보던 프로젝트를 팀에 열기 전에 새로 접근할 역할을 낮춘다', async ({ page }) => {
  const { url, base, username, snapshot, memberRole } = await accessFixture(page);
  const original = await snapshot();
  expect(
    (
      await send(page, base, 'PUT', {
        mode: 'assigned',
        defaultRole: 'team',
        losingAccess: original.losingAccess,
      })
    ).status,
  ).toBe(200);
  await page.goto(url + '#project-access');
  const card = page.getByRole('region', { name: '프로젝트 접근' });
  await expect(card).toBeFocused();
  await card.getByRole('radio', { name: /^팀 전체/ }).check();
  await expect(card).toContainText('새로 접근할 사용자');
  await expect(card).toContainText(username);
  const select = card.getByRole('combobox', { name: '팀 전체 기본 역할', exact: true });
  await expect(select).toHaveValue('team');
  await select.selectOption('viewer');
  await expect(card).toContainText('팀원 → 보기 전용');
  expect(await memberRole()).toBeNull();
  await card.getByRole('button', { name: '팀 전체로 바꾸기' }).click();
  await expect(card).toContainText('접근을 팀 전체로 바꿨습니다');
  expect(await memberRole()).toBe('viewer');
});
