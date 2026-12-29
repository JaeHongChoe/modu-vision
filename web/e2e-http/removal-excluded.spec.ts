import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, backend, token, upload } from './site-helpers';

test('삭제 창을 연 뒤 다른 창에서 제외한 사진 두 장을 다시 확인한다', async ({ page }) => {
  const name = '제외 사진 삭제 확인';
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  await page.goto('/');
  await page.getByRole('button', { name: `'${name}' 더보기` }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('사진 0장');
  await expect(dialog).not.toContainText('제외한 사진');

  await upload(
    id,
    [1, 2].map((i) => ({ name: i + '.png', buffer: partImage(i, false) })),
  );
  const path = `/projects/${id}/photos`;
  const other = await page.context().newPage();
  const { items } = await api<{ items: { id: string; revision: number }[] }>(path + '?limit=2');
  const excluded = await other.request.post(backend() + '/api/v2' + path + '/exclude', {
    headers: { 'X-Vision-Token': token() },
    data: {
      ids: items.map((p) => p.id),
      revisions: Object.fromEntries(items.map((p) => [p.id, p.revision])),
    },
  });
  expect(excluded.ok()).toBeTruthy();
  await other.close();
  await dialog.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toContainText('제외한 사진 2장도 삭제됩니다.');
  await expect(dialog).toContainText('사진 0장');
  await dialog.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(`[data-project="${id}"]`)).toHaveCount(0);
});
