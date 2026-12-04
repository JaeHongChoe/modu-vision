import { fieldCapture } from './field-capture';
import { partImage } from './images';
import type { InspectionPhoto, FieldSummary } from '../src/api/generated';
import { expect, test } from '@playwright/test';
import { api, shot, call, upload, trainFast, until } from './site-helpers';

test.use({ actionTimeout: 20_000 });

test('현장 후보가 없는 프로젝트에서 변화 감지 기준을 저장하고 다시 읽습니다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 확인 시험',
    task: 'classification',
  });
  await page.goto(`/p/${id}/result/field`);
  await expect(page.getByText(/아직 이름표 후보로 보낸 현장 사진이 없습니다/)).toBeVisible();
  for (const width of [1280, 820]) {
    await page.setViewportSize({ width, height: 860 });
    for (const path of ['field', 'drift']) {
      await page.goto(`/p/${id}/result/${path}`);
      await expect(page.locator('#main .card').first()).toBeVisible();
      const size = await page.evaluate(() => ({
        height: document.documentElement.scrollHeight,
        width: document.documentElement.scrollWidth,
        words: document.body.innerText.trim().split(/\s+/).length,
      }));
      console.log('FIELD_LAYOUT', width, path, size);
      expect(size.width).toBeLessThanOrEqual(width);
      if (width === 1280) expect(size.height).toBeLessThanOrEqual(1290);
      await shot(page, `field-${path}-${width}`);
    }
  }
  // 모델이 없는 프로젝트: 표 대신 무엇이 언제 생기는지 한 번 말하고, 허용 범위는 지금 정해 둔다
  await expect(page.getByRole('heading', { name: '사용할 모델이 아직 없습니다' })).toBeVisible();
  await expect(page.locator('#main')).not.toContainText('알 수 없음');
  await expect(page.locator('#main')).not.toContainText('표준시');
  await page
    .locator('summary')
    .filter({ hasText: /^허용 범위/ })
    .click();
  await page.getByLabel('재검률', { exact: true }).fill('18');
  await page.getByRole('button', { name: '허용 범위 저장' }).click();
  await expect(page.getByRole('status').filter({ hasText: /저장됨 · / })).toBeVisible();
  await page.reload();
  await expect(page.locator('summary').filter({ hasText: /^허용 범위/ })).toContainText(
    '재검률 18%',
  );
});

test('현장에서 제안된 이름표를 확인하고 고정한 사진에서 두 모델을 비교한 뒤 사람이 지정합니다', async ({
  page,
}) => {
  test.setTimeout(750_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 분류',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const original = await trainFast(id);
  await api(base + '/models/' + original + '/active', undefined, 'PUT');
  const form = new FormData();
  for (const i of Array.from({ length: 11 }, (_, index) => index))
    form.append(
      'files',
      new Blob([new Uint8Array(partImage(800 + i, i % 2 === 0))]),
      '현장' + i + '.png',
    );
  const start = await call<{ id: string }>(base + '/models/' + original + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const run = base + '/inspections/' + start.body.id;
  const rows = await until(
    '현장 검사',
    () => api<{ items: InspectionPhoto[] }>(run + '/photos'),
    (r) => r.items.length === 11,
  );
  const info = await api<{ policyRevision: string }>(run);
  for (const r of rows.items)
    await api(run + '/photos/' + r.id + '/decision', {
      decision: 'NG',
      override: true,
      revision: r.decisionRevision,
      policyRevision: info.policyRevision,
    });
  await page.goto('/p/' + id + '/result');
  await page.getByText('다른 작업', { exact: true }).first().click();
  await page.getByRole('link', { name: '현장에서 배운 것' }).click();
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  const pick = page.getByLabel('사람이 판정한 사진');
  await pick.selectOption(start.body.id + '-' + rows.items[0]!.id);
  await page.getByRole('button', { name: '이름표 후보로 보내기' }).click();
  const flagged = page.getByRole('button', { name: '검토 대상으로 표시하고 보내기' });
  const source = page.getByRole('link', { name: '원래 검사 보기' });
  await expect(source.or(flagged)).toBeVisible();
  if (await flagged.isVisible()) await flagged.click();
  await expect(source).toBeVisible();
  await page
    .locator('summary')
    .filter({ hasText: /^제안된 이름표 검토/ })
    .click();
  await page.getByLabel('확정할 이름표').selectOption('불량');
  await fieldCapture(page, 'proposal');
  await page.getByRole('group', { name: '현장0.png' }).press('a');
  await expect.poll(async () => (await api<FieldSummary>(base + '/field')).confirmed).toBe(1);
  await pick.selectOption(start.body.id + '-' + rows.items[1]!.id);
  await page.getByRole('button', { name: '평가 목록에 담기' }).click();
  await page.getByRole('button', { name: '평가 사진으로 고정' }).click();
  await page.getByRole('button', { name: '고정', exact: true }).click();
  await expect(page.getByText('평가 사진 1장을 고정했습니다.')).toBeVisible();
  await page.getByRole('link', { name: '변화 감지 보기' }).click();
  await expect(page.getByText(/11장 검사/)).toBeVisible();
  await page
    .locator('summary')
    .filter({ hasText: /^허용 범위/ })
    .click();
  await page.getByLabel('사진 특성 변화', { exact: true }).fill('0');
  await page.getByLabel('재검률', { exact: true }).fill('0');
  await page.getByLabel('합격 → 불합격 변경률', { exact: true }).fill('0');
  await page.getByRole('button', { name: '허용 범위 저장' }).click();
  await expect(page.getByRole('status').filter({ hasText: /저장됨 · / })).toBeVisible();
  await fieldCapture(page, 'thresholds');
  await page
    .locator('summary')
    .filter({ hasText: /^허용 범위/ })
    .click();
  await expect(page.getByRole('table').first()).toContainText('벗어남');
  await expect(page.locator('#drift-state')).toContainText('허용 범위를 벗어난 항목이');
  const evidence = page.getByRole('img', { name: '근거 사진 1', exact: true }).first();
  await expect(evidence).toBeVisible();
  await expect
    .poll(() => evidence.evaluate((img) => (img as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0);
  await fieldCapture(page, 'alert');
  await page.getByRole('link', { name: '현장에서 배운 것' }).click();
  for (const photo of rows.items.slice(2)) {
    const proposed = await api<{ photoId: string }>(base + '/field/candidates', {
      decisionId: start.body.id + '-' + photo.id,
      flagged: true,
    });
    await api(base + '/photos/' + proposed.photoId, { label: '불량' }, 'PATCH');
  }
  await page.reload();
  await expect(page.getByRole('link', { name: '다시 학습하기' })).toBeVisible();
  await fieldCapture(page, 'suggestion');
  const candidate = await trainFast(id);
  expect(candidate).not.toBe(original);
  await page.reload();
  await page
    .locator('summary')
    .filter({ hasText: /^고정한 사진으로 모델 비교/ })
    .click();
  await page.getByLabel('비교할 모델').selectOption(candidate);
  await page.getByRole('button', { name: '비교하기', exact: true }).click();
  await expect(page.getByText(/평가 사진 1장 중 사용 중인 모델은/)).toBeVisible({
    timeout: 60_000,
  });
  expect((await api<FieldSummary>(base + '/field')).activeModelId).toBe(original);
  await fieldCapture(page, 'comparison');
  await page.getByRole('button', { name: '사용할 모델로 지정', exact: true }).click();
  await expect(page.getByText('사용할 모델을 지정했습니다.')).toBeVisible();
  expect((await api<FieldSummary>(base + '/field')).activeModelId).toBe(candidate);
});

test('현장 화면에서 응답을 기다리거나 요청이 거절되면 해당 상태를 알립니다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 응답 확인',
    task: 'classification',
  });
  for (const path of ['field', 'drift']) {
    const endpoint = new RegExp('/api/v2/projects/' + id + '/' + path + '(\\?.*)?$');
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(endpoint, async (route) => {
      await gate;
      await route.fulfill({
        status: 403,
        json: { code: 'forbidden', message: '이 작업에 필요한 권한이 없습니다.' },
      });
    });
    await page.goto('/p/' + id + '/result/' + path);
    await expect(page.locator('.state-block')).toBeVisible();
    await fieldCapture(page, path + '-loading');
    release();
    await expect(page.getByRole('alert')).toBeVisible({ timeout: 20000 });
    await fieldCapture(page, path + '-error');
    await page.unroute(endpoint);
    await page.getByRole('button', { name: '다시 시도' }).click();
    await expect(page.locator('#main .card').first()).toBeVisible();
  }
});
