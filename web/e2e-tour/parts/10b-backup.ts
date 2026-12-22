import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { DATA, main, type Tour } from '../tour';

/**
 * 백업과 복원 점검. 백업은 서버가 멈춘 동안에만 만들 수 있으므로 scripts/screen-tour.sh에 부탁한다.
 * 스크립트가 서버를 멈추고 백업한 뒤 다시 띄우면 backup-done에 결과를 적는다.
 */
export default async function backup(t: Tour) {
  const done = join(DATA, 'run/backup-done');
  rmSync(done, { force: true });
  writeFileSync(join(DATA, 'run/backup-request'), '');
  await expect.poll(() => existsSync(done), { timeout: 600_000, intervals: [1_000] }).toBe(true);
  t.log('backup', 'result', readFileSync(done, 'utf8').trim());
  await t.stop('admin', 'admin-backup', async (q) => {
    await q.goto('/admin/storage');
    await q.getByRole('region', { name: '백업', exact: true }).scrollIntoViewIfNeeded();
  });
  await t.stop('admin', 'admin-drill-running', async (q) => {
    const drill = main(q).getByRole('button', { name: '복원 점검 시작' });
    await drill.scrollIntoViewIfNeeded();
    await main(q)
      .locator('form', { has: q.getByRole('button', { name: '복원 점검 시작' }) })
      .getByLabel('본인 비밀번호')
      .fill(t.state.people.admin!.password);
    await drill.click();
    await q.waitForTimeout(1500);
  });
  await t.stop('admin', 'admin-drill-done', async (q) => {
    await q.waitForTimeout(45_000);
    await q.reload();
    await main(q).getByRole('button', { name: '복원 점검 시작' }).scrollIntoViewIfNeeded();
  });
}
