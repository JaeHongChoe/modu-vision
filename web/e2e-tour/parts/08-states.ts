import type { Page } from '@playwright/test';
import { ROLES, type Tour } from '../tour';

/** 읽는 중, 읽지 못함, 권한 없음, 없는 주소. 응답을 붙들거나 끊어서 만든다. */
export default async function states(t: Tour) {
  const id = t.id('main');
  const run = t.state.ids.run;
  const screens: [string, string][] = [
    ['home', '/'],
    ['data', `/p/${id}/data`],
    ['train', `/p/${id}/train`],
    ['result', `/p/${id}/result`],
    ['operate', `/p/${id}/operate`],
    ['inspect', `/p/${id}/operate/inspect`],
    ...(run ? ([['run', `/p/${id}/operate/inspect/${run}`]] as [string, string][]) : []),
    ['model', `/p/${id}/operate/model`],
    ['trends', `/p/${id}/operate/trends`],
    ['drift', `/p/${id}/operate/drift`],
    ['records', `/p/${id}/operate/records`],
    ['sheet', `/p/${id}/operate/model/evaluation`],
    ['calibration', `/p/${id}/operate/model/calibration`],
    ['line-response', `/p/${id}/operate/line-response`],
    ['settings', `/p/${id}/settings`],
    ['label-quality', `/p/${id}/label-quality`],
    ['admin-summary', '/admin'],
    ['admin-storage', '/admin/storage'],
    ['admin-users', '/admin/users'],
  ];
  const all = /\/api\/(v2|session\/users)/;
  // 프로젝트 자체는 읽히고 그 화면의 자료만 늦거나 실패하는 경우
  const keep = new RegExp(`/api/v2/(projects/${id}|home|capabilities|projects)(\\?.*)?$`);
  for (const [name, path] of screens) {
    await t.stop(
      'admin',
      'loading-' + name,
      async (q: Page) => {
        await q.route(all, async (route) => {
          if (keep.test(route.request().url()) && name !== 'home') return route.fallback();
          await new Promise((r) => setTimeout(r, 12_000));
          await route.fallback().catch(() => {});
        });
        await q.goto(path);
        await q.waitForTimeout(1200);
      },
      { brief: true, full: false },
    );
    await t.step('clear', async () =>
      (await t.as('admin')).unrouteAll({ behavior: 'ignoreErrors' }),
    );
    await t.stop(
      'admin',
      'error-' + name,
      async (q: Page) => {
        await q.route(all, (route) => {
          if (keep.test(route.request().url()) && name !== 'home') return route.fallback();
          return route.abort('connectionfailed');
        });
        await q.goto(path);
        await q.waitForTimeout(6000);
      },
      { brief: true },
    );
    await t.step('clear', async () =>
      (await t.as('admin')).unrouteAll({ behavior: 'ignoreErrors' }),
    );
  }
  await t.stop('viewer', 'not-found', (q) => q.goto('/no/such/page'), { brief: true });
  await t.stop('viewer', 'project-not-found', (q) => q.goto('/p/000000000000/data'), {
    brief: true,
  });
  for (const role of ROLES.filter((r) => r !== 'admin')) {
    for (const [name, path] of [
      ['settings', `/p/${id}/settings`],
      ['watch', `/p/${id}/operate/inspect/watch`],
      ['region', `/p/${id}/settings/region`],
      ['package', `/p/${id}/operate/model/package`],
      ['field', `/p/${id}/operate/model/field`],
      ['calibration', `/p/${id}/operate/model/calibration`],
      ['line-response', `/p/${id}/operate/line-response`],
      ['admin', '/admin/storage'],
    ] as const)
      await t.stop(role, 'access-' + name, (q) => q.goto(path), { brief: true });
  }
}
