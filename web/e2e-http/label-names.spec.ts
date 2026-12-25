import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { blobPhoto } from './label-photos';
import { api, upload } from './site-helpers';

// 이 프로젝트의 기록이 다른 이름표의 이름으로 아는 이름은 이름 바꾸기에서 거절하고, 자기 옛 이름으로는 돌아간다.

const SIZES = [
  [1366, 768],
  [1920, 1080],
] as const;

/** 양품과 균열 사진 세 장씩. 균열의 이름은 제외한 사진 한 장의 기록에 남는다. */
async function project() {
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
  return { id, out };
}

for (const [width, height] of SIZES)
  test(`양품 이름표는 다른 이름표가 쓰던 이름을 갖지 않는다 (${width})`, async ({ page }) => {
    const { id, out } = await project();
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

for (const [width, height] of SIZES)
  test(`가져오기와 재색인은 이름을 바꿀 폴더와 지금 이름표를 알린다 (${width})`, async ({
    page,
  }) => {
    const { id } = await project();
    await api(
      `/projects/${id}/labels?label=${encodeURIComponent('균열')}`,
      { name: '금' },
      'PATCH',
    );
    const wanted = (again: string) =>
      `‘균열’의 이름을 ‘금’으로 바꾼 뒤 ${again}. ‘균열’은 이름표 ‘금’의 이전 이름입니다.`;
    const look = async (name: string) => {
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `${name}-${width}.png`) });
    };
    await page.setViewportSize({ width, height });

    const delivery = join(mkdtempSync(join(tmpdir(), 'mv-names-')), '납품');
    mkdirSync(join(delivery, '균열'), { recursive: true });
    writeFileSync(join(delivery, '균열', 'new.png'), blobPhoto(50).buffer);
    await page.goto(`/p/${id}/data`);
    await expect(page.getByRole('button', { name: "'금' 이름 변경" })).toBeVisible();
    const chooser = page.waitForEvent('filechooser');
    await page.locator('#dropzone').getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(delivery);
    const notice = page.getByRole('alert').filter({ hasText: wanted('다시 가져오십시오') });
    await expect(notice).toBeInViewport({ ratio: 1 });
    await expect(
      notice.getByRole('heading', { name: '이름을 바꿔야 가져올 수 있습니다' }),
    ).toBeVisible();
    await expect(notice).not.toContainText('사진을 읽지 못했습니다');
    await expect(notice.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
    await look('rename-import');
    rmSync(join(delivery, '..'), { recursive: true });

    // 서버의 사진 폴더에 옛 이름의 폴더를 직접 넣은 뒤 재색인한다.
    const projects = join(process.env.MV_E2E_TMP!, 'projects');
    const folder = readdirSync(projects).find((name) => name.endsWith(`-${id}`))!;
    const stored = join(projects, folder, 'v2', 'photos', '균열');
    mkdirSync(stored);
    writeFileSync(join(stored, 'new.png'), blobPhoto(51).buffer);
    await page.goto(`/admin/storage?project=${id}#originals-title`);
    const card = page.locator('[aria-labelledby="originals-title"]');
    const start = card.getByRole('button', { name: '재색인', exact: true });
    await expect(start).toBeVisible();
    // 카드 위의 저장 공간과 백업 이력은 따로 도착해 카드를 아래로 민다. 모두 도착한 뒤에 누른다.
    await expect(page.locator('[data-storage-panel] .state-block')).toHaveCount(0);
    await start.click();
    const refusal = card.getByRole('alert');
    await expect(refusal).toContainText(wanted('재색인을 다시 선택하십시오'));
    await expect(refusal).toBeInViewport({ ratio: 1 });
    await look('rename-reindex');
  });
