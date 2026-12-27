import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { blobPhoto } from './label-photos';
import { api, upload } from './site-helpers';

// 저장된 평가를 다 읽기 전에는 양품 이름표 지정을 해제하지 않는다. 거절한 까닭은 고르는 칸 아래에 모두 보이고 선택은 그대로다.
// 읽지 못한 평가는 화면에서 만들 수 없으므로 서버의 답을 대신한다. 답 자체는 backend/tests의 good_label_unread가 확인한다.

const refusals = {
  running:
    '저장된 모델 평가에서 놓친 불량을 다시 확인하고 있습니다. 확인이 끝날 때까지 양품 이름표 지정을 해제할 수 없습니다. 잠시 뒤 다시 시도하십시오.',
  failed:
    '모델 ‘EfficientNet-V2-S · 2026-12-24 10:00’(3f9a1c) 외 2개의 저장된 평가를 읽지 못해 놓친 불량을 확인하지 못했습니다. 확인하기 전에는 양품 이름표 지정을 해제할 수 없습니다. 잠시 뒤 다시 시도하십시오. 같은 문제가 계속되면 서버 관리자에게 문의하십시오.',
};

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`읽지 않은 평가가 있으면 양품 이름표를 해제하지 않는다 (${width})`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '양품 이름표 해제',
      task: 'classification',
    });
    await upload(
      id,
      ['양품', '균열'].flatMap((label, row) =>
        [0, 1, 2].map((i) => ({
          name: `${label}-${i}.png`,
          path: `${label}/${label}-${i}.png`,
          buffer: blobPhoto(row * 10 + i).buffer,
        })),
      ),
    );
    await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
    let message = '';
    await page.route(`**/api/v2/projects/${id}`, (route) =>
      route.request().method() === 'PATCH' && message
        ? route.fulfill({
            status: 409,
            contentType: 'application/json',
            body: JSON.stringify({ code: 'good_label_unread', message }),
          })
        : route.fallback(),
    );
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/data`);
    const choice = page.getByRole('combobox', { name: '양품 이름표' });
    await expect(choice).toHaveValue('양품');
    const clear = async () => {
      await choice.selectOption({ index: 0 });
      const confirmation = page.getByRole('alertdialog', {
        name: '양품 이름표를 변경하시겠습니까?',
      });
      await confirmation.getByRole('button', { name: '양품 이름표 변경', exact: true }).click();
      await expect(confirmation).toHaveCount(0);
    };
    for (const [name, sentence] of Object.entries(refusals)) {
      message = sentence;
      await clear();
      const alert = page.getByRole('alert').filter({ hasText: sentence });
      await expect(alert).toBeInViewport({ ratio: 1 });
      expect(await alert.evaluate((e) => e.scrollHeight <= e.clientHeight)).toBe(true);
      await expect(choice).toHaveValue('양품');
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `good-label-${name}-${width}.png`),
        });
    }
    message = '';
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    await page.route(`**/api/v2/projects/${id}`, async (route) => {
      if (route.request().method() === 'PATCH') await gate;
      await route.fallback();
    });
    const reading = page.locator('.normalbox').getByRole('status');
    try {
      await clear();
      await expect(choice).toBeDisabled();
      await expect(reading).toContainText(
        '저장된 모델 평가를 읽고 있습니다. 평가가 많으면 시간이 걸릴 수 있습니다.',
      );
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `reading-${width}.png`) });
    } finally {
      release();
    }
    await expect(reading).toHaveCount(0);
    await expect
      .poll(async () => (await api<{ normalLabel: string | null }>(`/projects/${id}`)).normalLabel)
      .toBeNull();
    await expect(page.getByText(refusals.failed)).toHaveCount(0);
  });
