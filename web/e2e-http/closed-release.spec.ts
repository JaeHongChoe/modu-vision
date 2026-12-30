import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, call, fixture } from './site-helpers';

// 제품이 나가는 값 그대로인 서버: 라인 연동을 쓰는 자리는 없어지고, 사람이 찾아온 자리에는 서버의 한 문장만 있다 (T7).
// 이전 버전이 남긴 라인 키는 회수할 수 있다. MV_CAPTURE_DIR가 있으면 화면을 그 폴더에 남긴다 (저장소 밖).
const SENTENCE = '이번 버전은 라인 연동을 제공하지 않습니다.';

const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir)
    await page.screenshot({ path: join(dir, `closed-${name}-${page.viewportSize()!.width}.png`) });
};
const cardOf = (page: Page, id: string) => page.locator('.card', { has: page.locator('#' + id) });

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`제공하지 않는 라인 연동은 오류가 아니라 한 문장으로 보인다 (${width})`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const { id } = await api<{ id: string }>('/projects', {
      name: '라인 없는 공정',
      task: 'classification',
    });
    const refused = await call<{ code: string; message: string }>(
      `/projects/${id}/inference-keys`,
      { method: 'POST', json: { name: '장비' } },
    );
    expect(refused).toMatchObject({
      status: 403,
      body: { code: 'line_not_offered', message: SENTENCE },
    });

    await test.step('라인 키 카드에는 한 문장만 있고 통보 카드는 그대로다', async () => {
      await page.goto('/admin/line-keys?project=' + id);
      const keys = cardOf(page, 'line-key-title');
      await expect(keys.getByText(SENTENCE)).toBeVisible();
      await expect(keys.getByRole('button')).toHaveCount(0);
      await expect(keys.getByRole('textbox')).toHaveCount(0);
      await expect(keys.getByRole('table')).toHaveCount(0);
      await expect(page.locator('#webhook-title')).toBeVisible();
      await expect(page.locator('#alert-mail-title')).toBeVisible();
      await shot(page, 'keys');
    });

    await test.step('주소로 바로 연 라인 응답 시간에는 다시 시도할 것이 없다', async () => {
      await page.goto(`/p/${id}/operate/line-response`);
      await expect(page.getByRole('heading', { level: 1, name: '라인 응답 시간' })).toBeVisible();
      await expect(page.getByRole('status').filter({ hasText: SENTENCE })).toBeVisible();
      await expect(page.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
      await expect(page.getByRole('radio')).toHaveCount(0);
      await shot(page, 'response');
    });

    await test.step('저장 공간과 운영 현황에는 라인의 카드도 수도 링크도 없다', async () => {
      await page.goto('/admin/storage?project=' + id);
      await expect(page.locator('#originals-title')).toBeVisible();
      await expect(page.locator('#line-photos-title')).toHaveCount(0);
      await shot(page, 'storage');
      await page.goto(`/p/${id}/operate`);
      // 운영 모델이 있는 현황은 operation-reentry.spec.ts가 같은 서버에서 본다.
      await expect(page.getByText('학습을 마친 모델이 없습니다')).toBeVisible();
      await expect(page.getByText(SENTENCE)).toHaveCount(0);
      await expect(page.locator('a[href*="line-response"], a[href*="line-key-title"]')).toHaveCount(
        0,
      );
      await shot(page, 'overview');
    });

    await test.step('이전 버전의 라인 키가 남아 있으면 목록에서 회수만 한다', async () => {
      const name = '이전 장비 ' + width;
      const key = (await fixture('left_line_key_fixture', id, name)).trim();
      await page.goto('/admin/line-keys?project=' + id);
      const keys = cardOf(page, 'line-key-title');
      const row = keys.getByRole('row').filter({ hasText: name });
      await expect(row).toBeVisible();
      await expect(keys.getByText(SENTENCE)).toBeVisible();
      await expect(keys.getByRole('textbox')).toHaveCount(0);
      expect(await keys.getByRole('button').allInnerTexts()).toEqual(['회수']);
      await shot(page, 'keys-left');
      await row.getByRole('button', { name: '회수' }).click();
      const dialog = page.getByRole('alertdialog');
      await expect(dialog).toContainText(name);
      await shot(page, 'keys-revoke');
      await dialog.getByRole('button', { name: '회수', exact: true }).click();
      await expect(row).toContainText('회수함');
      await expect(keys.getByRole('button')).toHaveCount(0);
      const { items } = await api<{ items: { id: string; revoked: boolean }[] }>(
        `/projects/${id}/inference-keys`,
      );
      expect(items).toMatchObject([{ id: key, revoked: true }]);
    });
  });
}
