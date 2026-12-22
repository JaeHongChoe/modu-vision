import type { Tour } from '../tour';

/** 관리자 화면: 요약, 사용자, 폴더, 라인 키, 결정 기록, GPU, 사전 학습 파일, 저장 공간과 백업, 업그레이드, 알림 */
export default async function administration(t: Tour) {
  const id = t.id('main');
  for (const [name, path] of [
    ['summary', ''],
    ['users', 'users'],
    ['folders', 'folders'],
    ['line-keys', 'line-keys?project=' + id],
    ['decisions', 'decisions'],
    ['gpus', 'gpus'],
    ['pretrained', 'pretrained'],
    ['storage', 'storage'],
    ['upgrade', 'upgrade'],
    ['assistant', 'assistant'],
  ] as const)
    await t.stop('admin', 'admin-late-' + name, (q) => q.goto('/admin/' + path));
  await t.stop('admin', 'admin-decisions-project', (q) => q.goto('/admin/decisions?project=' + id));

  await t.stop('admin', 'admin-upgrade-checked', async (q) => {
    await q.goto('/admin/upgrade');
    const check = q.getByRole('region', { name: '사전 점검' });
    await check.getByRole('button', { name: '사전 점검 실행' }).click();
    await q.waitForTimeout(20_000);
  });
  await t.stop('admin', 'admin-copy-retention', async (q) => {
    await q.goto('/admin/storage');
    const card = q.getByRole('region', { name: '출력 사본 보관 기한' });
    await card.getByLabel('보관 일수').fill('90');
    await card.scrollIntoViewIfNeeded();
  });
  await t.stop('manager', 'settings-alerts', (q) => q.goto(`/p/${id}/settings`), { brief: true });
  await t.stop(
    'manager',
    'settings-unfolded',
    async (q) => {
      await q.goto(`/p/${id}/settings`);
      await q.waitForTimeout(800);
      await q.evaluate(() =>
        document
          .querySelectorAll('#main details')
          .forEach((d) => ((d as HTMLDetailsElement).open = true)),
      );
      await q.waitForTimeout(1500);
    },
    { brief: true },
  );
}
