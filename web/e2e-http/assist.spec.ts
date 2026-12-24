import { test, expect } from '@playwright/test';
import { api, upload, detectionImage } from './site-helpers';
import { draw, capture } from '../e2e-support/assist';

for (const method of ['hand', 'box', 'point'] as const) {
  test('실제 서버 합성 결함 10개 ' + method, async ({ page }) => {
    test.setTimeout(300000);
    test.skip(method !== 'hand' && !process.env.MODU_SMARTLABEL_MODELS, '전용 엔진 환경 필요');
    const { id } = await api<{ id: string }>('/projects', {
      task: 'detection',
      name: '박스 측정 ' + method,
    });
    await api('/projects/' + id + '/labels', { name: '긁힘' });
    const files = Array.from({ length: 10 }, (_, i) => ({
      name: 'part-' + i + '.png',
      ...detectionImage(method === 'point' ? i + 20 : i, true),
    }));
    await upload(id, files);
    await page.goto('/p/' + id + '/data');
    let elapsed = 0,
      hits = 0;
    for (const file of files) {
      const changed = performance.now();
      await page
        .locator('.strip button')
        .filter({ has: page.locator('img') })
        .and(page.getByRole('button', { name: new RegExp(file.name) }))
        .click();
      if (method !== 'hand' && file !== files[0]) {
        await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
        elapsed += performance.now() - changed;
      }
      const { x, y, w, h } = file.rect;
      elapsed += await draw(
        page,
        method,
        [x / file.width, y / file.height, w / file.width, h / file.height],
        true,
      );
    }
    if (method !== 'hand') {
      const end = performance.now();
      await page.getByRole('button', { name: '채택 A', exact: true }).click();
      await expect(page.getByRole('button', { name: '채택 A', exact: true })).toBeDisabled();
      elapsed += performance.now() - end;
      await page.getByRole('button', { name: '보조 도구' }).click();
    }
    for (const file of files) {
      await page
        .locator('.strip button')
        .and(page.getByRole('button', { name: new RegExp(file.name) }))
        .click();
      const { x, y, w, h } = file.rect;
      const out = page.locator('.stage button.box').first();
      await expect(out).toBeVisible();
      const [l, t, r, b] = (await out.evaluate((el) =>
        ['left', 'top', 'width', 'height'].map(
          (k) => parseFloat((el as HTMLElement).style.getPropertyValue(k)) / 100,
        ),
      )) as [number, number, number, number];
      const ix =
        Math.max(0, Math.min(l * 160 + r * 160, x + w) - Math.max(l * 160, x)) *
        Math.max(0, Math.min(t * 96 + b * 96, y + h) - Math.max(t * 96, y));
      if (ix / (r * 160 * b * 96 + w * h - ix) >= 0.7) hits++;
    }
    console.log(
      'SAM CPU benchmark',
      method,
      Math.round(elapsed),
      'ms',
      method === 'hand' ? 10 : 12,
      'editing actions',
      hits,
      '/10 IoU>=0.7',
    );
  });
}

test('분할 제안을 채택하고 이전 마스크로 되돌립니다', async ({ page }) => {
  test.skip(!process.env.MODU_SMARTLABEL_MODELS, '전용 엔진 환경 필요');
  const { id } = await api<{ id: string }>('/projects', {
    task: 'segmentation',
    name: '영역 확인',
  });
  await api('/projects/' + id + '/labels', { name: '긁힘' });
  await upload(id, [{ name: 'area.png', ...detectionImage(1, true) }]);
  await page.goto('/p/' + id + '/data');
  await page.getByRole('button', { name: '보조 도구' }).click();
  const stage = page.getByRole('group', { name: '불량 제안 영역' });
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await capture(page, 'mask-empty');
  await stage.scrollIntoViewIfNeeded();
  const area = (await stage.boundingBox())!;
  await page.mouse.move(area.x + area.width * 0.26, area.y + area.height * 0.32);
  await page.mouse.down();
  await page.mouse.move(area.x + area.width * 0.56, area.y + area.height * 0.53, { steps: 4 });
  await page.mouse.up();
  const accept = page.getByRole('button', { name: '채택 A', exact: true });
  await expect(accept).toBeEnabled({ timeout: 45000 });
  await capture(page, 'mask-proposal');
  const include = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/smart-proposal'),
  );
  await stage.click({ position: { x: area.width * 0.39, y: area.height * 0.42 } });
  expect((await include).ok()).toBe(true);
  await page.getByRole('checkbox', { name: '누른 부분 제외' }).check();
  const exclude = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/smart-proposal'),
  );
  await stage.click({ position: { x: area.width * 0.62, y: area.height * 0.59 } });
  expect((await exclude).ok()).toBe(true);
  await expect(accept).toBeEnabled();
  await capture(page, 'mask-refined');
  await accept.click();
  await expect(accept).toBeDisabled();
  await page.getByRole('button', { name: '보조 도구' }).click();
  const undo = page.getByRole('button', { name: '되돌리기', exact: true });
  await expect(undo).toBeEnabled();
  await undo.click();
  const redo = page.getByRole('button', { name: '다시 실행', exact: true });
  await expect(redo).toBeEnabled();
  await redo.click();
  await expect(undo).toBeEnabled();
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.getByRole('button', { name: '사진 확인 완료' }).click();
  await expect(page.locator('.save-line')).toContainText('저장됨');
});

test('제안이 남아 있어도 사진을 불러오지 못하면 다음 사진으로 옮길 때 채택하지 않는다', async ({
  page,
}) => {
  test.skip(!process.env.MODU_SMARTLABEL_MODELS, '전용 엔진 환경 필요');
  test.setTimeout(120_000);
  const { id } = await api<{ id: string }>('/projects', {
    task: 'detection',
    name: '사진 확인 후 채택',
  });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  const file = detectionImage(2, true);
  await upload(id, [
    { name: 'a.png', ...file },
    { name: 'b.png', ...detectionImage(3, true) },
  ]);
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: 'a.png', exact: true }).click();
  const { x, y, w, h } = file.rect;
  await draw(page, 'box', [x / file.width, y / file.height, w / file.width, h / file.height], true);
  const toggle = page.getByRole('button', { name: '보조 도구' });
  const accept = page.getByRole('button', { name: '채택 A', exact: true });
  await expect(accept).toBeEnabled();
  await toggle.click();
  await page.route('**/original', (r) => r.abort('connectionreset'), { times: 1 });
  await toggle.click();
  const retry = page.getByRole('button', { name: '사진 다시 불러오기' });
  await expect(retry).toBeVisible();
  await expect(accept).toBeDisabled();
  await page.getByRole('group', { name: '불량 제안 영역' }).focus();
  await page.keyboard.press('a');
  await page.getByRole('button', { name: 'b.png', exact: true }).click();
  await expect(page.getByRole('button', { name: 'a.png', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await retry.click();
  await expect(accept).toBeEnabled();
  await accept.click();
  await expect(accept).toBeDisabled();
  await toggle.click();
  await expect(page.locator('.stage button.box')).toHaveCount(1);
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toBeEnabled();
});

test('보조 도구를 기다리거나 서버가 거절해도 직접 편집할 수 있습니다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'detection',
    name: '도구 상태 확인',
  });
  await api('/projects/' + id + '/labels', { name: '긁힘' });
  await upload(id, [{ name: 'area.png', ...detectionImage(1, true) }]);
  let release = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  // 보조 도구가 있는 서버로 보인다. 없는 서버는 도구를 고른 때 바로 알린다(label-tools.spec.ts).
  await page.route('**/label-drafts/engines', async (route) => {
    const response = await route.fetch();
    const engines = await response.json();
    await route.fulfill({
      response,
      json: { ...engines, outline: { ...engines.outline, engine: 'sam' } },
    });
  });
  await page.route('**/smart-proposal', async (route) => {
    if (route.request().method() === 'GET') return route.continue();
    await pending;
    await route.fulfill({
      status: 503,
      json: { code: 'smartlabel_unavailable', message: '스마트 라벨링 엔진을 확인하십시오.' },
    });
  });
  await page.goto('/p/' + id + '/data');
  await page.getByRole('button', { name: '보조 도구' }).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await page.getByRole('group', { name: '불량 제안 영역' }).click();
  await expect(page.getByText('제안을 확인하고 있습니다.')).toBeVisible();
  await capture(page, 'assist-pending');
  release();
  await expect(page.getByText(/서버에서 보조 도구를 사용할 수 없습니다/)).toBeVisible();
  await capture(page, 'assist-refused');
  await page.getByRole('button', { name: '보조 도구' }).click();
  await expect(page.getByRole('button', { name: '+ 박스 추가' })).toBeEnabled();
});
