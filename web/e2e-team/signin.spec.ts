import { expect, test, type Browser, type Dialog, type Locator, type Page } from '@playwright/test';
import { manage, openNewUser } from './users';
import { randomBytes } from 'node:crypto';
import { png, writeFolder } from '../e2e-http/images';
import { userPages } from './user-pages';

/**
 * 한 PC를 여러 사람이 이어 쓸 때: 로그인하면 오늘에서 시작하고, 앞사람의 화면·요청·초안은 남지 않는다.
 * 관리자가 사람을 관리하는 화면: 사용 중지 확인, 임시 비밀번호 만들기, 150% 배율의 사용자 목록.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

const ADMIN = { username: 'admin', password: process.env.MV_TEAM_TEST_PASSWORD ?? '' };
type Person = { id: string; username: string; password: string };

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

async function signIn(page: Page, person: { username: string; password: string }) {
  await page.getByLabel('로그인 아이디').fill(person.username);
  await page.getByLabel('비밀번호', { exact: true }).fill(person.password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

async function signOut(page: Page) {
  await page.getByLabel(/계정 메뉴/).click();
  await page.getByRole('button', { name: '로그아웃', exact: true }).click();
  await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
}

/** 사진 한 장을 넣은 프로젝트를 만들고 이 사람들을 담당자로 둔다. 이 서버가 만들 수 없는 작업이면 상태만 돌려준다. */
async function withPhoto(admin: Page, task: string, people: Person[]) {
  const project = await send(admin, '/api/v2/projects', 'POST', {
    name: '탭 두 개 ' + randomBytes(4).toString('hex'),
    task,
  });
  if (project.status !== 201) return { status: project.status, id: '' };
  const id = project.value.id as string;
  for (const person of people)
    expect(
      (
        await send(admin, `/api/v2/projects/${id}/access/assignment`, 'PUT', {
          userId: person.id,
          role: 'manager',
        })
      ).status,
    ).toBe(200);
  const plate = png(
    320,
    (x, y) => (x >= 40 && x < 120 && y >= 40 && y < 70 ? [60, 50, 48] : [200, 202, 205]),
    200,
  );
  const job = await admin.evaluate(
    async ({ id, data }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      form.append('files', new Blob([bytes], { type: 'image/png' }), 'plate.png');
      const response = await fetch(`/api/v2/projects/${id}/imports`, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: form,
      });
      return response.status;
    },
    { id, data: plate.toString('base64') },
  );
  expect([200, 202]).toContain(job);
  await expect
    .poll(
      async () => (await send(admin, `/api/v2/projects/${id}/photos`)).value?.items?.length ?? 0,
      { timeout: 60_000 },
    )
    .toBe(1);
  return { status: 201, id };
}

/** 로그인이 끝난 뒤 같은 브라우저의 새 탭에서 로그인 양식을 연다. 첫 탭은 아직 모른다. */
async function secondTab(first: Page) {
  const second = await first.context().newPage();
  await second.goto('/');
  await expect(today(second)).toBeVisible();
  await first.context().clearCookies();
  await second.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(second.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
  return second;
}

async function drag(page: Page, target: Locator, from: number[], to: number[]) {
  await target.scrollIntoViewIfNeeded();
  const box = (await target.boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0]!, box.y + box.height * from[1]!);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0]!, box.y + box.height * to[1]!, { steps: 6 });
  await page.mouse.up();
}

const today = (page: Page) => page.getByRole('heading', { level: 1, name: '오늘', exact: true });

/** 다른 창에서 관리자가 프로젝트와 사람을 준비한다. 사람은 첫 비밀번호까지 바꾼 상태다. */
async function prepare(browser: Browser, roles: ('manager' | 'inspector' | 'viewer')[]) {
  const context = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  const admin = await context.newPage();
  await admin.goto('/');
  await signIn(admin, ADMIN);
  await expect(today(admin)).toBeVisible();
  const name = '이어 쓰기 ' + randomBytes(4).toString('hex');
  const project = await send(admin, '/api/v2/projects', 'POST', { name, task: 'classification' });
  expect(project.status).toBe(201);
  const people: Person[] = [];
  for (const role of roles) {
    const username = `${role}-` + randomBytes(4).toString('hex');
    const temporary = 'harbour ' + randomBytes(10).toString('hex');
    const password = 'lantern ' + randomBytes(10).toString('hex');
    const user = await send(admin, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBe(200);
    const assigned = await send(
      admin,
      `/api/v2/projects/${project.value.id}/access/assignment`,
      'PUT',
      { userId: user.value.id, role },
    );
    expect(assigned.status).toBe(200);
    const own = await browser.newContext({
      baseURL: process.env.MV_TEAM_URL,
      ignoreHTTPSErrors: true,
    });
    const first = await own.newPage();
    await first.goto('/');
    await signIn(first, { username, password: temporary });
    await first.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await first.getByLabel('새 비밀번호 확인').fill(password);
    await first.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(today(first)).toBeVisible();
    await own.close();
    people.push({ id: user.value.id, username, password });
  }
  return { context, admin, people, project: { id: project.value.id as string, name } };
}

/** 지금부터 이 창이 보내는 요청의 경로 */
function requests(page: Page) {
  const paths: string[] = [];
  page.on('request', (r) => paths.push(new URL(r.url()).pathname));
  return paths;
}

/** 뒤로 가기를 끝까지 눌러도 오늘만 나오고, 앞사람의 화면과 그 화면의 요청은 나오지 않는다. */
async function backShowsOnlyToday(page: Page, times: number, gone: string[], never: RegExp) {
  const sent = requests(page);
  for (let i = 0; i < times; i++) {
    await page.goBack();
    if (page.url() === 'about:blank') break;
    await expect(today(page)).toBeVisible();
    expect(new URL(page.url()).pathname).toBe('/');
    const html = await page.content();
    for (const text of gone) expect(html).not.toContain(text);
  }
  expect(sent.filter((path) => never.test(path))).toEqual([]);
}

for (const [first, second] of [
  ['admin', 'inspector'],
  ['inspector', 'admin'],
  ['manager', 'viewer'],
] as const) {
  test(`${first} 다음에 같은 브라우저로 로그인한 ${second}은(는) 오늘에서 시작하고 앞사람의 화면을 보지 않는다`, async ({
    page,
    browser,
  }) => {
    const roles = [first, second].filter((r) => r !== 'admin');
    const { context, people, project } = await prepare(browser, roles);
    const who = (role: string) =>
      role === 'admin' ? ADMIN : people[roles.indexOf(role as never)]!;
    // 앞사람만 쓰는 화면, 그 화면의 글과 그 화면만 보내는 요청
    const place = {
      admin: { path: '/admin/users', title: '사용자 관리', only: /^\/api\/session\/users/ },
      manager: {
        path: `/p/${project.id}/settings`,
        title: '프로젝트 설정',
        only: new RegExp(`^/api/v2/projects/${project.id}/access`),
      },
      inspector: {
        path: `/p/${project.id}/operate/inspect`,
        title: '검사 기록',
        only: new RegExp(`^/api/v2/projects/${project.id}/inspections`),
      },
    }[first];
    try {
      await page.goto('/');
      await signIn(page, who(first));
      await expect(today(page)).toBeVisible();
      // 처음 로그인한 탭에서 주소로 연 화면과, 화면 안에서 옮긴 기록을 함께 남긴다.
      const shown = requests(page);
      await page.goto(place.path);
      await expect(page.getByRole('heading', { name: place.title }).first()).toBeVisible();
      // 이 화면이 실제로 보내는 요청이어야 아래의 "보내지 않는다"가 뜻을 가진다
      await expect.poll(() => shown.some((path) => place.only.test(path))).toBe(true);
      await page.locator('a.brand').click();
      await expect(today(page)).toBeVisible();
      await page.goBack();
      await expect(page).toHaveURL(place.path);
      await expect(page.getByRole('heading', { name: place.title }).first()).toBeVisible();

      await signOut(page);
      // 로그인이 먼저 보일 수 있으므로 앞사람의 주소를 바꾸는 이동까지 기다린다.
      await expect(page).toHaveURL('/');
      const door = await page.content();
      expect(door).not.toContain(place.title);
      expect(door).not.toContain(who(first).username + '<');
      await expect(page).toHaveTitle(/^로그인/);
      // 로그인 화면에서 뒤로 가도 앞사람의 화면은 그리지 않고, 그 자리에서 로그인해도 오늘이다.
      await page.goBack();
      await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();

      const sent = requests(page);
      await signIn(page, who(second));
      await expect(today(page)).toBeVisible();
      await expect(page).toHaveURL('/');
      await expect(page.getByLabel(/계정 메뉴/)).toHaveAccessibleName(
        new RegExp(who(second).username),
      );
      await page.waitForLoadState('networkidle');
      expect(sent.filter((path) => place.only.test(path))).toEqual([]);
      const html = await page.content();
      expect(html).not.toContain(place.title + '</h1>');
      expect(html).not.toContain('관리자만 볼 수 있는 화면입니다');

      await backShowsOnlyToday(
        page,
        3,
        [place.title + '</h1>', '관리자만 볼 수 있는 화면입니다'],
        place.only,
      );
    } finally {
      await context.close();
    }
  });
}

test('만료된 로그인에 이어 다른 계정이 로그인하면 오늘이고, 같은 계정이면 보던 주소를 서버에서 다시 읽는다', async ({
  page,
  browser,
}) => {
  const { context, people } = await prepare(browser, ['inspector']);
  const users = /^\/api\/session\/users/;
  const expire = async () => {
    await page.context().clearCookies();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(page.getByText(/로그인이 끝났습니다/)).toBeVisible();
    // 로그인한 사람이 없는 동안 앞 화면의 내용은 문서에 없다
    await expect(page.locator('.team-user-list')).toHaveCount(0);
    expect(await page.content()).not.toContain('사용자 관리');
  };
  try {
    await page.goto('/admin/users');
    await signIn(page, ADMIN);
    await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
    await expect(page.locator('.team-user-list')).toBeVisible();

    await expire();
    const again = requests(page);
    await signIn(page, ADMIN);
    await expect(page.locator('.team-user-list')).toBeVisible();
    await expect(page).toHaveURL('/admin/users');
    expect(again.filter((path) => users.test(path)).length).toBeGreaterThan(0);

    await expire();
    const sent = requests(page);
    await signIn(page, people[0]!);
    await expect(today(page)).toBeVisible();
    await expect(page).toHaveURL('/');
    await page.waitForLoadState('networkidle');
    expect(sent.filter((path) => users.test(path))).toEqual([]);
    await backShowsOnlyToday(page, 2, ['사용자 관리</h1>', '관리자만 볼 수 있는'], users);
  } finally {
    await context.close();
  }
});

test('첫 로그인으로 비밀번호를 정한 다음 사람도 앞사람의 주소가 아니라 오늘에서 시작한다', async ({
  page,
  browser,
}) => {
  const { context, admin } = await prepare(browser, []);
  const username = 'first-' + randomBytes(4).toString('hex');
  const password = 'harbour ' + randomBytes(10).toString('hex');
  const next = 'lantern ' + randomBytes(10).toString('hex');
  try {
    expect((await send(admin, '/api/session/users', 'POST', { username, password })).status).toBe(
      200,
    );
    await page.goto('/admin/users');
    await signIn(page, ADMIN);
    await expect(page.locator('.team-user-list')).toBeVisible();
    await page.context().clearCookies();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await signIn(page, { username, password });
    await expect(page.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    await expect(page).toHaveTitle(/^새 비밀번호 정하기/);
    const sent = requests(page);
    await page.getByLabel('새 비밀번호', { exact: true }).fill(next);
    await page.getByLabel('새 비밀번호 확인').fill(next);
    await page.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(today(page)).toBeVisible();
    await expect(page).toHaveURL('/');
    expect(sent.filter((path) => path.startsWith('/api/session/users'))).toEqual([]);
  } finally {
    await context.close();
  }
});

test('관리 화면의 주소에서 로그인해도 관리자가 아니면 오늘이고, 관리자면 그 화면이다', async ({
  page,
  browser,
}) => {
  const { context, people } = await prepare(browser, ['inspector']);
  const refusal = '관리자만 볼 수 있는 화면입니다';
  try {
    // 관리자가 관리 화면에서 로그아웃하고, 그 창에서 검사 담당자가 관리 주소를 다시 연다
    await page.goto('/admin/storage');
    await expect(
      page.getByText('Microsoft Edge 또는 Google Chrome에서 사용하십시오.'),
    ).toBeVisible();
    await signIn(page, ADMIN);
    await expect(page).toHaveURL('/admin/storage');
    await expect(page.locator('.admin-nav')).toBeVisible();
    const adminTab = await page.context().newPage();
    await adminTab.goto('/admin/users');
    await expect(adminTab.locator('.team-user-list')).toBeVisible();
    await adminTab.close();
    await signOut(page);
    for (const path of ['/admin/storage', '/users']) {
      await page.goto(path);
      await signIn(page, people[0]!);
      await expect(today(page)).toBeVisible();
      await expect(page).toHaveURL('/');
      expect(await page.content()).not.toContain(refusal);
      await signOut(page);
    }
    // 처음 여는 탭에서도 같다. 로그인한 뒤에 직접 연 관리 주소는 지금처럼 까닭을 말한다.
    const fresh = await page.context().newPage();
    await fresh.goto('/admin/users');
    await signIn(fresh, people[0]!);
    await expect(today(fresh)).toBeVisible();
    await expect(fresh).toHaveURL('/');
    await fresh.goto('/admin/users');
    await expect(fresh.getByRole('heading', { name: refusal })).toBeVisible();
  } finally {
    await context.close();
  }
});

test('다른 탭과 사내 계정에서 돌아온 주소: 로그인한 사람이 바뀌면 열려 있던 화면을 버린다', async ({
  page,
  browser,
}) => {
  const { context, people } = await prepare(browser, ['inspector']);
  const users = /^\/api\/session\/users/;
  try {
    await page.goto('/admin/users');
    await signIn(page, ADMIN);
    await expect(page.locator('.team-user-list')).toBeVisible();
    const other = await page.context().newPage();
    await other.goto('/admin/users');
    await expect(other.locator('.team-user-list')).toBeVisible();
    // 한 탭에서 로그아웃하면 다른 탭의 화면도 곧바로 사라진다
    await signOut(page);
    await expect(other.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
    await expect(other.locator('.team-user-list')).toHaveCount(0);
    // 사내 계정 로그인은 문서를 새로 열어 보던 주소로 돌아온다. 그 탭의 앞사람과 다르면 오늘이다.
    await signIn(page, people[0]!);
    await expect(today(page)).toBeVisible();
    const sent = requests(other);
    await other.goto('/admin/users');
    await expect(today(other)).toBeVisible();
    await expect(other).toHaveURL('/');
    expect(sent.filter((path) => users.test(path))).toEqual([]);

    // 열어 둔 탭은 다른 탭에서 사람이 바뀐 것을 알면 오늘을 새로 연다
    const project = await other.context().newPage();
    await project.goto('/help');
    await expect(project.getByRole('heading', { level: 1 }).first()).toBeVisible();
    await page.context().clearCookies();
    const login = await page.request.post('/api/session/login', {
      data: ADMIN,
      headers: { Origin: new URL(page.url()).origin },
    });
    expect(login.status()).toBe(200);
    await project.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(today(project)).toBeVisible();
    await expect(project).toHaveURL('/');
    await expect(project.getByLabel(/계정 메뉴/)).toHaveAccessibleName(/admin/);
  } finally {
    await context.close();
  }
});

test('저장하지 않은 박스가 있는 앞사람의 탭에 남기로 해도 앞사람의 화면과 요청은 없다', async ({
  page,
  browser,
}) => {
  const { context, admin, people } = await prepare(browser, ['manager', 'manager']);
  const [one, two] = people as [Person, Person];
  await page.setViewportSize({ width: 1366, height: 900 });
  try {
    const { id } = await withPhoto(admin, 'detection', people);
    expect(
      (await send(admin, `/api/v2/projects/${id}/labels`, 'POST', { name: '긁힘' })).status,
    ).toBeLessThan(300);
    const saved = async () =>
      JSON.stringify((await send(admin, `/api/v2/projects/${id}/photos`)).value.items);
    const before = await saved();
    await page.goto(`/p/${id}/data`);
    await signIn(page, one);
    const canvas = page.getByRole('group', { name: /마우스로 드래그하여 박스를 지정합니다/ });
    await expect(canvas).toBeVisible();
    await expect(page.getByRole('button', { name: '긁힘', exact: true })).toBeVisible();
    await expect
      .poll(() =>
        page
          .getByRole('img', { name: 'plate.png' })
          .first()
          .evaluate((img: HTMLImageElement) => img.naturalWidth),
      )
      .toBeGreaterThan(0);
    // 서버에 닿지 않아 저장하지 못한 박스를 남긴다
    let refused = 0;
    await page.route('**/annotation', (route) => {
      refused++;
      return route.abort();
    });
    await drag(page, canvas, [0.1, 0.15], [0.4, 0.4]);
    await expect.poll(() => refused).toBeGreaterThan(0);

    const second = await secondTab(page);
    await page.unroute('**/annotation');
    const questions: string[] = [];
    page.on('dialog', (dialog) => {
      questions.push(dialog.type());
      // 이 물음의 취소는 이 페이지에 남는 것이다
      void dialog.dismiss();
    });
    const sent = requests(page);
    await signIn(second, two);
    await expect(today(second)).toBeVisible();
    await expect(page.getByText('이 PC에서 다른 사람이 로그인했으므로')).toBeVisible();
    expect(questions).toEqual(['beforeunload']);
    await expect(canvas).toHaveCount(0);
    await expect(page.locator('button, a, input, select, textarea, [role=button]')).toHaveCount(1);
    expect(await page.locator('body').innerText()).toMatch(
      /^로그인한 사람이 바뀌었습니다\s+이 PC에서 다른 사람이 로그인했으므로 앞사람의 화면을 닫았습니다\.\s+오늘 열기\s*$/,
    );
    expect(await page.title()).not.toContain('탭 두 개');
    // 남은 단축키와 미뤄 둔 저장도 아무것도 보내지 않는다
    await page.keyboard.press('Control+z');
    await page.keyboard.press('ArrowRight');
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.waitForTimeout(1500);
    expect(sent.filter((path) => path !== '/api/session/me')).toEqual([]);
    expect(await saved()).toBe(before);

    await page.getByRole('button', { name: '오늘 열기' }).click();
    await expect(today(page)).toBeVisible();
    await expect(page).toHaveURL('/');
    await expect(page.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(two.username));
    expect(questions).toHaveLength(1);
    // 같은 사진을 열어도 앞사람의 복구본이나 복원 안내가 보이지 않는다.
    await page.goto(`/p/${id}/data`);
    await expect(canvas).toBeVisible();
    await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
    await expect(page.locator('.stage button.box')).toHaveCount(0);
    await expect(page.locator('.mask-recovery')).toHaveCount(0);
  } finally {
    await context.close();
  }
});

test('저장하지 못한 읽기 초안은 다음 사람의 로그인으로 보내지 않고, 본인이 그 창에서 로그인하면 묻고 저장한다', async ({
  page,
  browser,
}) => {
  const { context, admin, people } = await prepare(browser, ['manager', 'manager']);
  const [one, two] = people as [Person, Person];
  await page.setViewportSize({ width: 1600, height: 900 });
  try {
    const { status, id } = await withPhoto(admin, 'text_reading', people);
    test.info().annotations.push({
      type: 'reading',
      description: status === 201 ? 'checked' : `not available here: ${status}`,
    });
    test.skip(status !== 201, '문자 읽기 모델이 없는 서버');
    const path = `/api/v2/projects/${id}/ocr/region-draft`;
    const line = page.locator('.reading-bar .save-line');
    const pattern = page.getByLabel('형식', { exact: true });
    await page.goto(`/p/${id}/data`);
    await signIn(page, one);
    await drag(
      page,
      page.getByRole('application', { name: /참조 사진 위의 영역 편집/ }),
      [0.05, 0.1],
      [0.6, 0.5],
    );
    await pattern.fill('KA-######');
    await expect(line).toContainText('서버에 저장됨');
    await page.route('**/ocr/region-draft', (route) => route.abort());
    await pattern.fill('KB-######');
    await expect(line.getByRole('button')).toBeVisible();

    const second = await secondTab(page);
    await page.unroute('**/ocr/region-draft');
    const writes: string[] = [];
    page.context().on('request', (r) => {
      if (r.method() === 'PUT' && r.url().endsWith('/ocr/region-draft')) writes.push(r.url());
    });
    await signIn(second, two);
    await expect(today(second)).toBeVisible();
    await expect(today(page)).toBeVisible();
    await expect(page.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(two.username));
    await page.waitForTimeout(1000);
    expect(writes).toEqual([]);
    expect((await send(second, path)).value.draft).toBeNull();

    const kept = async () => (await send(page, path)).value.draft?.regions[0].rule.pattern;
    // 2026-12-30의 결정: 문서를 다시 읽은 창은 스스로 이어 보내지 않고 한 번 묻는다
    const chooseFound = async (value: string) => {
      await expect(line).toContainText('저장하지 못한 초안이 남아 있');
      expect(await kept()).not.toBe(value);
      await line.getByRole('button', { name: '남아 있던 초안 사용' }).click();
      await expect.poll(kept).toBe(value);
    };

    // 다른 창에는 보내지 않은 내용이 없다. 본인이 그 창에서 다시 로그인하면 그 프로젝트에서 묻는다
    await signOut(second);
    await second.close();
    await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
    await signIn(page, one);
    await expect(today(page)).toBeVisible();
    await page.goto(`/p/${id}/data`);
    await chooseFound('KB-######');

    // 보내지 못한 채 로그아웃하려 하면 요청하기 전에 묻는다
    const first = page.locator('.reading-main').getByRole('button', { name: /^영역 1 왼쪽/ });
    await first.click();
    await page.route('**/ocr/region-draft', (route) => route.abort());
    await pattern.fill('KC-######');
    await expect(line.getByRole('button')).toBeVisible();
    const logouts: string[] = [];
    page.on('request', (r) => {
      if (r.method() === 'POST' && r.url().endsWith('/api/session/logout')) logouts.push(r.url());
    });
    const ask = page.getByRole('alertdialog');
    const leave = async () => {
      await page.getByLabel(/계정 메뉴/).click();
      await page.getByRole('button', { name: '로그아웃', exact: true }).click();
    };
    await leave();
    await expect(ask).toContainText('저장하지 못한 문자 읽기 초안이 있습니다');
    if (process.env.MV_CAPTURE_DIR)
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(300);
        await page.screenshot({ path: `${process.env.MV_CAPTURE_DIR}/sign-out-${width}.png` });
      }
    await ask.getByRole('button', { name: '로그아웃하지 않기' }).click();
    await expect(pattern).toHaveValue('KC-######');
    expect(logouts).toEqual([]);
    await leave();
    await ask.getByRole('button', { name: '로그아웃', exact: true }).click();
    await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
    expect(logouts).toHaveLength(1);
    await page.unroute('**/ocr/region-draft');
    await signIn(page, one);
    await expect(today(page)).toBeVisible();
    await page.goto(`/p/${id}/data`);
    await chooseFound('KC-######');

    // 서버가 로그인을 끝내면 떠나기 전에 물을 수 없다. 같은 창에서 같은 계정으로 돌아오면 편집기가 묻는다.
    // 창의 저장소까지 쓸 수 없으면(둘째) 문서를 다시 읽지 않으므로 묻지 않고 이어서 저장한다
    const questions: string[] = [];
    for (const [value, full] of [
      ['KD-######', false],
      ['KE-######', true],
    ] as const) {
      await page.goto(`/p/${id}/data`);
      await first.click();
      if (full)
        await page.evaluate(() => {
          Storage.prototype.setItem = () => {
            throw new DOMException('full', 'QuotaExceededError');
          };
        });
      await page.route('**/ocr/region-draft', (route) => route.abort());
      await pattern.fill(value);
      await expect(line.getByRole('button')).toBeVisible();
      const heard = (dialog: Dialog) => {
        questions.push(dialog.type());
        void dialog.accept();
      };
      page.on('dialog', heard);
      await page.context().clearCookies();
      await page.evaluate(() => window.dispatchEvent(new Event('focus')));
      await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
      await page.unroute('**/ocr/region-draft');
      await signIn(page, one);
      if (!full) await chooseFound(value);
      await expect(line).toContainText('서버에 저장됨');
      await first.click();
      await expect(pattern).toHaveValue(value);
      expect(await kept()).toBe(value);
      page.off('dialog', heard);
    }
    expect(questions).toEqual([]);
  } finally {
    await context.close();
  }
});

test('창의 저장소가 거절한 읽기 초안이 있으면 다른 계정과 사내 계정으로 로그인하기 전에 묻는다', async ({
  page,
  browser,
}) => {
  test.setTimeout(120_000);
  const { context, admin, people } = await prepare(browser, ['manager', 'manager']);
  const [one, two] = people as [Person, Person];
  await page.setViewportSize({ width: 1600, height: 900 });
  try {
    const { status, id } = await withPhoto(admin, 'text_reading', people);
    test.skip(status !== 201, '문자 읽기 모델이 없는 서버');
    await page.route('**/api/session/sign-in-options', (route) =>
      route.fulfill({ json: { sso: { name: '사내 계정' } } }),
    );
    await page.route('**/api/session/sso/start**', (route) =>
      route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<h1>사내 로그인</h1>' }),
    );
    const sent: string[] = [];
    page.on('request', (r) => {
      const path = new URL(r.url()).pathname;
      if (path.endsWith('/session/login') || path.endsWith('/sso/start')) sent.push(path);
    });
    const leaving: string[] = [];
    page.on('dialog', (dialog) => {
      leaving.push(dialog.type());
      void dialog.accept();
    });
    const pattern = page.getByLabel('형식', { exact: true });
    const line = page.locator('.reading-bar .save-line');
    const door = page.getByRole('heading', { name: '로그인', exact: true, includeHidden: true });
    const ask = page.getByRole('alertdialog');
    const company = page.getByRole('button', { name: '사내 계정으로 로그인' });
    /** 초안을 그리고 저장하지 못한 채 로그인이 끝난다 */
    const interrupted = async (value: string, refused: boolean) => {
      await page
        .locator('.reading-main')
        .getByRole('button', { name: /^영역 1 왼쪽/ })
        .click();
      if (refused)
        await page.evaluate(() => {
          Storage.prototype.setItem = () => {
            throw new DOMException('full', 'QuotaExceededError');
          };
        });
      await page.route('**/ocr/region-draft', (route) => route.abort());
      await pattern.fill(value);
      await expect(line.getByRole('button')).toBeVisible();
      await page.context().clearCookies();
      await page.evaluate(() => window.dispatchEvent(new Event('focus')));
      await expect(door).toBeVisible();
      await page.unroute('**/ocr/region-draft');
      sent.length = leaving.length = 0;
    };
    const url = `/p/${id}/data`;
    await page.goto(url);
    await signIn(page, one);
    await drag(
      page,
      page.getByRole('application', { name: /참조 사진 위의 영역 편집/ }),
      [0.05, 0.1],
      [0.6, 0.5],
    );
    await expect(line).toContainText('서버에 저장됨');
    await interrupted('KA-######', true);

    // 답하기 전에는 아무 요청도 이동도 없고, 안전한 답이 기본이다. 대소문자나 빈칸만 달라도 묻는다
    const shots = async (name: string) => {
      if (!process.env.MV_CAPTURE_DIR) return;
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(300);
        await page.screenshot({ path: `${process.env.MV_CAPTURE_DIR}/${name}-${width}.png` });
      }
    };
    for (const username of [two.username, one.username.toUpperCase(), ` ${one.username}`]) {
      await signIn(page, { ...two, username });
      await expect(ask).toContainText('초안 1개');
      await expect(ask.getByRole('button', { name: '로그인하지 않기' })).toBeFocused();
      if (username === two.username) await shots('loss-account');
      await page.keyboard.press(username === two.username ? 'Enter' : 'Escape');
      await expect(ask).toBeHidden();
    }
    for (const key of ['Enter', 'Escape']) {
      await company.click();
      await expect(ask).toContainText('초안 1개');
      await expect(ask.getByRole('button', { name: '이동하지 않기' })).toBeFocused();
      if (key === 'Enter') await shots('loss-company');
      await page.keyboard.press(key);
      await expect(ask).toBeHidden();
      await expect(company).toBeEnabled();
    }
    expect([sent, leaving]).toEqual([[], []]);
    expect(new URL(page.url()).pathname).toBe(url);

    // 같은 사람의 비밀번호 로그인은 묻지 않고, 메모리의 초안을 이어서 저장한다
    await signIn(page, one);
    await expect(line).toContainText('서버에 저장됨');
    await page
      .locator('.reading-main')
      .getByRole('button', { name: /^영역 1 왼쪽/ })
      .click();
    await expect(pattern).toHaveValue('KA-######');

    // 버리기로 고른 때만 나간다. 브라우저가 한 번 더 묻지 않는다
    await interrupted('KB-######', true);
    await company.click();
    await ask.getByRole('button', { name: '초안을 버리고 이동' }).click();
    await expect(page.getByRole('heading', { name: '사내 로그인' })).toBeVisible();
    expect([sent, leaving]).toEqual([['/api/session/sso/start'], []]);

    // 창의 저장소에 남은 초안은 지금처럼 이 물음 없이 간다
    await page.goto(url);
    await signIn(page, one);
    await expect(line).toContainText('같은 계정으로 다른 PC에서');
    await interrupted('KC-######', false);
    await company.click();
    await expect(page.getByRole('heading', { name: '사내 로그인' })).toBeVisible();
    expect([sent, leaving]).toEqual([['/api/session/sso/start'], ['beforeunload']]);
    await page.goto(url);
    await signIn(page, one);
    await expect(line).toContainText('저장하지 못한 초안이 남아 있');
    await line.getByRole('button', { name: '서버의 초안 사용' }).click();
    await expect(line).toContainText('같은 계정으로 다른 PC에서');

    await interrupted('KD-######', true);
    await signIn(page, two);
    await ask.getByRole('button', { name: '초안을 버리고 로그인' }).click();
    await expect(today(page)).toBeVisible();
    await expect(page.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(two.username));
    expect(sent).toEqual(['/api/session/login']);
  } finally {
    await context.close();
  }
});

test('로그인이 끝날 때 여러 요청이 함께 거절되어도 사내 계정 단추가 남는다', async ({ page }) => {
  let answer!: () => void;
  const held = new Promise<void>((resolve) => {
    answer = resolve;
  });
  let reads = 0;
  await page.route('**/api/session/sign-in-options', async (route) => {
    if (++reads > 1) await held;
    await route.fulfill({ json: { sso: { name: '사내 계정' } } });
  });
  await page.goto('/help');
  await signIn(page, ADMIN);
  await expect(page.getByLabel(/계정 메뉴/)).toBeVisible();
  await page.context().clearCookies();
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
  // 같은 순간에 거절된 다른 요청의 알림이 늦게 온다
  await page.evaluate(() =>
    window.dispatchEvent(
      new CustomEvent('mv-expired', { detail: { reason: 'ended', unsaved: null } }),
    ),
  );
  answer();
  await expect(page.getByRole('button', { name: '사내 계정으로 로그인' })).toBeVisible();
});

test('사내 계정으로 다른 사람이 로그인해도 열려 있던 다른 탭이 곧바로 오늘을 연다', async ({
  page,
  browser,
}) => {
  test.skip(!process.env.MODU_OIDC_ISSUER, 'Requires the test identity provider.');
  const { context, admin, people } = await prepare(browser, ['inspector']);
  const username = 'sso-' + randomBytes(4).toString('hex');
  const company = async (target: Page) => {
    await target.getByRole('button', { name: '사내 계정으로 로그인' }).click();
    await target.getByLabel('사용자').fill(username);
    await target.getByRole('button', { name: '로그인', exact: true }).click();
  };
  const guest = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    const applicant = await guest.newPage();
    await applicant.goto('/');
    await company(applicant);
    await expect(applicant.getByRole('alert')).toContainText('계정 사용 신청을 받았습니다.');
    const { users } = await userPages(admin);
    const { id } = users.find((u: { username: string }) => u.username === username);
    expect(
      (await send(admin, `/api/session/users/${id}`, 'PATCH', { disabled: false })).status,
    ).toBe(200);

    await page.goto('/help');
    await signIn(page, people[0]!);
    await expect(page.getByLabel(/계정 메뉴/)).toBeVisible();
    await expect(page).toHaveURL('/help');
    const second = await secondTab(page);
    await company(second);
    await expect(today(second)).toBeVisible();
    // 60초마다 하는 확인이나 창의 포커스를 기다리지 않는다
    await expect(today(page)).toBeVisible();
    await expect(page.getByLabel(/계정 메뉴/)).toHaveAccessibleName(new RegExp(username));
  } finally {
    await guest.close();
    await context.close();
  }
});

test('브라우저가 되살린 화면은 누구의 로그인인지 확인할 때까지 가린다', async ({ page }) => {
  await page.goto('/admin/users');
  await signIn(page, ADMIN);
  await expect(page.locator('.team-user-list')).toBeVisible();
  let answer!: () => void;
  const held = new Promise<void>((resolve) => {
    answer = resolve;
  });
  await page.route('**/api/session/me', async (route) => {
    await held;
    await route.continue();
  });
  // 시험 브라우저는 되살리기(뒤로-앞으로 캐시)를 끄고 돌므로 브라우저가 보내는 두 사건을 그대로 보낸다.
  await page.evaluate(() => {
    window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }));
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }));
  });
  await expect(page.locator('.team-user-list')).toBeHidden();
  answer();
  await expect(page.locator('.team-user-list')).toBeVisible();
});

test('사진 쌍과 읽기 영역의 초안은 다음 계정에 보이지 않고 그 계정의 초안으로 올라가지 않는다', async ({
  page,
  browser,
}) => {
  const { context, admin, people, project } = await prepare(browser, ['manager', 'manager']);
  const [one, two] = people as [Person, Person];
  const pairs = {
    mode: 'real',
    real: [{ highPhotoId: 'draft-high', lowPhotoId: 'draft-low', scene: 'draft-scene' }],
    synthetic: [],
  };
  const reading = await send(admin, '/api/v2/projects', 'POST', {
    name: '읽기 초안',
    task: 'text_reading',
  });
  const readable = reading.status === 201;
  if (readable)
    for (const { id } of people)
      expect(
        (
          await send(admin, `/api/v2/projects/${reading.value.id}/access/assignment`, 'PUT', {
            userId: id,
            role: 'manager',
          })
        ).status,
      ).toBe(200);
  const heading = page.getByRole('heading', { name: /고른 쌍/ });
  const openPairs = async () => {
    await page.goto(`/p/${project.id}/train/enhancement`);
    await page.getByRole('tab', { name: '사진 쌍 복원 학습' }).click();
  };
  try {
    await page.goto('/');
    await signIn(page, one);
    await expect(today(page)).toBeVisible();
    // 이 사람의 저장하지 않은 초안과, 작성자가 없는 이전 버전의 초안
    await page.evaluate(
      ({ owner, project, reading, pairs }) => {
        const draft = (id: string) =>
          JSON.stringify({ referencePhotoId: id, regions: [], calibration: [] });
        localStorage.setItem(`mv-enh-pairs-team/${owner}/${project}`, JSON.stringify(pairs));
        localStorage.setItem(`mv-enh-pairs-${project}`, JSON.stringify(pairs));
        localStorage.setItem(`mv-reading-draft:team/${owner}/${reading}`, draft('own'));
        localStorage.setItem(`mv-reading-draft:${reading}`, draft('old'));
      },
      { owner: one.id, project: project.id, reading: reading.value?.id ?? 'none', pairs },
    );
    await openPairs();
    await expect(heading).toContainText('1개');

    await signOut(page);
    const writes: string[] = [];
    page.on('request', (r) => {
      if (r.method() === 'PUT' && r.url().endsWith('/ocr/region-draft'))
        writes.push(r.postData() ?? '');
    });
    await signIn(page, two);
    await expect(today(page)).toBeVisible();
    await openPairs();
    await expect(page.getByText('고른 쌍이 없습니다.')).toBeVisible();
    if (readable) {
      const loaded = page.waitForResponse((r) => r.url().endsWith('/ocr/region-draft'));
      await page.goto(`/p/${reading.value.id}/data`);
      expect((await (await loaded).json()).draft).toBeNull();
      await page.waitForLoadState('networkidle');
      await page.waitForTimeout(1000);
      expect(writes.filter((body) => /own|old/.test(body))).toEqual([]);
      const mine = await send(page, `/api/v2/projects/${reading.value.id}/ocr/region-draft`);
      expect(mine.value.draft?.referencePhotoId ?? null).toBeNull();
    }
    // 아무것도 지우지 않았다: 돌아온 본인에게는 그대로 있다
    expect(
      await page.evaluate((id) => localStorage.getItem(`mv-enh-pairs-${id}`), project.id),
    ).toBe(JSON.stringify(pairs));
    await signOut(page);
    await signIn(page, one);
    await expect(today(page)).toBeVisible();
    await openPairs();
    await expect(heading).toContainText('1개');
    test.info().annotations.push({
      type: 'reading',
      description: readable ? 'checked' : `not available here: ${reading.status}`,
    });
  } finally {
    await context.close();
  }
});

test('사용 중지는 묻기 전에는 아무것도 하지 않고, 아니요면 그대로이며, 끝나면 누구를 중지했는지 알린다', async ({
  page,
  browser,
}) => {
  const { context, people } = await prepare(browser, ['inspector']);
  const target = people[0]!;
  const own = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    const person = await own.newPage();
    await person.goto('/');
    await signIn(person, target);
    await expect(today(person)).toBeVisible();
    await page.goto('/admin/users');
    await signIn(page, ADMIN);
    const row = page.locator('.team-user-list tbody tr').filter({ hasText: target.username });
    await manage(row);
    await row.getByRole('textbox').first().fill('김검사');
    await row.getByRole('button', { name: '이름 저장' }).click();
    await expect(row.getByRole('rowheader')).toContainText('김검사');
    let writes = 0;
    page.on('request', (r) => {
      if (r.method() !== 'GET' && new URL(r.url()).pathname.startsWith('/api/session/users'))
        writes++;
    });
    const stop = row.getByRole('button', { name: '사용 중지', exact: true });
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await stop.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await stop.focus();
      await page.keyboard.press('Shift+Tab');
      await expect(page.locator(':focus')).toBeInViewport({ ratio: 1 });
      await page.keyboard.press('Tab');
      await expect(stop).toBeFocused();
      await expect(stop).toBeInViewport({ ratio: 1 });
      if (process.env.SB_SHOTS) {
        for (const colorScheme of ['light', 'dark'] as const) {
          await page.emulateMedia({ colorScheme });
          await page.waitForTimeout(200);
          await page.screenshot({
            path: `${process.env.SB_SHOTS}/users-${width}-${colorScheme}.png`,
          });
        }
      }
      if (width === 1920) {
        const temporary = row.getByRole('button', { name: '임시 비밀번호 만들기' });
        expect(
          Math.abs((await stop.boundingBox())!.y - (await temporary.boundingBox())!.y),
        ).toBeGreaterThan(28);
      }
    }
    const question = page.getByRole('alertdialog');
    await stop.click();
    await expect(question).toContainText(
      `‘김검사 (${target.username})’의 사용을 중지하시겠습니까?`,
    );
    await expect(question).toContainText('다시 로그인할 수 없습니다');
    await expect(question).toContainText('지금 맡은 확인이 없습니다.');
    await expect(question.getByRole('button', { name: '아니요' })).toBeFocused();
    await question.getByRole('button', { name: '아니요' }).click();
    await expect(question).toHaveCount(0);
    await expect(stop).toBeEnabled();
    await stop.click();
    await page.keyboard.press('Escape');
    await expect(question).toHaveCount(0);
    expect(writes).toBe(0);
    expect((await send(person, '/api/session/me')).status).toBe(200);

    await stop.click();
    await question.getByRole('button', { name: '사용 중지', exact: true }).click();
    const update = page.locator('.team-user-update');
    await expect(update).toContainText(`‘김검사 (${target.username})’의 사용을 중지했습니다.`);
    await expect(row).toContainText('사용 중지됨');
    expect(writes).toBe(1);
    // 물음이 말한 대로다: 로그인이 바로 끝나고 다시 들어올 수 없으며, 재개하면 다시 들어온다
    expect((await send(person, '/api/session/me')).status).toBe(401);
    await person.goto('/');
    await signIn(person, target);
    await expect(person.getByRole('alert')).toContainText('로그인 아이디와 비밀번호를 확인');
    await row.getByRole('button', { name: '사용 재개' }).click();
    await expect(update).toContainText('계정 사용을 재개했습니다.');
    await expect(question).toHaveCount(0);
    await signIn(person, target);
    await expect(today(person)).toBeVisible();
  } finally {
    await own.close();
    await context.close();
  }
});

test('만든 임시 비밀번호로 추가한 사람이 로그인하고, 비밀번호는 전달할 때까지만 화면에 있다', async ({
  page,
  browser,
}) => {
  await page.goto('/admin/users');
  await signIn(page, ADMIN);
  await openNewUser(page);
  const form = page.locator('form.team-add');
  const username = 'hand-' + randomBytes(4).toString('hex');
  await form.getByLabel('로그인 아이디').fill(username);
  const field = form.locator('#new-password');
  const make = form.getByRole('button', { name: '임시 비밀번호 만들기' });
  const values: string[] = [];
  for (let i = 0; i < 2; i++) {
    await make.click();
    values.push(await field.inputValue());
  }
  expect(values[0] !== values[1]).toBe(true);
  await expect(field).toBeFocused();
  // 브라우저가 관리자의 비밀번호로 저장하겠느냐고 묻는 암호 칸이 이 양식에는 없다
  await expect(form.locator('input[type=password]')).toHaveCount(0);
  await expect(field).toHaveAttribute('autocomplete', 'off');
  await expect(field).toHaveAttribute('spellcheck', 'false');
  // 안내는 그 칸의 바로 아래에 있다
  for (const [input, text] of [
    ['#new-user', '나중에 바꿀 수 없습니다'],
    ['#new-display-name', '화면에서 사람을 부르는 이름'],
    ['#new-password', '처음 로그인할 때 본인이 새로 정합니다'],
  ] as const) {
    await expect(form.locator('.field', { has: page.locator(input) })).toContainText(text);
    await expect(form.locator(input)).toHaveAccessibleDescription(new RegExp(text));
  }
  await expect(field).toHaveAccessibleDescription(/12자 이상이어야/);
  await expect(form.locator('#new-password-rule')).toBeHidden();
  await form.getByRole('button', { name: '규칙 보기' }).click();
  await expect(form.locator('#new-password-rule')).toBeVisible();
  await expect(form).toContainText('팀 전체 기본 역할이 ‘보기 전용’인 프로젝트에서는');
  await expect(form).toContainText('프로젝트 설정 → 사람과 역할');

  await form.getByRole('button', { name: '사용자 추가' }).click();
  const handover = page.getByRole('group', { name: `‘${username}’에게 전달할 임시 비밀번호` });
  await expect.poll(async () => (await handover.innerText()).includes(values[1]!)).toBe(true);
  await expect.poll(async () => (await field.inputValue()) === '').toBe(true);
  const kept = await page.evaluate(() =>
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
  );
  for (const value of values) expect(kept.includes(value)).toBe(false);

  const own = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    const person = await own.newPage();
    await person.goto('/');
    await signIn(person, { username, password: values[1]! });
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
  } finally {
    await own.close();
  }
  await handover.getByRole('button', { name: '화면에서 지우기' }).click();
  await expect(handover).toHaveCount(0);
  expect((await page.content()).includes(values[1]!)).toBe(false);
});

test('사용자 목록에서 재설정한 임시 비밀번호로 그 사람이 로그인하고, 비밀번호는 전달할 때까지만 화면에 있다', async ({
  page,
  browser,
}) => {
  const { context, people } = await prepare(browser, ['inspector']);
  const { username } = people[0]!;
  const logs: string[] = [];
  page.on('console', (message) => logs.push(message.text()));
  const own = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    await page.goto('/admin/users');
    await signIn(page, ADMIN);
    const row = page.locator('.team-user-list tbody tr').filter({ hasText: username });
    await manage(row);
    const field = row.getByLabel(username + '의 새 비밀번호');
    await expect(row.locator('input[type=password]')).toHaveCount(0);
    await expect(field).toHaveAttribute('autocomplete', 'off');
    await expect(field).toHaveAttribute('spellcheck', 'false');
    const make = row.getByRole('button', { name: '임시 비밀번호 만들기' });
    const values: string[] = [];
    for (let i = 0; i < 2; i++) {
      await make.click();
      values.push(await field.inputValue());
    }
    expect(values[0] !== values[1]).toBe(true);
    await expect(field).toBeFocused();
    await row.getByRole('button', { name: '비밀번호 재설정' }).click();
    const handover = page.getByRole('group', { name: `‘${username}’에게 전달할 임시 비밀번호` });
    await expect.poll(async () => (await handover.innerText()).includes(values[1]!)).toBe(true);
    await expect.poll(async () => (await field.inputValue()) === '').toBe(true);
    await expect(row).toContainText('임시 비밀번호');
    // 다른 칸에 입력해 결과 문장이 사라져도 전달하기 전의 비밀번호는 남는다
    await page.getByLabel('사용자 찾기').fill(username);
    await expect(handover).toBeVisible();
    const kept = await page.evaluate(() =>
      JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    );
    for (const value of values) {
      expect(kept.includes(value)).toBe(false);
      expect(logs.join('\n').includes(value)).toBe(false);
    }
    const person = await own.newPage();
    await person.goto('/');
    await signIn(person, { username, password: values[1]! });
    await expect(person.getByRole('heading', { name: '새 비밀번호 정하기' })).toBeVisible();
    await handover.getByRole('button', { name: '화면에서 지우기' }).click();
    await expect(handover).toHaveCount(0);
    expect((await page.content()).includes(values[1]!)).toBe(false);
  } finally {
    await own.close();
    await context.close();
  }
});

test('1366x768에서 새 사용자 양식의 추가 단추가 화면을 내리지 않아도 보인다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/users');
  await signIn(page, ADMIN);
  await expect(page.locator('.team-user-list')).toBeVisible();
  await openNewUser(page);
  const add = page.getByRole('button', { name: '사용자 추가' });
  await expect(add).toBeEnabled();
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  await expect(add).toBeInViewport({ ratio: 1 });
});

/** 옆으로 넘기지 않은 채 창 안에 다 들어오지 않는 단추와 입력란 */
const outside = (row: Locator) =>
  row.evaluate((tr) => {
    const list = tr.closest('fieldset')!.getBoundingClientRect();
    return [...tr.querySelectorAll('button, input')]
      .map((el) => ({
        name: el.textContent || el.getAttribute('aria-label'),
        box: el.getBoundingClientRect(),
      }))
      .filter(
        ({ box }) =>
          box.width === 0 ||
          box.left < Math.max(0, list.left) ||
          box.right > Math.min(document.documentElement.clientWidth, list.right),
      )
      .map(({ name }) => name);
  });

test('150% 배율(911x512)에서도 사용자 줄의 단추와 입력란이 옆으로 넘기지 않고 모두 창 안에 있다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 911, height: 512 });
  let methods = false;
  await page.route('**/api/session/users', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    const data = await response.json();
    const row = (id: string, extra: object) => ({
      ...data.users[0],
      administrator: 0,
      disabled: 0,
      sso_pending: false,
      sso_linked: false,
      sso_identity: null,
      password_login: true,
      password_change_required: false,
      id,
      username: id,
      display_name: id,
      ...extra,
    });
    await route.fulfill({
      response,
      json: {
        ...data,
        sso: methods ? { name: '사내 계정', newAccounts: 'approve' } : null,
        users: [
          ...data.users.filter((u: { username: string }) => u.username === 'admin'),
          row('narrow-plain', { display_name: '김검사' }),
          row('narrow-long-' + 'k'.repeat(60), {
            display_name: '야간 품질 검토 '.repeat(5),
            password_change_required: true,
          }),
          row('narrow-stopped', { disabled: 1 }),
          ...(methods
            ? [
                row('narrow-linked', {
                  sso_linked: true,
                  sso_identity: 'narrow.' + 'k'.repeat(50) + '@example.invalid',
                }),
                row('narrow-waiting', { disabled: 1, sso_pending: true, sso_linked: true }),
                row('narrow-enabled', { sso_pending: true, sso_linked: true }),
              ]
            : []),
        ],
      },
    });
  });
  // 로그인 방식 칸과 `연결 해제`는 사내 계정을 켠 설치에만 있다
  await page.route('**/api/session/sign-in-options', (route) =>
    route.fulfill({ json: { sso: methods ? { name: '사내 계정' } : null } }),
  );
  await page.goto('/admin/users');
  await signIn(page, ADMIN);
  await expect(page.locator('.team-user-list')).toBeVisible();
  for (methods of [false, true]) {
    await page.reload();
    const list = page.locator('.team-user-list');
    const rows = list.locator('tbody tr');
    await expect(rows).toHaveCount(methods ? 7 : 4);
    await expect(list.getByRole('columnheader', { name: '로그인 방식' })).toHaveCount(
      methods ? 1 : 0,
    );
    for (const row of await rows.all()) {
      await row.scrollIntoViewIfNeeded();
      await manage(row);
      const name = await row.getByRole('rowheader').innerText();
      expect(await outside(row), name).toEqual([]);
    }
    expect(await list.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      911,
    );
  }
});

test('사진 전송을 예약한 뒤 다른 계정으로 바뀌면 사진을 보내지 않는다', async ({
  page,
  browser,
}) => {
  const { context, people, project } = await prepare(browser, ['manager']);
  try {
    await page.goto('/');
    await signIn(page, people[0]!);
    await expect(today(page)).toBeVisible();
    await page.goto(`/p/${project.id}/data`);
    const uploads = requests(page);
    let reserved = false;
    await page.route('**/imports/reserve', async (route) => {
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      await page.context().clearCookies();
      const login = await page.request.post('/api/session/login', {
        data: ADMIN,
        headers: { Origin: new URL(page.url()).origin },
      });
      expect(login.status()).toBe(200);
      reserved = true;
      await route.fulfill({ response });
    });
    const button = page.getByRole('button', { name: '폴더 선택' }).first();
    await expect(button).toBeVisible();
    const chooser = page.waitForEvent('filechooser');
    await button.click();
    await (await chooser).setFiles(writeFolder(test.info().outputDir, 2));
    await expect.poll(() => reserved).toBe(true);
    await expect(today(page)).toBeVisible();
    expect(uploads).not.toContain(`/api/v2/projects/${project.id}/imports`);
  } finally {
    await context.close();
  }
});

test('로그인 확인에 실패하면 사용자 추가와 변경을 보내지 않고 입력을 보존한다', async ({
  page,
}) => {
  await page.goto('/admin/users');
  await signIn(page, ADMIN);
  const row = page.locator('.team-user-list tbody tr').first();
  await manage(row);
  await openNewUser(page);
  const display = row.locator('input[name=display_name]');
  await display.fill('보존할 이름');
  const form = page.locator('.team-add');
  await form.locator('#new-user').fill('trial-' + randomBytes(5).toString('hex'));
  const password = form.locator('#new-password');
  const temporary = 'T1!' + randomBytes(15).toString('hex');
  await password.fill(temporary);
  // 계정 확인을 가로채기 전에 프로젝트별 역할을 모두 읽어야 추가 양식을 쓸 수 있다.
  await expect(form.getByRole('button', { name: '사용자 추가', exact: true })).toBeEnabled();
  let writes = 0;
  await page.route('**/api/session/users**', (route) => {
    if (route.request().method() === 'GET') return route.continue();
    writes++;
    return route.abort();
  });
  let failure = 'server';
  await page.route('**/api/session/me', (route) =>
    failure === 'server'
      ? route.fulfill({ status: 500 })
      : failure === 'offline'
        ? route.abort()
        : route.fulfill({ json: { id: 'different' } }),
  );
  await page.evaluate(() => {
    document.cookie = '__Host-mv-csrf=changed; Path=/; Secure';
  });
  const note = '로그인한 계정을 확인할 수 없어 변경 요청을 보내지 않았으니 다시 시도하십시오.';
  for (failure of ['server', 'offline']) {
    await row.getByRole('button', { name: '이름 저장' }).click();
    await expect(row.getByRole('alert')).toContainText(note);
    await form.getByRole('button', { name: '사용자 추가', exact: true }).click();
    await expect(page.locator('.team-user-update')).toContainText(note);
    await expect(display).toHaveValue('보존할 이름');
    expect((await password.inputValue()) === temporary).toBe(true);
  }
  failure = 'other';
  await row.getByRole('button', { name: '이름 저장' }).click();
  await expect(row).toHaveCount(0);
  expect(writes).toBe(0);
});
