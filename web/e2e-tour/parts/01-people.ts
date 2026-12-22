import { expect } from '@playwright/test';
import { dismissGuide, main, newPassword, signIn, type Role, type Tour } from '../tour';

/** 처음 로그인, 빈 서버, 사용자 만들기, 첫 비밀번호, 거절된 로그인 */
export const PEOPLE: [Exclude<Role, 'admin'>, string, string][] = [
  ['manager', 'line-manager', '김담당'],
  ['labeller', 'label-worker', '이표시'],
  ['inspector', 'line-inspector', '박검사'],
  ['viewer', 'quality-viewer', '최열람'],
];

export default async function people(t: Tour) {
  const guest = await t.window();
  await t.stop(guest, 'login', async (p) => {
    await p.goto('/');
    await expect(p.getByRole('heading', { name: '로그인' })).toBeVisible();
  });
  await t.stop(
    guest,
    'login-wrong',
    async (p) => {
      await signIn(p, { username: 'admin', password: 'not the password at all' });
      await expect(p.getByRole('alert').first()).toBeVisible();
    },
    { brief: true },
  );
  await guest.context().close();

  await t.stop('admin', 'home-first', (p) => p.goto('/'));
  await t.stop('admin', 'admin-summary-empty', (p) => p.goto('/admin'));
  await t.stop('admin', 'admin-users-empty', (p) => p.goto('/admin/users'));
  const admin = await t.as('admin');
  for (const [role, username, name] of PEOPLE) {
    if (t.state.people[role]?.id) continue;
    await t.step('account ' + role, async () => {
      const temporary = newPassword();
      await admin.goto('/admin/users');
      await admin.locator('#new-user').fill(username);
      await admin.locator('#new-display-name').fill(name);
      await admin.locator('#new-password').fill(temporary);
      if (role === 'manager') await t.shot(admin, 'admin-users-form', { brief: true });
      await admin.getByRole('button', { name: '사용자 추가' }).click();
      await expect(admin.getByRole('row').filter({ hasText: username })).toBeVisible();
      const window = await t.window();
      await signIn(window, { username, password: temporary });
      const next = window.getByLabel('새 비밀번호', { exact: true });
      await expect(next).toBeVisible();
      if (role === 'manager') {
        await t.shot(window, 'manager-first-password');
        await next.fill('short');
        await window.getByLabel('새 비밀번호 확인').fill('short');
        await window.getByRole('button', { name: '비밀번호 바꾸기' }).click();
        await t.shot(window, 'manager-first-password-refused', { brief: true });
      }
      const password = newPassword();
      await next.fill(password);
      await window.getByLabel('새 비밀번호 확인').fill(password);
      await window.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(window.getByRole('heading', { name: '오늘' })).toBeVisible();
      const id = await window.evaluate(
        async () => (await (await fetch('/api/session/me')).json()).id,
      );
      t.state.people[role] = { username, password, name, id: String(id) };
      t.save();
      t.adopt(role, window);
      await t.shot(window, role + '-home-empty');
    });
  }
  await t.stop('admin', 'admin-users', (p) => p.goto('/admin/users'));
  await t.stop('viewer', 'admin-refused', async (p) => {
    await p.goto('/admin');
    await expect(main(p).getByRole('heading', { level: 1 })).toBeVisible();
  });
  for (const role of ['admin', ...PEOPLE.map((p) => p[0])] as Role[])
    await t.step('guide ' + role, async () => {
      const p = await t.as(role);
      await p.goto('/');
      await dismissGuide(p);
    });
}
