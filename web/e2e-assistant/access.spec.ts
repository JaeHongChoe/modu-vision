import { png } from '../e2e-http/images';
import { expect, test } from '@playwright/test';
test('팀 서버에서 접근 권한을 미리 확인하고 역할을 적용합니다', async ({ browser }) => {
  const page = await browser.newPage({
    baseURL: process.env.MV_E2E_NOKEY_URL!,
    ignoreHTTPSErrors: true,
  });
  try {
    await page.goto('/');
    // 이 서버는 사내 계정 연동을 켜지 않았다. 회사 계정을 입력하라고 안내하면 안 된다.
    await expect(page.getByText(/이 서버에 등록한 아이디와 비밀번호/)).toBeVisible();
    await expect(page.getByText(/사내 계정으로 로그인/)).toHaveCount(0);
    await page.getByLabel('로그인 아이디').fill('admin');
    await page.getByLabel('비밀번호').fill('fixture-password-123');
    await page.getByRole('button', { name: '로그인', exact: true }).click();
    await expect(page.getByLabel('계정 메뉴 (admin)', { exact: true })).toBeVisible();
    const id = await page.evaluate(async () => {
      const csrf = document.cookie
        .split('; ')
        .find((c) => c.startsWith('__Host-mv-csrf='))!
        .split('=')[1]!;
      const r = await fetch('/api/v2/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ name: '접근 시험', task: 'classification' }),
      });
      if (!r.ok) throw Error(String(r.status));
      return (await r.json()).id as string;
    });
    await page.goto('/p/' + id + '/settings');
    await page.getByRole('radio', { name: /^지정한 사람만/ }).check();
    await expect(page.getByRole('status').filter({ hasText: 'member' })).toBeVisible();
    const role = page.getByLabel('member 역할');
    const mode = page.getByRole('radio', { name: /^지정한 사람만/ });
    const owner = page.getByRole('combobox', { name: '새 프로젝트 소유자' });
    // 첫 저장을 서버가 수락한 뒤에도 새 명단을 아직 화면에서 볼 수 없는 구간을 재현한다.
    const duringSave = async (suffix: string, save: () => Promise<unknown>) => {
      const route = '**/api/v2/projects/' + id + '/access' + suffix;
      let release!: () => void;
      const gate = new Promise<void>((resolve) => (release = resolve));
      let accepted = false;
      await page.route(route, async (request) => {
        if (request.request().method() !== 'PUT') return request.continue();
        const reply = await request.fetch();
        accepted = reply.ok();
        await gate;
        await request.fulfill({ response: reply });
      });
      try {
        await save();
        await expect.poll(() => accepted).toBe(true);
        await expect(role).toBeDisabled();
        await expect(mode).toBeDisabled();
        await expect(owner).toBeDisabled();
        await expect(
          page.getByText(/최신 명단이 나타나면 변경할 수 있습니다/).first(),
        ).toBeVisible();
      } finally {
        release();
        await page.unrouteAll({ behavior: 'wait' });
      }
      await expect(role).toBeEnabled();
      await expect(mode).toBeEnabled();
      await expect(owner).toBeEnabled();
    };
    await duringSave('', () => page.getByRole('button', { name: '지정한 사람만 허용' }).click());
    await expect(mode).toBeChecked();
    await expect(role).toHaveValue('');
    await duringSave('/assignment', () => role.selectOption('labeller'));
    await expect(page.getByLabel('member 역할')).toHaveValue('labeller');
    await page.reload();
    await expect(page.getByLabel('member 역할')).toHaveValue('labeller');
    const headers = {
      'X-CSRF-Token': (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!
        .value,
      Origin: new URL(page.url()).origin,
    };
    const uploaded = await page.request.post('/api/v2/projects/' + id + '/imports', {
      headers,
      multipart: {
        files: {
          name: '검토사진.png',
          mimeType: 'image/png',
          buffer: png(60, () => [40, 80, 120]),
        },
      },
    });
    expect(uploaded.ok()).toBeTruthy();
    await page.goto('/');
    const row = page.locator('.queue-row', { hasText: '접근 시험' });
    await expect(row).toContainText('맡은 사람 없음');
    await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
    await expect(page).toHaveURL(new RegExp('/p/' + id + '/data$'));
    await expect(page.getByRole('dialog')).toContainText('검토사진.png');
    await page.keyboard.press('Escape');
    await expect(page.locator('.claim-bar')).toContainText('내가 맡은 확인');
    await page.locator('.claim-bar').getByRole('button', { name: '맡기 해제' }).click();
    await expect(
      page
        .locator('.queue-row', { hasText: '접근 시험' })
        .getByRole('button', { name: /맡고 확인 시작/ }),
    ).toBeVisible();
    // 같은 설치에서 첫 안내를 확인할 때는 구성원이 열 수 있는 업무 프로젝트가 없어야 한다.
    await page.goto('/p/' + id + '/settings');
    await expect(role).toHaveValue('labeller');
    const removed = page.waitForResponse(
      (response) =>
        response.request().method() === 'PUT' &&
        new URL(response.url()).pathname === '/api/v2/projects/' + id + '/access/assignment',
    );
    await role.selectOption('');
    const response = await removed;
    expect(response.ok()).toBe(true);
    expect(await response.json()).toMatchObject({ role: null });
    await expect(role).toHaveValue('');
    await page.reload();
    await expect(page.getByRole('radio', { name: /^지정한 사람만/ })).toBeChecked();
    await expect(role).toHaveValue('');
  } finally {
    await page.close();
  }
});
