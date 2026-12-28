import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdirSync, mkdtempSync, realpathSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { admin } from '../src/messages.admin';

test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

// 관리 → 서버 폴더 → 등록할 수 있는 경로: 로그인한 관리자만, 비밀번호를 다시 입력해 추가한다.
// 시험 서버와 브라우저가 같은 기계에서 실행되므로 시험 임시 폴더(데이터 폴더 밖)를 경로로 쓴다.

const M = admin.allowed;

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
}

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path.startsWith('/api/session/') ? path : '/api/v2' + path, {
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

function card(page: Page) {
  return page
    .locator('.card')
    .filter({ has: page.getByRole('heading', { level: 2, name: M.title, exact: true }) });
}

test('등록할 수 있는 경로는 관리자가 비밀번호를 다시 입력해야 추가되고, 구성원은 추가할 수 없다', async ({
  page,
  browser,
}) => {
  const share = realpathSync(mkdtempSync(join(tmpdir(), 'mv-team-allowed-')));
  mkdirSync(join(share, '입고'));
  let added: string | undefined;
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await page.goto('/admin/folders');
    const allowed = card(page);
    const password = allowed.getByLabel(M.password);
    await expect(password).toBeVisible();
    await expect(password).toHaveAttribute('type', 'password');

    // 틀린 비밀번호는 경로보다 먼저 거절되고, 입력한 비밀번호는 지워진다
    await allowed.getByLabel(M.path).fill(share);
    await password.fill('not the password ' + randomBytes(4).toString('hex'));
    await allowed.getByRole('button', { name: M.add, exact: true }).click();
    await expect(allowed.getByRole('alert')).toContainText('비밀번호가 맞지 않습니다');
    await expect.poll(async () => (await password.inputValue()) === '').toBe(true);
    expect(
      ((await send(page, '/server/inspection-folders')).value as { roots: string[] }).roots,
    ).not.toContain(share);

    await password.fill(process.env.MV_TEAM_TEST_PASSWORD!);
    await allowed.getByRole('button', { name: M.add, exact: true }).click();
    await expect(allowed.getByRole('status')).toContainText(M.addedNotice(share, true));
    const row = allowed.getByRole('row').filter({ hasText: share });
    await expect(row).toContainText('admin');
    await expect.poll(async () => (await password.inputValue()) === '').toBe(true);
    const registry = (await send(page, '/server/inspection-folders')).value as {
      allowedFolders: { id: string | null; path: string }[];
    };
    added = registry.allowedFolders.find((f) => f.path === share)?.id ?? undefined;
    expect(added).toBeTruthy();

    // 바로 그 안의 폴더를 등록할 수 있다 (서버를 다시 시작하지 않는다)
    const folder = await send(page, '/server/inspection-folders', 'POST', {
      name: 'e2e 팀 허용 입고 ' + randomBytes(3).toString('hex'),
      input: join(share, '입고'),
    });
    expect(folder.status).toBe(201);
    await send(page, `/server/inspection-folders/${folder.value.id}`, 'DELETE');

    // 구성원은 화면도 API도 쓸 수 없다
    const username = 'allow-' + randomBytes(4).toString('hex');
    const temporary = 'harbour ' + randomBytes(10).toString('hex');
    const own = 'lantern ' + randomBytes(10).toString('hex');
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBeLessThan(300);
    const ctx = await browser.newContext({
      baseURL: new URL(page.url()).origin,
      ignoreHTTPSErrors: true,
    });
    try {
      const member = await ctx.newPage();
      await member.goto('/');
      await member.getByLabel('로그인 아이디').fill(username);
      await member.getByLabel('비밀번호', { exact: true }).fill(temporary);
      await member.getByRole('button', { name: '로그인', exact: true }).click();
      await member.getByLabel('새 비밀번호', { exact: true }).fill(own);
      await member.getByLabel('새 비밀번호 확인').fill(own);
      await member.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(member.getByRole('heading', { name: '오늘' })).toBeVisible();
      await member.goto('/admin/folders');
      await expect(member.getByText(admin.forbiddenTitle)).toBeVisible();
      await expect(card(member)).toHaveCount(0);
      const refused = await send(member, '/server/inspection-folders/roots', 'POST', {
        path: share,
        password: own,
      });
      expect(refused.status).toBe(403);
      const removal = await send(member, `/server/inspection-folders/roots/${added}`, 'DELETE');
      expect(removal.status).toBe(403);
    } finally {
      await ctx.close();
    }

    // 해제는 관리자 권한으로 하고, 감사 기록에 남는다 (기록 자체는 백엔드 시험이 확인한다)
    await page.reload();
    await card(page)
      .getByRole('row')
      .filter({ hasText: share })
      .getByRole('button', { name: M.removeAria(share) })
      .click();
    await page
      .getByRole('alertdialog')
      .getByRole('button', { name: M.removeYes, exact: true })
      .click();
    await expect(card(page).getByRole('status')).toContainText(M.removed(share));
    added = undefined;
  } finally {
    if (added) await send(page, `/server/inspection-folders/roots/${added}`, 'DELETE');
    rmSync(share, { recursive: true, force: true });
  }
});
