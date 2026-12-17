import { expect, test, type Page } from '@playwright/test';
import { readdirSync, renameSync } from 'node:fs';
import { join } from 'node:path';
import { api, upload, seedDetection } from './site-helpers';
import { SIDE, W, blobPhoto, iou, padPhoto, photosOf } from './label-photos';

// 2차 2-B (실제 서버): 비슷한 곳 찾기(정규화 상호 상관), 다음 사진까지 찾아 한꺼번에 채택,
// 박스를 영역으로(관리자가 설치한 SAM 2.1이 있으면 그것, 없으면 GrabCut). 초안은 채택해도 사진을 확인하지 않는다.

const bar = (page: Page) => page.getByRole('region', { name: '라벨링 보조' });

test('검출: 고른 박스와 같은 패드를 이 사진과 다음 사진에서 찾아 채택한다 (사진은 확인 전으로 남는다)', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '패드 초안' });
  await api(`/projects/${id}/labels`, { name: '패드' });
  const made = [0, 1, 2].map((i) => ({ name: `pad-${i}.png`, ...padPhoto(i) }));
  await upload(id, made);
  const [first] = await photosOf(id);
  const [x0, y0] = made[0]!.pads[0]!;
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
  await expect(boxes).toHaveCount(1, { timeout: 20_000 });
  await boxes.first().click();

  // 엔진과 사용권을 보인다
  await bar(page).locator('summary', { hasText: '찾을 범위' }).click();
  await expect(
    bar(page).getByText(/비슷한 곳: 정규화 상호 상관 \(OpenCV\) · Apache-2.0/),
  ).toBeVisible();
  await bar(page).locator('summary', { hasText: '찾을 범위' }).click();

  await page.keyboard.press('f');
  await expect(bar(page).getByText('이 사진의 초안 3개')).toBeVisible({ timeout: 20_000 });
  await page.keyboard.press('Shift+A');
  await expect(boxes).toHaveCount(4);
  const after = (await photosOf(id))[0]!;
  expect(after.reviewed).toBe(false);
  for (const [x, y] of made[0]!.pads)
    expect(after.boxes!.some((b) => iou([b.x, b.y, b.w, b.h], [x, y, SIDE, SIDE]) >= 0.7)).toBe(
      true,
    );

  // 다음 사진까지 찾고 한꺼번에 채택
  await boxes.first().click();
  await bar(page).locator('summary', { hasText: '찾을 범위' }).click();
  await bar(page).getByRole('radio', { name: '이 사진과 다음 10장' }).check();
  await bar(page).locator('summary', { hasText: '찾을 범위' }).click();
  await bar(page)
    .getByRole('button', { name: /비슷한 곳 찾기/ })
    .click();
  await expect(bar(page).getByText(/사진 3장에서 초안 \d+개를 만들었습니다./)).toBeVisible({
    timeout: 60_000,
  });
  await bar(page).getByRole('button', { name: '초안 한꺼번에 확인 (2장)' }).click();
  const drawer = page.getByRole('dialog', { name: '초안 한꺼번에 확인' });
  await expect(drawer.locator('.draft-card')).toHaveCount(2);
  await drawer.getByRole('button', { name: '선택한 초안 채택' }).click();
  await expect(drawer.getByText(/초안 \d+개를 채택하고 0개를 제외했습니다./)).toBeVisible();
  const all = await photosOf(id);
  for (const i of [1, 2]) {
    expect(all[i]!.reviewed).toBe(false);
    const found = made[i]!.pads.filter(([x, y]) =>
      all[i]!.boxes!.some((b) => iou([b.x, b.y, b.w, b.h], [x, y, SIDE, SIDE]) >= 0.7),
    );
    expect(found.length).toBe(4);
  }
});

test('영역 분할: 박스를 영역으로 바꾼 초안이 결함 모양을 따르고, 채택하면 마스크가 되지만 확인은 하지 않는다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const { id } = await api<{ id: string }>('/projects', {
    task: 'segmentation',
    name: '영역 초안',
  });
  await api(`/projects/${id}/labels`, { name: '얼룩' });
  const blob = blobPhoto();
  await upload(id, [{ name: 'blob.png', buffer: blob.buffer }]);
  const [photo] = await photosOf(id);
  const engines = await api<{ outline: { engine: string; licence: string } }>(
    `/projects/${id}/label-drafts/engines`,
  );
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(mask).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await mask.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await page.keyboard.press('1');
  await page.keyboard.press('g');
  const r = (await mask.boundingBox())!;
  const [bx, by, bw, bh] = blob.box;
  const pad = 8;
  const sx = r.width / W;
  await page.mouse.move(r.x + (bx - pad) * sx, r.y + (by - pad) * sx);
  await page.mouse.down();
  await page.mouse.move(r.x + (bx + bw + pad) * sx, r.y + (by + bh + pad) * sx, { steps: 6 });
  await page.mouse.up();
  await expect(bar(page).getByText('이 사진의 초안 1개')).toBeVisible({ timeout: 60_000 });
  const view = await api<{
    revision: number;
    drafts: { x: number; y: number; w: number; h: number; polygons: number[][][] }[];
  }>(`/projects/${id}/photos/${photo!.id}/label-drafts`);
  const d = view.drafts[0]!;
  // 그린 박스(여백 포함)가 아니라 타원에 맞춘 테두리
  expect(iou([d.x, d.y, d.w, d.h], blob.box)).toBeGreaterThan(0.8);
  expect(d.polygons[0]!.length).toBeGreaterThan(8);
  console.log(
    'outline engine',
    engines.outline.engine,
    'bbox IoU',
    iou([d.x, d.y, d.w, d.h], blob.box).toFixed(3),
  );
  await page.keyboard.press('Escape');
  await page.keyboard.press('a');
  await expect(page.getByText('칠한 종류: 얼룩')).toBeVisible();
  const saved = (await photosOf(id))[0]!;
  expect(saved.revision).toBe(view.revision + 1);
  expect(saved.reviewed).toBe(false);
  expect(saved.maskClasses).toEqual(['얼룩']);
});

test('다시 연 초안을 제외하면 자동 생성이 같은 초안을 되살리지 않는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'detection',
    name: '반복되는 초안 확인',
  });
  await api(`/projects/${id}/labels`, { name: '패드' });
  const made = Array.from({ length: 14 }, (_, i) => ({
    name: `pad-${String(i).padStart(2, '0')}.png`,
    ...padPhoto(i),
  }));
  await upload(id, made);
  const photos = await photosOf(id);
  for (const [i, photo] of photos.slice(0, 12).entries()) {
    await api(
      `/projects/${id}/photos/${photo.id}/annotation`,
      {
        revision: photo.revision,
        reviewed: true,
        boxes: made[i]!.pads.map(([x, y], n) => ({
          id: 'pad-' + n,
          cls: '패드',
          x,
          y,
          w: SIDE,
          h: SIDE,
        })),
      },
      'PUT',
    );
  }
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/data`);
  const jump = page.getByRole('button', { name: /초안 \d+개 검토/ });
  await expect(jump).toBeInViewport({ timeout: 20_000 });
  const listURL = '**/label-drafts?limit=*';
  const photoURL = '**/photos/*/label-drafts';
  await page.route(listURL, (route) => route.abort('connectionreset'));
  await page.route(photoURL, (route) => route.abort('connectionreset'));
  await page.reload();
  const loadError = page.getByRole('button', { name: /초안 불러오기 실패/ });
  await expect(loadError).toBeInViewport();
  await loadError.click();
  await expect(bar(page).getByText('이 사진의 초안을 불러오지 못했습니다.')).toBeInViewport();
  await expect(bar(page).getByText('초안 목록을 불러오지 못했습니다.')).toBeInViewport();
  await expect(bar(page).getByText('이 사진에는 초안이 없습니다.')).toHaveCount(0);
  await expect(bar(page).getByText('초안 한꺼번에 확인 (0장)')).toHaveCount(0);
  await page.unroute(listURL);
  await page.unroute(photoURL);
  await bar(page).getByRole('button', { name: '초안 목록 다시 불러오기' }).click();
  await expect(bar(page).getByRole('button', { name: /초안 한꺼번에 확인/ })).toBeEnabled();
  await bar(page).getByRole('button', { name: '이 사진의 초안 다시 불러오기' }).click();
  await expect(loadError).toHaveCount(0);
  await expect(jump).toHaveCount(1);
  await page.reload();
  await expect(jump).toBeInViewport();
  await jump.click();
  const reject = bar(page).getByRole('button', { name: '모두 제외' });
  await expect(reject).toBeInViewport();
  await expect(bar(page)).toBeFocused();
  const posts: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/label-drafts/examples'))
      posts.push(request.url());
  });
  await reject.click();
  await expect(bar(page).getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
  await expect(jump).toHaveCount(0);
  await page.keyboard.press(']');
  await expect(page.locator('.nav-pos')).toHaveText('14 / 14');
  await page.keyboard.press('[');
  await expect(page.locator('.nav-pos')).toHaveText('13 / 14');
  await expect(bar(page).getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
  expect(posts).toEqual([]);
  expect((await photosOf(id))[12]!.reviewed).toBe(false);
});

test('초안 시험에서 읽지 못한 사진 수와 재시도 결과를 구분한다', async ({ page }) => {
  const { id } = await seedDetection('초안 시험 중단', 8, 4);
  await page.goto(`/p/${id}/data`);
  const drafts = bar(page);
  await expect(drafts.getByText(/박스가 저장된 사진은 4장/)).toBeVisible();
  const projects = join(process.env.MV_E2E_TMP!, 'projects');
  const folder = readdirSync(projects).find((name) => name.endsWith('-' + id));
  expect(folder).toBeTruthy();
  const photo = join(projects, folder!, 'v2', 'photos', 'part-003.png');
  const start = drafts.getByRole('button', { name: '시험하고 초안 만들기' });
  renameSync(photo, photo + '.offline');
  try {
    await start.click();
    await expect(
      drafts.getByText(/사진 4장 중 3장을 시험했습니다. 나머지 1장은 읽지 못했습니다/),
    ).toBeVisible();
    await expect(drafts.getByText(/초안을 자동으로 만듭니다/)).toHaveCount(0);
  } finally {
    renameSync(photo + '.offline', photo);
  }
  await start.click();
  await expect(drafts.getByText(/확인한 사진 4장에서 시험한 결과/)).toBeVisible();
  await expect(drafts.getByText(/읽지 못했습니다/)).toHaveCount(0);
});
