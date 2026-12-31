import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import { partImage } from './images';
import { api, backend, fixture, token, upload } from './site-helpers';

async function capture(page: Page, view: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const theme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: theme });
      if (view === 'device') await page.getByTestId('inspection-device').scrollIntoViewIfNeeded();
      await page.screenshot({
        path: join(dir, `${view}-${width}-${theme}.png`),
        animations: 'disabled',
      });
    }
  }
}

test('삭제 창을 연 뒤 다른 창에서 제외한 사진 두 장을 다시 확인한다', async ({ page }) => {
  const name = '제외 사진 삭제 확인';
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  await page.goto('/');
  const resume = page.getByRole('region', { name: '이어하기' });
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  const search = resume.getByRole('searchbox', { name: '이름으로 찾기' });
  if (await search.count()) await search.fill(name);
  await page.getByRole('button', { name: `'${name}' 더보기` }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('사진 0장');
  await expect(dialog).not.toContainText('제외한 사진');
  await capture(page, 'empty');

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
  await capture(page, 'excluded');
  await expect(dialog).toContainText('사진 0장');
  await dialog.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(`[data-project="${id}"]`)).toHaveCount(0);
});

test('가속 화면에 운영 중 CPU 전환 시각과 안내가 표시된다', async ({ page }) => {
  const { project } = JSON.parse(await fixture('calibration_fixture')) as { project: string };
  const message = 'GPU 대신 CPU에서 판정하여 검사가 느려질 수 있습니다. GPU 설정을 확인하십시오.';
  await page.route('**/models/*/acceleration', async (route) => {
    const response = await route.fetch();
    const view = await response.json();
    await route.fulfill({
      response,
      json: {
        ...view,
        inspection: { device: 'cpu', since: '2026-12-29T13:14:00+09:00', message },
      },
    });
  });
  await page.goto(`/p/${project}/operate/model/acceleration`);
  const device = page.getByTestId('inspection-device');
  await expect(device).toContainText('검사 판정 장치 · CPU');
  await expect(device).toContainText('부터 ' + message);
  await expect(device).not.toContainText('서버 시작 시 확인');
  await capture(page, 'device');
});
