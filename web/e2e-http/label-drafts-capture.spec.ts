import { expect, test, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { api, upload } from './site-helpers';
import { SIDE, W, blobPhoto, padPhoto, photosOf } from './label-photos';

/**
 * 검토용 화면 캡처 (실제 서버): 초안이 있는 검출 편집기, 한꺼번에 확인, 확대한 마스크 편집기와 영역 초안,
 * 공용 사진 보기 안의 보조 도구. 1366×768과 1920×1080, 밝은·어두운 화면.
 *   MV_DRAFTS_CAPTURE=<저장소 밖 폴더> npx playwright test -c playwright.http.config.ts label-drafts-capture
 */
const OUT = process.env.MV_DRAFTS_CAPTURE ?? '';
test.skip(!OUT, '캡처는 MV_DRAFTS_CAPTURE=<폴더>일 때만 찍는다');

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
] as const;

async function snap(page: Page, name: string, centre?: string) {
  mkdirSync(OUT, { recursive: true });
  for (const size of SIZES) {
    await page.setViewportSize(size);
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      if (centre)
        await page
          .locator(centre)
          .first()
          .evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await page.waitForTimeout(300);
      await page.screenshot({ path: join(OUT, `${name}-${size.width}-${colorScheme}.png`) });
    }
  }
  await page.setViewportSize(SIZES[0]);
  await page.emulateMedia({ colorScheme: 'light' });
}

test('초안 화면 캡처', async ({ page }) => {
  test.setTimeout(600_000);
  await page.setViewportSize(SIZES[0]);
  const bar = page.getByRole('region', { name: '라벨링 보조' });

  // 검출: 패드 사진 12장, 첫 사진에 박스 하나를 그리고 다음 10장까지 비슷한 곳을 찾는다
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '패드 검사' });
  await api(`/projects/${id}/labels`, { name: '패드' });
  const files = Array.from({ length: 12 }, (_, i) => ({
    name: `pad-${String(i).padStart(2, '0')}.png`,
    ...padPhoto(i),
  }));
  await upload(id, files);
  const [first] = await photosOf(id);
  const [x0, y0] = files[0]!.pads[0]!;
  await api(
    `/projects/${id}/photos/${first!.id}/annotation`,
    {
      revision: first!.revision,
      reviewed: false,
      boxes: [{ id: 'seed', cls: '패드', x: x0, y: y0, w: SIDE, h: SIDE }],
    },
    'PUT',
  );
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  const boxes = page.locator('.stage button.box:not(.proposal)');
  await expect(boxes).toHaveCount(1, { timeout: 30_000 });
  await boxes.first().click();
  await bar.locator('summary', { hasText: '찾을 범위' }).click();
  await bar.getByRole('radio', { name: '이 사진과 다음 10장' }).check();
  await snap(page, 'detection-options', '.draft-bar');
  await bar.locator('summary', { hasText: '찾을 범위' }).click();
  await bar.getByRole('button', { name: /비슷한 곳 찾기/ }).click();
  await expect(bar.getByText(/사진 \d+장에서 초안 \d+개를 만들었습니다./)).toBeVisible({
    timeout: 120_000,
  });
  await snap(page, 'detection-drafts', '.det-main');
  await bar.getByRole('button', { name: /초안 한꺼번에 확인/ }).click();
  const drawer = page.getByRole('dialog', { name: '초안 한꺼번에 확인' });
  await expect(drawer.locator('.draft-card').first()).toBeVisible();
  await snap(page, 'review-drawer');
  await page.keyboard.press('Escape');

  // 보조 도구: 공용 사진 보기 안, 200%
  await page.getByRole('button', { name: '보조 도구' }).click();
  await expect(page.getByRole('group', { name: '불량 제안 영역' })).toBeVisible();
  await page.keyboard.press('Shift+0');
  await page.keyboard.press('+');
  await page.keyboard.press('+');
  await snap(page, 'assist-in-viewer', '.det-main');
  await page.getByRole('button', { name: '보조 도구' }).click();

  // 분할: 타원 사진, 400%로 키우고 밝기를 올린 뒤 박스를 영역으로
  const seg = await api<{ id: string }>('/projects', { task: 'segmentation', name: '얼룩 검사' });
  await api(`/projects/${seg.id}/labels`, { name: '얼룩' });
  await upload(seg.id, [{ name: 'blob.png', buffer: blobPhoto().buffer }]);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), seg.id);
  await page.goto(`/p/${seg.id}/data`);
  const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(mask).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
  await mask.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await page.keyboard.press('1');
  await page.keyboard.press('g');
  const r = (await mask.boundingBox())!;
  const s = r.width / W;
  await page.mouse.move(r.x + 64 * s, r.y + 44 * s);
  await page.mouse.down();
  await page.mouse.move(r.x + 176 * s, r.y + 116 * s, { steps: 5 });
  await page.mouse.up();
  await expect(bar.getByText('이 사진의 초안 1개')).toBeVisible({ timeout: 60_000 });
  await page.keyboard.press('Escape');
  await page
    .getByRole('toolbar', { name: '사진 보기 도구' })
    .getByRole('button', { name: '밝기·대비' })
    .click();
  await page.getByRole('slider', { name: '밝기' }).fill('140');
  await page
    .getByRole('toolbar', { name: '사진 보기 도구' })
    .getByRole('button', { name: '밝기·대비' })
    .click();
  await page.keyboard.press('Shift+0');
  await page.keyboard.press('+');
  await page.keyboard.press('+');
  await page.keyboard.press('+');
  await snap(page, 'mask-zoomed-draft', '.det-main');
});
