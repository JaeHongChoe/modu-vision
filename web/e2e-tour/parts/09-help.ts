import { ROLES, type Tour } from '../tour';
import { pages } from '../../src/messages.help';

/** 도움말과 설명서, 계정, 그리고 시험용 공급자로 연 도우미 */
export default async function help(t: Tour) {
  await t.stop('manager', 'help', (q) => q.goto('/help'));
  for (const { slug } of pages)
    await t.stop('manager', 'help-' + slug, (q) => q.goto('/help/' + slug), { brief: true });
  for (const role of ROLES) await t.stop(role, 'help', (q) => q.goto('/help'), { brief: true });
  await t.stop('viewer', 'account-password', (q) => q.goto('/account/password'), { brief: true });
  await t.stop('manager', 'account-menu', async (q) => {
    await q.goto('/');
    await q.getByLabel(/계정 메뉴/).click();
  });
}
