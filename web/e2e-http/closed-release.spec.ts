import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, call } from './site-helpers';

// 제품이 나가는 값 그대로인 서버: 라인 연동에 관한 화면은 고장으로 보이지 않고 서버의 한 문장을 보인다.
// MV_CAPTURE_DIR가 있으면 화면을 그 폴더에 남긴다 (저장소 밖).
const SENTENCE = '이번 버전은 라인 연동을 제공하지 않습니다.';

const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir)
    await page.screenshot({ path: join(dir, `closed-${name}-${page.viewportSize()!.width}.png`) });
};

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

    await page.goto('/admin/line-keys?project=' + id);
    await page.getByLabel('라인 키 이름', { exact: true }).fill('검사 장비');
    await page.getByRole('button', { name: '키 발급', exact: true }).click();
    await expect(page.getByRole('alert').filter({ hasText: SENTENCE })).toBeVisible();
    await shot(page, 'keys');

    await page.goto(`/p/${id}/operate/line-response`);
    await expect(page.getByRole('heading', { level: 1, name: '라인 응답 시간' })).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: SENTENCE })).toBeVisible();
    await expect(page.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
    await shot(page, 'response');

    await page.goto('/admin/storage?project=' + id);
    const card = page.locator('[aria-labelledby="line-photos-title"]');
    await expect(card.getByText(SENTENCE)).toBeVisible();
    await expect(card.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
    await card.scrollIntoViewIfNeeded();
    await shot(page, 'storage');

    await page.goto(`/p/${id}/operate`);
    // 운영 모델이 있는 현황은 operation-reentry.spec.ts가 같은 서버에서 본다.
    await expect(page.getByText('학습을 마친 모델이 없습니다')).toBeVisible();
    await expect(page.getByText(SENTENCE)).toHaveCount(0);
    await shot(page, 'overview');
  });
}
