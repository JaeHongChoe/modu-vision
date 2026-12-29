import { expect, test } from '@playwright/test';
import { openNewUser } from './users';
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
  // 처음 온 사람에게 보이는 안내는 화면 위에 남아 그림의 머리글에 잘리므로, 읽었다고 누른 뒤 찍는다.
  const guide = page.getByRole('button', { name: '확인했습니다' });
  if (await guide.count()) await guide.click();
  await expect(guide).toHaveCount(0);
  // 사용자를 추가하면서 프로젝트 역할을 정하는 모습을 보이려고 프로젝트 하나를 만든다.
  const project = '1라인 외관 검사';
  const created = await page.evaluate(async (name) => {
    const csrf = document.cookie.split('; ').find((c) => c.startsWith('__Host-mv-csrf='));
    const r = await fetch('/api/v2/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf!.split('=')[1]! },
      body: JSON.stringify({ name, task: 'classification', teamDefaultRole: 'viewer' }),
    });
    return r.status;
  }, project);
  expect(created).toBeLessThan(300);
  await page.reload();
  await openNewUser(page);
  const role = page.getByLabel(`‘${project}’ 역할`);
  // 사용자를 추가하면 양식이 비워지면서 역할 목록도 접힌다
  const choose = async (value: string) => {
    if (!(await role.isVisible())) await page.locator('.team-role-picker > summary').click();
    await role.selectOption(value);
  };
  for (const name of ['line-operator-a', 'line-operator-b']) {
    await page.getByLabel('로그인 아이디').fill(name);
    await page.locator('#new-display-name').fill(name.endsWith('-a') ? '김검사' : '이검사');
    // 로그인 아이디가 들어간 비밀번호는 거절되므로 아이디와 관계없는 시험 비밀번호를 쓴다.
    await page
      .getByLabel('비밀번호', { exact: true })
      .fill('fixture-password-ridge-' + name.slice(-1));
    await choose(name.endsWith('-a') ? 'inspector' : 'labeller');
    await page.getByRole('button', { name: '사용자 추가' }).click();
    await expect(page.getByRole('row').filter({ hasText: name })).toBeVisible();
  }
  // 시험 비밀번호라도 그림에 남기지 않는다
  await page.getByRole('button', { name: '화면에서 지우기' }).click();
  await expect(page.getByText('fixture-password-ridge')).toHaveCount(0);
  // 세 번째 사람은 아이디와 역할까지만 적어 둔 채로 찍는다 (비밀번호 칸은 비워 둔다)
  await page.getByLabel('로그인 아이디').fill('line-operator-c');
  await page.locator('#new-display-name').fill('박검사');
  await choose('inspector');
  await page.waitForTimeout(3600);
  // 본문만 찍으면 고정된 머리글이 화면 제목을 가린다. 맨 위에서 화면 전체를 찍는다.
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: join(OUT, 'users.png'), fullPage: true });
});
