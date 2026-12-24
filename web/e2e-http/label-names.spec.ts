import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { blobPhoto } from './label-photos';
import { api, upload } from './site-helpers';

// 이 프로젝트의 기록이 다른 이름표의 이름으로 아는 이름은 이름 바꾸기에서 거절하고, 자기 옛 이름으로는 돌아간다.

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`양품 이름표는 다른 이름표가 쓰던 이름을 갖지 않는다 (${width})`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '이름표 이름',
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
    const { items } = await api<{ items: { id: string; label: string }[] }>(
      `/projects/${id}/photos?limit=50`,
    );
    // 제외한 사진의 기록은 제외할 때의 이름을 쓴다.
    const out = items.find((photo) => photo.label === '균열')!;
    await api(`/projects/${id}/photos/exclude`, { ids: [out.id] });

    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/data`);
    const rename = async (from: string, to: string) => {
      await page.getByRole('button', { name: `'${from}' 이름 변경` }).click();
      await page.getByRole('textbox', { name: `'${from}'의 새 이름` }).fill(to);
      await page.getByRole('button', { name: '저장', exact: true }).click();
    };
    await rename('균열', '금');
    await expect(page.getByRole('button', { name: "'금' 이름 변경" })).toBeVisible();

    await rename('양품', '균열');
    const refusal = page.getByText(
      '이 프로젝트에서 다른 이름표가 쓰던 이름입니다: 균열. 다른 이름을 입력하십시오.',
    );
    await expect(refusal).toBeVisible();
    const box = (await refusal.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(width);
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `label-name-${width}.png`) });
    await expect(page.getByRole('textbox', { name: "'양품'의 새 이름" })).toHaveValue('균열');
    await page.getByRole('button', { name: '취소', exact: true }).click();

    await rename('금', '균열');
    await expect(page.getByRole('button', { name: "'균열' 이름 변경" })).toBeVisible();
    await expect(page.getByRole('button', { name: "'양품' 이름 변경" })).toBeVisible();
    await api(`/projects/${id}/photos/restore`, { ids: [out.id] });
    const back = await api<{ counts: { labels: Record<string, number> } }>(
      `/projects/${id}/photos?limit=1`,
    );
    expect(back.counts.labels).toEqual({ 균열: 3, 양품: 3 });
  });
