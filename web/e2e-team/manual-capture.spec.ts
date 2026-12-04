import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서의 로그인과 사용자 화면. 두 화면은 팀 서버에만 있어 가짜 어댑터로는 찍을 수 없다.
 * 시험용 서버(scripts/team-e2e.sh)와 시험이 만든 계정 이름만 쓴다.
 *   MV_SHOTS=1 MV_MANUAL_OUT=manual-shots bash scripts/team-e2e.sh manual-capture.spec.ts
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.use({ viewport: { width: 1280, height: 900 }, colorScheme: 'light' });

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

test('로그인과 사용자 추가', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
  await page.locator('.login-card').screenshot({ path: join(OUT, 'login.png') });
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호').fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
  await page.goto('/admin/users');
  await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
  for (const name of ['line-operator-a', 'line-operator-b']) {
    await page.getByLabel('로그인 아이디').fill(name);
    await page.locator('#new-display-name').fill(name.endsWith('-a') ? '김검사' : '이검사');
    await page.getByLabel('비밀번호', { exact: true }).fill('fixture-password-' + name);
    await page.getByRole('button', { name: '사용자 추가' }).click();
    await expect(page.getByRole('row').filter({ hasText: name })).toBeVisible();
  }
  await page.waitForTimeout(3600);
  await page.locator('#main').screenshot({ path: join(OUT, 'users.png') });
});
