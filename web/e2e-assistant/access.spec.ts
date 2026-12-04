import { png } from '../e2e-http/images';
import { expect, test } from '@playwright/test';
test('팀 서버에서 접근 권한을 미리 확인하고 역할을 적용합니다', async ({ browser }) => {
  const page = await browser.newPage({
    baseURL: process.env.MV_E2E_NOKEY_URL!,
    ignoreHTTPSErrors: true,
  });
  try {
    await page.goto('/');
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
    await page.getByRole('button', { name: '지정한 사람만 허용' }).click();
    await page.getByLabel('member 역할').selectOption('labeller');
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
  } finally {
    await page.close();
  }
});
